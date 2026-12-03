from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from accounts.models import User
from .models import PropertyInfo
from .contact import PublicContactForm, messenger_link, public_contacts


@override_settings(SITE_PHONE='',PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PublicContactTests(TestCase):
    def setUp(self):
        PropertyInfo.objects.all().delete()

    def test_owner_can_update_contact_independently_and_other_accounts_cannot(self):
        info=PropertyInfo.objects.create(pk=1,pets_allowed=True,access_type='elevator',shared_amenities='Máy giặt chung')
        data={'action':'contact','contact_phone':'+84 900 000 001','contact_zalo_phone':'',
              'same_phone':'on','contact_messenger':''}
        for role in ('tenant','staff'):
            user=User.objects.create_user('contact-'+role,role='tenant' if role=='tenant' else 'owner',is_staff=role=='staff')
            if role=='staff':user.role='tenant';user.save(update_fields=['role'])
            self.client.force_login(user)
            self.assertEqual(self.client.post(reverse('billing_settings'),data).status_code,302)
            info.refresh_from_db();self.assertEqual(info.contact_phone,'')
        owner=User.objects.create_user('contact-owner',role='owner')
        self.client.force_login(owner)
        self.assertEqual(self.client.post(reverse('billing_settings'),data).status_code,302)
        info.refresh_from_db()
        self.assertEqual((info.contact_phone,info.contact_zalo_phone),('0900000001','0900000001'))
        self.assertEqual((info.pets_allowed,info.access_type,info.shared_amenities),(True,'elevator','Máy giặt chung'))
        self.assertNotContains(self.client.get(reverse('billing_settings')),'data-floating-contact')

    def test_public_links_use_telephone_scheme_and_hide_unconfigured_messenger(self):
        PropertyInfo.objects.create(pk=1,contact_phone='0900000001',contact_zalo_phone='0900000001')
        page=self.client.get(reverse('public_policies'))
        self.assertContains(page,'href="tel:+84900000001"')
        self.assertContains(page,'href="https://zalo.me/0900000001"')
        self.assertContains(page,'data-copy-contact="0900000001"')
        self.assertNotContains(page,'contact-channel-icon contact-messenger')
        self.assertNotContains(page,'href="tel/')

    def test_messenger_links_are_normalized_and_untrusted_destinations_are_rejected(self):
        for value in ('m.me/minhtam','https://www.facebook.com/minhtam','https://www.messenger.com/t/minhtam'):
            self.assertEqual(messenger_link(value),'https://m.me/minhtam')
        for value in ('javascript:alert(1)','http://m.me/example','https://m.me.evil.test/name',
                      'https://m.me:broken/name','https://user:pass@m.me/name','https://facebook.com/l.php?u=https://evil.test'):
            with self.subTest(value=value),self.assertRaises(ValidationError):messenger_link(value)

    def test_invalid_contact_cannot_be_saved_and_all_channels_can_be_removed(self):
        info=PropertyInfo.objects.create(pk=1,contact_phone='0900000001')
        form=PublicContactForm({'contact_phone':'tel/0900000001','contact_messenger':'https://evil.test/name'},instance=info)
        self.assertFalse(form.is_valid())
        info.refresh_from_db();self.assertEqual(info.contact_phone,'0900000001')
        form=PublicContactForm({'contact_phone':'','contact_zalo_phone':'','contact_messenger':''},instance=info)
        self.assertTrue(form.is_valid(),form.errors);form.save()
        self.assertFalse(public_contacts(PropertyInfo.current())['enabled'])
        self.assertNotContains(self.client.get(reverse('public_policies')),'data-floating-contact')

    def test_anonymous_page_does_not_create_configuration_rows(self):
        PropertyInfo.objects.all().delete()
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(reverse('public_policies')).status_code,200)
        self.assertFalse(PropertyInfo.objects.exists())
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in queries))
