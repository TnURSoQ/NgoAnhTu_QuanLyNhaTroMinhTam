from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from accounts.models import User
from .forms import RoomForm
from .models import Floor, Room


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EmptyFloorTests(TestCase):
    def setUp(self):
        self.owner=User.objects.create_user('floor-owner',role='owner')
        self.client.force_login(self.owner)
        Floor.objects.create(number=5)

    def test_registered_floor_appears_in_management_without_creating_rooms(self):
        response=self.client.get(reverse('room_list'),{'floor':5})
        self.assertContains(response,'Tầng 5 chưa có phòng.')
        self.assertContains(response,reverse('room_create')+'?floor=5')
        self.assertIn(5,response.context['floors'])
        self.assertEqual(response.context['counts']['all'],0)
        self.assertFalse(Room.objects.exists())

    def test_add_room_link_preselects_fifth_floor_and_keeps_details_blank(self):
        response=self.client.get(reverse('room_create'),{'floor':5})
        form=response.context['form']
        self.assertEqual(form['floor'].value(),5)
        self.assertFalse(form['room_number'].value())
        self.assertFalse(form['price'].value())
        self.assertFalse(Room.objects.exists())

    def test_creating_and_deleting_last_room_does_not_remove_registered_floor(self):
        response=self.client.post(reverse('room_create'),{'room_number':'501','floor':5,
            'area':20,'price':2500000,'max_occupants':2,'status':'trong'})
        self.assertEqual(response.status_code,302)
        room=Room.objects.get(room_number='501')
        self.assertEqual(room.floor_id,5)
        self.assertEqual(self.client.post(reverse('room_delete',args=[room.pk])).status_code,302)
        self.assertIn(5,Floor.available_numbers())
        self.assertFalse(Room.objects.exists())

    def test_registered_floor_remains_selectable_with_rooms(self):
        Floor.objects.create(number=4)
        room=Room.objects.create(room_number='401',floor_id=4,price=2500000)
        self.assertEqual(Floor.available_numbers(),[1,4,5])
        self.assertEqual(room.floor.number,4)
        self.assertIn(('4','Tầng 4'),[(str(value),label) for value,label in RoomForm(instance=room).fields['floor'].choices])

    def test_empty_floor_can_be_selected_in_reports_without_inflating_statistics(self):
        response=self.client.get(reverse('report_dashboard'),{'floor':5})
        self.assertEqual(response.status_code,200)
        self.assertIn(5,response.context['floors'])
        self.assertEqual(response.context['room_stats']['total'],0)
        self.assertEqual(response.context['invoice_count'],0)


class FloorForeignKeyTests(TestCase):
    def setUp(self):
        self.floor = Floor.objects.create(number=5)

    def test_room_references_floor_and_reverse_relation(self):
        room = Room.objects.create(room_number='501', floor=self.floor, price=2500000)
        self.assertEqual(room.floor_id, 5)
        self.assertEqual(room.floor.number, 5)
        self.assertEqual(list(self.floor.rooms.all()), [room])

    def test_database_rejects_a_room_on_an_unregistered_floor(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Room.objects.create(room_number='999', floor_id=99, price=2500000)
            connection.check_constraints()

    def test_floor_with_rooms_cannot_be_deleted(self):
        room = Room.objects.create(room_number='501', floor=self.floor, price=2500000)
        with self.assertRaises(ProtectedError):
            self.floor.delete()
        self.assertTrue(Room.objects.filter(pk=room.pk, floor_id=5).exists())
        self.assertTrue(Floor.objects.filter(number=5).exists())

    def test_empty_floor_can_be_deleted(self):
        self.floor.delete()
        self.assertFalse(Floor.objects.filter(number=5).exists())

    def test_room_form_rejects_unknown_floor_without_creating_it(self):
        form = RoomForm({'room_number':'999', 'floor':99, 'price':2500000,
                         'max_occupants':2, 'status':'trong'})
        self.assertFalse(form.is_valid())
        self.assertIn('floor', form.errors)
        self.assertFalse(Floor.objects.filter(number=99).exists())
        self.assertFalse(Room.objects.filter(room_number='999').exists())

    def test_changing_floor_keeps_room_details_and_displays_number_once(self):
        owner = User.objects.create_user('floor-edit-owner', role='owner')
        self.client.force_login(owner)
        room = Room.objects.create(room_number='101', price=2500000)
        response = self.client.post(reverse('room_update', args=[room.pk]), {
            'room_number':'101', 'floor':5, 'price':2500000,
            'max_occupants':2, 'status':'trong',
        })
        self.assertEqual(response.status_code,302)
        room.refresh_from_db()
        self.assertEqual(room.floor_id,5)
        for url in (reverse('room_detail',args=[room.pk]),
                    reverse('public_room_detail',args=[room.pk]), reverse('room_list')):
            page=self.client.get(url)
            self.assertContains(page,'Tầng 5')
            self.assertNotContains(page,'Tầng Tầng')


class FloorForeignKeyMigrationTests(TransactionTestCase):
    def test_missing_legacy_floors_are_registered_without_changing_rooms(self):
        before = [('rooms','0030_whole_kwh_billing')]
        after = [('rooms','0031_room_floor_foreign_key')]
        executor=MigrationExecutor(connection)
        try:
            executor.migrate(before)
            historical=executor.loader.project_state(before).apps
            OldFloor=historical.get_model('rooms','Floor')
            OldRoom=historical.get_model('rooms','Room')
            OldFloor.objects.all().delete()
            OldFloor.objects.create(number=5)
            room=OldRoom.objects.create(room_number='901',floor=9,price=2700000,
                                        area=28,max_occupants=3,status='trong')
            room_pk=room.pk
            MigrationExecutor(connection).migrate(after)
            migrated=Room.objects.get(pk=room_pk)
            self.assertEqual((migrated.room_number,migrated.floor_id,migrated.price),
                             ('901',9,2700000))
            self.assertEqual((migrated.area,migrated.max_occupants,migrated.status),(28,3,'trong'))
            self.assertEqual(migrated.floor.number,9)
            self.assertTrue(Floor.objects.filter(number=5).exists())
            self.assertTrue(Floor.objects.filter(number=1).exists())
            with connection.cursor() as cursor:
                constraints=connection.introspection.get_constraints(cursor,Room._meta.db_table)
            self.assertTrue(any(c.get('foreign_key')==('rooms_floor','number')
                                and c['columns']==['floor'] for c in constraints.values()))
        finally:
            MigrationExecutor(connection).migrate(after)
