from django.db import connection
from django.template.loader import render_to_string
from django.test import TestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from accounts.models import User
from billing.models import Invoice,Payment
from .forms import PropertyInfoForm,RoomForm
from .models import Floor,PropertyInfo,Room


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PropertyPolicyTests(TestCase):
    def setUp(self):
        for number in (2,3):
            Floor.objects.get_or_create(number=number)
        self.owner=User.objects.create_user('facility-owner',role='owner')
        self.info,_=PropertyInfo.objects.update_or_create(pk=1,defaults=dict(access_type='elevator',fire_safety_ready=True,
            pets_allowed=True,shared_amenities='Chỗ để xe, Máy giặt chung'))
        self.room=Room.objects.create(room_number='101',floor_id=1,price=2500000,
            amenities='Điều hòa, Bình nóng lạnh, Wifi, Giường, Tủ lạnh, Máy giặt')
        self.other=Room.objects.create(room_number='201',floor_id=2,price=2700000,amenities='Ban công')

    def payload(self,**changes):
        return {'access_type':'elevator','fire_safety_ready':'true','pets_allowed':'true',
                'shared_choices':['Máy giặt chung'],'shared_amenities':'',**changes}

    def test_owner_can_update_global_policy_without_changing_rooms_or_ledger(self):
        self.client.force_login(self.owner)
        before=(list(Room.objects.order_by('pk').values()),Invoice.objects.count(),Payment.objects.count())
        response=self.client.post(reverse('billing_settings'),{'action':'property',**self.payload(
            access_type='stairs',fire_safety_ready='false',pets_allowed='false')})
        self.assertEqual(response.status_code,302)
        self.info.refresh_from_db()
        self.assertEqual(self.info.access_type,'stairs')
        self.assertIs(self.info.fire_safety_ready,False)
        self.assertIs(self.info.pets_allowed,False)
        self.assertIn('Không cho phép nuôi thú cưng',self.info.amenity_list)
        self.assertNotIn('Cho phép nuôi thú cưng',self.info.amenity_list)
        self.assertEqual(before,(list(Room.objects.order_by('pk').values()),Invoice.objects.count(),Payment.objects.count()))

    def test_all_card_amenities_are_visible_and_private_washer_stays_room_specific(self):
        for url in ['home','public_rooms']:
            response=self.client.get(reverse(url))
            rooms={room.pk:room for room in response.context['rooms']}
            for room in rooms.values():
                card=render_to_string('public/_room_card.html',{'r':room})
                for name in room.amenity_list+self.info.amenity_list:
                    self.assertIn(name,card)
                self.assertEqual(room.listing_amenities.count('Máy giặt chung'),1)
            self.assertIn('Máy giặt riêng',rooms[self.room.pk].listing_amenities)
            self.assertNotIn('Máy giặt riêng',rooms[self.other.pk].listing_amenities)
        self.room.refresh_from_db()
        self.assertEqual(self.room.amenities,'Điều hòa, Bình nóng lạnh, Wifi, Giường, Tủ lạnh, Máy giặt')

    def test_shared_policy_search_matches_all_rooms_and_private_washer_search_only_one(self):
        for query in [{'amenity':'Thang máy'},{'q':'thu cung'},{'amenity':'Máy giặt chung'}]:
            response=self.client.get(reverse('public_rooms'),query)
            self.assertEqual({room.pk for room in response.context['rooms']},{self.room.pk,self.other.pk})
        response=self.client.get(reverse('public_rooms'),{'q':'may giat rieng'})
        self.assertEqual([room.pk for room in response.context['rooms']],[self.room.pk])

    def test_partial_old_settings_post_preserves_policy_and_explicit_unknown_clears_it(self):
        form=PropertyInfoForm({'shared_amenities':'Khu đọc sách'},instance=self.info)
        self.assertTrue(form.is_valid(),form.errors)
        form.save()
        self.info.refresh_from_db()
        self.assertEqual((self.info.access_type,self.info.fire_safety_ready,self.info.pets_allowed),('elevator',True,True))
        form=PropertyInfoForm(self.payload(access_type='',fire_safety_ready='unknown',pets_allowed='unknown'),instance=self.info)
        self.assertTrue(form.is_valid(),form.errors)
        form.save()
        self.assertNotIn('Thang máy',form.instance.amenity_list)
        self.assertNotIn('Cho phép nuôi thú cưng',form.instance.amenity_list)

    def test_policy_cannot_be_entered_as_room_specific_or_conflicting_free_text(self):
        for name in ['Thang máy','PCCC đầy đủ','Không nuôi thú cưng','Máy giặt chung']:
            with self.subTest(name=name):
                form=RoomForm({'room_number':'301','floor':3,'price':2000000,
                    'max_occupants':2,'status':'trong','amenities':name})
                self.assertFalse(form.is_valid())
                self.assertIn('amenities',form.errors)
        form=PropertyInfoForm(self.payload(shared_amenities='Không cho phép nuôi thú cưng'),instance=self.info)
        self.assertFalse(form.is_valid())
        self.assertIn('shared_amenities',form.errors)

    def test_legacy_washer_selection_is_accepted_and_displayed_as_private(self):
        form=RoomForm({'room_number':'301','floor':3,'price':2000000,'max_occupants':2,
                       'status':'trong','amenity_choices':['Máy giặt']})
        self.assertTrue(form.is_valid(),form.errors)
        room=form.save()
        self.assertEqual(room.amenity_list,['Máy giặt riêng'])
        self.assertIn('Máy giặt riêng',RoomForm(instance=room).initial['amenity_choices'])

    def test_global_fields_override_conflicting_legacy_labels_and_never_leak_into_other_text(self):
        self.info.shared_amenities='Thang bộ, Không cho nuôi thú cưng, Máy giặt chung'
        self.assertNotIn('Thang bộ',self.info.amenity_list)
        self.assertNotIn('Không cho phép nuôi thú cưng',self.info.amenity_list)
        form=PropertyInfoForm(instance=PropertyInfo(access_type='elevator',pets_allowed=True))
        self.assertEqual(form.initial['shared_amenities'],'')

    def test_public_gets_are_read_only_and_unknown_policy_is_not_invented(self):
        self.info.access_type=''
        self.info.fire_safety_ready=None
        self.info.pets_allowed=None
        self.info.save()
        with CaptureQueriesContext(connection) as queries:
            for url in [reverse('home'),reverse('public_rooms'),reverse('public_room_detail',args=[self.room.pk])]:
                response=self.client.get(url)
                self.assertEqual(response.status_code,200)
                self.assertNotContains(response,'PCCC đầy đủ')
                self.assertNotContains(response,'Cho phép nuôi thú cưng')
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('UPDATE','INSERT','DELETE')) for q in queries))
