import io
import json
import uuid
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock
from datetime import timedelta
from unittest.mock import Mock, patch

from django import forms
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.http import JsonResponse
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User
from nhatro_minhtam.cloud_settings import configure_cloud
from .models import ScheduledJob, UploadTicket
from .tasks import run_job
from .uploads import CloudUploadMiddleware, issue_upload


class CloudConfigurationTests(SimpleTestCase):
    def configuration(self):
        environ = dict.fromkeys((
            'PUBLIC_SITE_URL', 'DJANGO_ALLOWED_HOSTS', 'CRON_SECRET',
            'CLOUDINARY_CLOUD_NAME', 'CLOUDINARY_API_KEY', 'CLOUDINARY_API_SECRET',
            'SUPABASE_S3_ENDPOINT', 'SUPABASE_S3_REGION', 'SUPABASE_S3_ACCESS_KEY_ID',
            'SUPABASE_S3_SECRET_ACCESS_KEY', 'SUPABASE_PRIVATE_BUCKET',
        ), 'not-a-real-credential')
        environ.update(PUBLIC_SITE_URL='https://housing.example.org', DJANGO_ALLOWED_HOSTS='housing.example.org',
                       SUPABASE_S3_ENDPOINT='https://project.storage.supabase.co/storage/v1/s3')
        config = {'PUBLIC_SITE_URL': environ['PUBLIC_SITE_URL'], 'ALLOWED_HOSTS': ['housing.example.org'],
                  'CRON_SECRET': 'x' * 48, 'STORAGES': {},
                  'DATABASES': {'default': {'OPTIONS': {'sslmode': 'require'}}}}
        return config, environ

    def test_production_uses_private_files_and_secure_cookies(self):
        config, environ = self.configuration()
        configure_cloud(config, environ)
        self.assertTrue(config['SESSION_COOKIE_SECURE'])
        self.assertTrue(config['CSRF_COOKIE_SECURE'])
        self.assertEqual(config['SECURE_PROXY_SSL_HEADER'], ('HTTP_X_FORWARDED_PROTO', 'https'))
        self.assertIsNone(config['STORAGES']['private']['OPTIONS']['custom_domain'])
        self.assertTrue(config['STORAGES']['private']['OPTIONS']['querystring_auth'])

    def test_missing_secret_fails_with_names_only(self):
        config, environ = self.configuration()
        del environ['SUPABASE_S3_SECRET_ACCESS_KEY']
        with self.assertRaisesMessage(ImproperlyConfigured, 'SUPABASE_S3_SECRET_ACCESS_KEY'):
            configure_cloud(config, environ)

    def test_unsafe_domain_or_database_configuration_fails(self):
        for site in ('http://housing.example.org', 'https://housing.example.org/path', 'https://user:secret@housing.example.org'):
            config, environ = self.configuration()
            config['PUBLIC_SITE_URL'] = site
            with self.assertRaises(ImproperlyConfigured):
                configure_cloud(config, environ)
        config, environ = self.configuration()
        config['ALLOWED_HOSTS'] = ['*']
        with self.assertRaises(ImproperlyConfigured):
            configure_cloud(config, environ)
        config, environ = self.configuration()
        config['DATABASES']['default']['OPTIONS']['sslmode'] = 'prefer'
        with self.assertRaises(ImproperlyConfigured):
            configure_cloud(config, environ)

    def test_production_credentials_do_not_enable_preview(self):
        config, environ = self.configuration()
        environ['VERCEL_ENV'] = 'preview'
        with self.assertRaises(ImproperlyConfigured):
            configure_cloud(config, environ)

    def test_vercel_probe_host_is_allowed_without_a_wildcard(self):
        config, environ = self.configuration()
        environ['VERCEL_URL'] = 'housing-unique-team.vercel.app'
        configure_cloud(config, environ)
        self.assertIn('housing-unique-team.vercel.app', config['ALLOWED_HOSTS'])
        self.assertNotIn('*', config['ALLOWED_HOSTS'])


@override_settings(CRON_SECRET='x' * 48, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ScheduledJobTests(TestCase):
    def test_scheduler_requires_post_and_matching_secret(self):
        url = reverse('scheduled_job', args=['monthly'])
        self.assertEqual(self.client.get(url).status_code, 405)
        with patch('operations.views.run_job') as run:
            self.assertEqual(self.client.post(url).status_code, 401)
            self.assertEqual(self.client.post(url, HTTP_AUTHORIZATION='Bearer wrong').status_code, 401)
            run.assert_not_called()
        self.assertEqual(self.client.post(reverse('scheduled_job', args=['missing']),
            HTTP_AUTHORIZATION='Bearer ' + 'x' * 48).status_code, 404)

    def test_scheduler_accepts_csrf_free_authenticated_provider_request(self):
        client = Client(enforce_csrf_checks=True)
        with patch('operations.views.run_job', return_value={'status': 'ok'}) as run:
            response = client.post(reverse('scheduled_job', args=['deadlines']),
                                   HTTP_AUTHORIZATION='Bearer ' + 'x' * 48)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})
        run.assert_called_once_with('deadlines')

    def test_overlapping_job_skips_and_expired_lease_recovers(self):
        row = ScheduledJob.objects.create(name='monthly', lease_until=timezone.now() + timedelta(minutes=3))
        with patch('billing.drafts.generate_monthly_drafts', return_value=2) as generate:
            self.assertEqual(run_job('monthly')['status'], 'running')
            generate.assert_not_called()
            row.lease_until = timezone.now() - timedelta(minutes=1)
            row.save()
            self.assertEqual(run_job('monthly'), {'status': 'ok', 'drafts': 2})
            generate.assert_called_once()
        row.refresh_from_db()
        self.assertIsNone(row.lease_until)
        self.assertIsNotNone(row.finished_at)

    def test_failure_releases_lease_without_disclosing_details(self):
        with patch('billing.drafts.generate_monthly_drafts', side_effect=RuntimeError('private-details')):
            response = self.client.post(reverse('scheduled_job', args=['monthly']),
                                       HTTP_AUTHORIZATION='Bearer ' + 'x' * 48)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private-details', response.content.decode())
        self.assertIsNone(ScheduledJob.objects.get(pk='monthly').lease_until)

    def test_deadlines_close_due_reservation_without_page_visits(self):
        from rooms.models import Room, RoomReservation
        room = Room.objects.create(room_number='OPS1', price=2000000)
        booking = RoomReservation.objects.create(room=room, guest_name='Guest', phone='0900000000',
            email='guest@example.org', payment_deadline=timezone.now() - timedelta(seconds=1))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(run_job('deadlines')['reservations'], 1)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'expired')
        self.assertEqual(run_job('deadlines')['reservations'], 0)


@override_settings(CLOUD_DEPLOYMENT=True)
class CloudUploadTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='cloud-owner', role='owner')
        self.other = User.objects.create_user(username='cloud-other', role='owner')
        self.tenant = User.objects.create_user(username='cloud-tenant', role='tenant')
        self.factory = RequestFactory()
        self.remote = Mock()
        self.remote.generate_presigned_url.return_value = 'https://storage.example.org/limited-upload'
        self.client_mock = patch('operations.uploads.private_client', return_value=(self.remote, 'private-documents'))
        self.client_mock.start()
        self.addCleanup(self.client_mock.stop)

    def issue(self, user=None, **changes):
        payload = {'path': reverse('room_create'), 'field': 'photos', 'name': 'room.jpg', 'size': 100, 'type': 'image/jpeg'}
        payload.update(changes)
        request = self.factory.post(reverse('cloud_upload'), json.dumps(payload), content_type='application/json')
        request.user = user or self.user
        return issue_upload(request)

    def test_upload_ticket_is_scoped_and_size_is_signed(self):
        response = self.issue()
        self.assertEqual(response.status_code, 200)
        ticket = UploadTicket.objects.get()
        self.assertEqual(ticket.user, self.user)
        self.assertEqual(ticket.target_path, reverse('room_create'))
        params = self.remote.generate_presigned_url.call_args.kwargs['Params']
        self.assertEqual(params['ContentLength'], 100)
        self.assertTrue(params['Key'].startswith('_pending/'))
        self.assertNotIn('api_secret', response.content.decode())

    def test_file_limits_and_target_permissions_are_checked(self):
        for changes in ({'size': 6 * 1024 * 1024}, {'name': 'file.html'}, {'size': -1},
                        {'path': '//external.example.org'}, {'path': '/admin/'}, {'field': 'status'}):
            self.assertEqual(self.issue(**changes).status_code, 400)
        self.assertEqual(self.issue(user=self.tenant).status_code, 400)
        self.assertFalse(UploadTicket.objects.exists())
        self.assertEqual(self.issue(path=reverse('my_profile'), field='identity_front', user=self.tenant).status_code, 200)

    def test_issuing_upload_requires_csrf_and_local_mode_is_disabled(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse('cloud_upload'), '{}', content_type='application/json').status_code, 403)
        with override_settings(CLOUD_DEPLOYMENT=False):
            self.assertEqual(self.issue().status_code, 403)

    def ticket(self, **changes):
        data = dict(user=self.user, target_path=reverse('room_create'), field_name='photos',
                    filename='room.jpg', size=100, content_type='image/jpeg')
        data.update(changes)
        return UploadTicket.objects.create(**data)

    def redeem(self, tickets, user=None, path=None, view=None):
        request = self.factory.post(path or reverse('room_create'), {'_cloud_uploads': json.dumps([str(t.pk) for t in tickets])})
        request.user = user or self.user
        return CloudUploadMiddleware(view or (lambda req: JsonResponse({'names': req.FILES.keys()})))(request)

    def test_file_bytes_are_revalidated_by_existing_form(self):
        buffer = io.BytesIO()
        Image.new('RGB', (8, 8)).save(buffer, format='JPEG')
        body = buffer.getvalue()
        ticket = self.ticket(size=len(body))
        stream = io.BytesIO(body)
        self.remote.get_object.return_value = {'Body': stream, 'ContentLength': len(body)}
        def view(request):
            image = forms.ImageField().clean(request.FILES['photos'])
            return JsonResponse({'valid': bool(image), 'count': len(request.FILES.getlist('photos'))})
        response = self.redeem([ticket], view=view)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {'valid': True, 'count': 1})
        self.assertTrue(stream.closed)
        ticket.refresh_from_db()
        self.assertIsNotNone(ticket.used_at)
        self.assertEqual(self.redeem([ticket], view=view).status_code, 400)
        self.remote.delete_object.assert_called_once()

    def test_other_users_other_paths_and_expired_tickets_cannot_be_redeemed(self):
        ticket = self.ticket()
        self.assertEqual(self.redeem([ticket], user=self.other).status_code, 400)
        self.assertEqual(self.redeem([ticket], path=reverse('tenant_create')).status_code, 400)
        UploadTicket.objects.filter(pk=ticket.pk).update(created_at=timezone.now() - timedelta(hours=1))
        self.assertEqual(self.redeem([ticket]).status_code, 400)
        self.remote.get_object.assert_not_called()

    def test_wrong_size_is_rejected_before_reading(self):
        ticket = self.ticket()
        stream = Mock()
        self.remote.get_object.return_value = {'Body': stream, 'ContentLength': 101}
        self.assertEqual(self.redeem([ticket]).status_code, 400)
        stream.read.assert_not_called()
        stream.close.assert_called_once()

    def test_quota_limits_concurrent_upload_sessions(self):
        UploadTicket.objects.bulk_create([UploadTicket(user=self.user, target_path='/phong/them/', field_name='photos',
            filename='room.jpg', size=100, content_type='image/jpeg') for _ in range(40)])
        self.assertEqual(self.issue().status_code, 429)


class StorageTests(SimpleTestCase):
    @override_settings(CLOUDINARY_CLOUD_NAME='demo', CLOUDINARY_API_KEY='fake-key', CLOUDINARY_API_SECRET='fake-secret')
    def test_room_storage_keeps_names_and_public_urls_without_credentials(self):
        from .storage import CloudinaryRoomStorage
        from django.core.files.base import ContentFile
        storage = CloudinaryRoomStorage()
        with patch('operations.storage.cloudinary.uploader.upload') as upload:
            self.assertEqual(storage._save('rooms/1/photo.jpg', ContentFile(b'contents')), 'rooms/1/photo.jpg')
        self.assertEqual(upload.call_args.kwargs['public_id'], 'minhtam/rooms/1/photo')
        self.assertFalse(upload.call_args.kwargs['overwrite'])
        url = storage.url('rooms/1/photo.jpg')
        self.assertTrue(url.startswith('https://res.cloudinary.com/demo/'))
        self.assertNotIn('fake-secret', url)
        with self.assertRaises(ValueError):
            storage.url('identity/photo.jpg')

    def test_private_documents_never_expose_storage_url(self):
        from .storage import PrivateStorage
        storage = PrivateStorage(bucket_name='test-private')
        with self.assertRaisesMessage(ValueError, 'kiểm tra quyền'):
            storage.url('identity/private.jpg')


class DeploymentCommandTests(TestCase):
    def data_package(self, directory, count=1):
        folder = Path(directory)
        data = [{'model': 'rooms.floor', 'pk': 5, 'fields': {}},
                {'model': 'rooms.room', 'pk': 17, 'fields': {
            'room_number': 'PKG17', 'floor': 5, 'area': '28.00', 'price': 2500000,
            'max_occupants': 2, 'description': '', 'amenities': '', 'status': 'bao_tri',
        }}]
        raw = json.dumps(data).encode()
        (folder / 'data.json').write_bytes(raw)
        (folder / 'manifest.json').write_text(json.dumps({'version': 1,
            'data_sha256': hashlib.sha256(raw).hexdigest(), 'counts': {'rooms.room': count, 'rooms.floor': 1}, 'files': []}), encoding='utf-8')
        return folder

    def test_import_preserves_room_state_and_primary_key(self):
        from rooms.models import Room
        with TemporaryDirectory() as directory, patch(
                'operations.management.commands.import_deployment.connection', SimpleNamespace(vendor='postgresql')):
            folder = self.data_package(directory)
            call_command('import_deployment', folder, confirm_empty_target=True, stdout=io.StringIO())
        self.assertEqual(Room.objects.get(pk=17).status, 'bao_tri')
        self.assertEqual(Room.objects.get(pk=17).floor.number, 5)

    def test_import_protects_existing_registered_floors(self):
        from rooms.models import Floor
        Floor.objects.create(number=5)
        with TemporaryDirectory() as directory, patch(
                'operations.management.commands.import_deployment.connection', SimpleNamespace(vendor='postgresql')):
            with self.assertRaisesMessage(CommandError, 'đã có dữ liệu'):
                call_command('import_deployment', self.data_package(directory), confirm_empty_target=True)
        self.assertTrue(Floor.objects.filter(number=5).exists())

    def test_import_rejects_nonempty_target(self):
        from rooms.models import Room
        room = Room.objects.create(room_number='KEEP', price=2000000)
        with TemporaryDirectory() as directory, patch(
                'operations.management.commands.import_deployment.connection', SimpleNamespace(vendor='postgresql')):
            folder = self.data_package(directory)
            with self.assertRaisesMessage(CommandError, 'đã có dữ liệu'):
                call_command('import_deployment', folder, confirm_empty_target=True)
        self.assertEqual(Room.objects.get(pk=room.pk).room_number, 'KEEP')
        self.assertFalse(Room.objects.filter(room_number='PKG17').exists())

    def test_import_count_mismatch_rolls_back(self):
        from rooms.models import Room
        with TemporaryDirectory() as directory, patch(
                'operations.management.commands.import_deployment.connection', SimpleNamespace(vendor='postgresql')):
            folder = self.data_package(directory, count=2)
            with self.assertRaisesMessage(CommandError, 'không khớp'):
                call_command('import_deployment', folder, confirm_empty_target=True)
        self.assertFalse(Room.objects.exists())

    def test_import_protects_existing_property_configuration(self):
        from rooms.models import PropertyInfo
        PropertyInfo.objects.update_or_create(pk=1, defaults={'contact_phone': '0900000000'})
        with TemporaryDirectory() as directory, patch(
                'operations.management.commands.import_deployment.connection', SimpleNamespace(vendor='postgresql')):
            with self.assertRaisesMessage(CommandError, 'đã có dữ liệu'):
                call_command('import_deployment', self.data_package(directory), confirm_empty_target=True)
        self.assertEqual(PropertyInfo.objects.get(pk=1).contact_phone, '0900000000')

    def test_import_checksum_mismatch_writes_nothing(self):
        from rooms.models import Room
        with TemporaryDirectory() as directory, patch(
                'operations.management.commands.import_deployment.connection', SimpleNamespace(vendor='postgresql')):
            folder = self.data_package(directory)
            (folder / 'data.json').write_text('[]', encoding='utf-8')
            with self.assertRaisesMessage(CommandError, 'mã kiểm tra'):
                call_command('import_deployment', folder, confirm_empty_target=True)
        self.assertFalse(Room.objects.exists())

    @override_settings(CLOUD_DEPLOYMENT=True, PUBLIC_SITE_URL='https://housing.example.org', CRON_SECRET='x' * 48)
    def test_scheduler_keeps_secret_in_vault_and_install_is_repeatable(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [(71,)]
        cursor.fetchone.return_value = None
        cloud = SimpleNamespace(vendor='postgresql', cursor=MagicMock())
        cloud.cursor.return_value.__enter__.return_value = cursor
        with patch('operations.management.commands.configure_cloud_cron.connection', cloud):
            call_command('configure_cloud_cron', apply=True, stdout=io.StringIO())
        calls = cursor.execute.call_args_list
        schedules = [call for call in calls if 'cron.schedule(' in call.args[0]]
        self.assertEqual(len(schedules), 4)
        for call in schedules:
            command = call.args[1][2]
            self.assertIn('vault.decrypted_secrets', command)
            self.assertNotIn('x' * 48, command)
        self.assertTrue(any('cron.unschedule' in call.args[0] for call in calls))

    @override_settings(CLOUD_DEPLOYMENT=True, PUBLIC_SITE_URL='https://housing.example.org', CRON_SECRET='x' * 48)
    def test_scheduler_disable_does_not_install_new_jobs(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [(71,)]
        cloud = SimpleNamespace(vendor='postgresql', cursor=MagicMock())
        cloud.cursor.return_value.__enter__.return_value = cursor
        with patch('operations.management.commands.configure_cloud_cron.connection', cloud):
            call_command('configure_cloud_cron', apply=True, disable=True, stdout=io.StringIO())
        self.assertFalse(any('cron.schedule(' in call.args[0] for call in cursor.execute.call_args_list))
