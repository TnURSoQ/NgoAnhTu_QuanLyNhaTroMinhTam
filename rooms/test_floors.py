from django.test import TestCase, override_settings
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
        self.assertEqual(room.floor,5)
        self.assertEqual(self.client.post(reverse('room_delete',args=[room.pk])).status_code,302)
        self.assertIn(5,Floor.available_numbers())
        self.assertFalse(Room.objects.exists())

    def test_legacy_floor_remains_selectable_without_a_registration_row(self):
        room=Room.objects.create(room_number='401',floor=4,price=2500000)
        self.assertEqual(Floor.available_numbers(),[4,5])
        self.assertIn((4,'Tầng 4'),list(RoomForm(instance=room).fields['floor'].widget.choices))

    def test_empty_floor_can_be_selected_in_reports_without_inflating_statistics(self):
        response=self.client.get(reverse('report_dashboard'),{'floor':5})
        self.assertEqual(response.status_code,200)
        self.assertIn(5,response.context['floors'])
        self.assertEqual(response.context['room_stats']['total'],0)
        self.assertEqual(response.context['invoice_count'],0)
