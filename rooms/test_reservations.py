import hashlib
import hmac
import json
import time
from datetime import timedelta
from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from accounts.models import User, Tenant
from billing.models import BankAccount, SePayTransaction, Payment
from billing.sepay import receive_event
from .models import Room, RoomReservation as Booking, ReservationEntry, DepositEntry
from . import reservations as service
from .services import create_contract, is_free


@override_settings(SEPAY_MODE='live',SEPAY_WEBHOOK_SECRET='isolated-test-key',PUBLIC_SITE_URL='https://nhatro.example',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DirectReservationTests(TestCase):
    def setUp(self):
        self.room=Room.objects.create(room_number='501',price=2500000,max_occupants=3)
        self.owner=User.objects.create_user('reservation-owner',role='owner')
        BankAccount.objects.create(bank_name='MB',account_number='123456789',account_holder='CHU TRO')
        self.index=0

    def booking(self,room=None,**kwargs):
        self.index+=1
        return service.create_reservation(room or self.room,guest_name='Khách đặt phòng',
            phone=f'090000{self.index:04}',email=f'guest{self.index}@example.com',accepted=True,**kwargs)

    def payload(self,booking,amount=300000,**kwargs):
        self.index+=1
        payload={'id':1000+self.index,'transferAmount':amount,'transactionDate':timezone.now().isoformat(),
            'transferType':'in','accountNumber':booking.receiver_account,'referenceCode':f'BANK-{self.index}',
            'content':booking.code,'gateway':'MBBank'}
        payload.update(kwargs)
        return payload

    def pay(self,booking,amount=300000,**kwargs):
        result=receive_event(self.payload(booking,amount,**kwargs))
        booking.refresh_from_db()
        return result

    def test_unpaid_request_never_blocks_room_or_other_guests(self):
        first=self.booking()
        second=self.booking()
        self.assertEqual(first.status,'pending')
        self.assertTrue(is_free(self.room))
        self.assertNotEqual(first.token,second.token)
        self.assertEqual(service.balance(first),0)

    def test_verified_money_holds_room_and_remains_publicly_visible(self):
        booking=self.booking()
        event=self.pay(booking)
        self.assertEqual(event.status,'paid')
        self.assertEqual(booking.status,'held')
        self.assertEqual(booking.hold_until-booking.paid_at,timedelta(hours=72))
        self.assertFalse(is_free(self.room))
        response=self.client.get(reverse('public_rooms'))
        self.assertContains(response,'Phòng đã được đặt')
        self.assertContains(self.client.get(reverse('public_room_detail',args=[self.room.pk])),'Phòng đã được đặt')
        self.assertEqual(Payment.objects.count(),0)

    def test_second_payer_for_same_room_is_refundable_not_double_booked(self):
        first,second=self.booking(),self.booking()
        self.pay(first)
        self.pay(second)
        self.assertEqual(second.status,'cancelled')
        self.assertEqual(second.settlement,'refund_due')
        self.assertEqual(service.balance(second),300000)
        self.assertEqual(Booking.objects.filter(status='held',room=self.room).count(),1)

    def test_paid_reservation_releases_future_viewing_slots_and_preserves_visited_history(self):
        from .models import ViewingAppointment as VA, AppointmentEmail
        booking=self.booking()
        upcoming=VA.objects.create(room=self.room,visitor_name='Khách xem',visitor_phone='0900000999',
            visitor_email='view@example.com',appointment_date=timezone.localdate()+timedelta(days=1),status=VA.Status.DA_XAC_NHAN)
        past=VA.objects.create(room=self.room,visitor_name='Đã xem',visitor_phone='0900000998',
            appointment_date=timezone.localdate()-timedelta(days=1),status=VA.Status.DA_XEM)
        self.pay(booking)
        upcoming.refresh_from_db();past.refresh_from_db()
        self.assertEqual(upcoming.status,VA.Status.HUY)
        self.assertEqual(upcoming.cancelled_by,VA.CancelledBy.SYSTEM)
        self.assertEqual(past.status,VA.Status.DA_XEM)
        self.assertTrue(AppointmentEmail.objects.filter(appointment=upcoming,event='cancelled').exists())

    def test_duplicate_delivery_and_duplicate_bank_reference_credit_once(self):
        booking=self.booking()
        payload=self.payload(booking)
        first=receive_event(payload)
        same=receive_event(payload)
        payload['id']+=10000
        third=receive_event(payload)
        self.assertEqual(first.pk,same.pk)
        self.assertEqual(first.pk,third.pk)
        self.assertEqual(booking.entries.count(),1)

    def test_partial_deposit_does_not_hold_until_total_is_received(self):
        booking=self.booking()
        self.pay(booking,100000)
        self.assertEqual(booking.settlement,'partial')
        self.assertTrue(is_free(self.room))
        self.pay(booking,200000)
        self.assertEqual(booking.status,'held')
        self.assertEqual(service.balance(booking),300000)

    def test_out_of_order_callbacks_use_time_when_bank_balance_reached_full_deposit(self):
        booking=self.booking()
        latest=timezone.now()+timedelta(seconds=2)
        self.pay(booking,200000,transactionDate=latest.isoformat())
        self.pay(booking,100000,transactionDate=(latest-timedelta(seconds=1)).isoformat())
        self.assertEqual(booking.status,'held')
        self.assertEqual(booking.paid_at,latest)
        self.assertEqual(booking.hold_until,latest+timedelta(hours=72))

    def test_overpayment_not_silently_accepted_as_exact_deposit(self):
        booking=self.booking()
        self.pay(booking,400000)
        self.assertEqual(booking.settlement,'refund_due')
        self.assertTrue(is_free(self.room))
        self.assertEqual(service.balance(booking),400000)

    def test_extra_money_does_not_extend_deadline_and_can_refund_only_excess(self):
        booking=self.booking()
        self.pay(booking)
        deadline=booking.hold_until
        self.pay(booking,50000)
        self.assertEqual(booking.hold_until,deadline)
        with self.assertRaises(ValidationError):
            service.refund(booking.pk,owner=self.owner,amount=300000,reference='R1',note='Extra')
        service.refund(booking.pk,owner=self.owner,amount=50000,reference='R1',note='Hoàn tiền chuyển thêm')
        booking.refresh_from_db()
        self.assertEqual(booking.settlement,'held')
        self.assertEqual(service.balance(booking),300000)

    def test_guest_cancel_releases_immediately_without_fake_refund(self):
        booking=self.booking()
        self.pay(booking)
        service.cancel_reservation(booking.pk,reason='Thay đổi kế hoạch')
        booking.refresh_from_db()
        self.assertTrue(is_free(self.room))
        self.assertEqual(booking.settlement,'refund_due')
        self.assertEqual(service.balance(booking),300000)
        self.assertFalse(booking.entries.filter(kind='refund').exists())

    def test_owner_cancellation_refunds_even_after_guest_arrival(self):
        booking=self.booking()
        self.pay(booking)
        service.mark_arrived(booking.pk,self.owner)
        service.cancel_reservation(booking.pk,actor=self.owner,reason='Không giao được phòng')
        booking.refresh_from_db()
        self.assertEqual(booking.settlement,'refund_due')
        self.assertEqual(service.balance(booking),300000)

    def test_72_hour_expiry_releases_once_and_forfeits_once(self):
        booking=self.booking()
        self.pay(booking)
        with patch('django.utils.timezone.now',return_value=booking.hold_until):
            self.assertEqual(service.expire_reservations(),1)
            self.assertEqual(service.expire_reservations(),0)
        booking.refresh_from_db()
        self.assertEqual(booking.settlement,'forfeited')
        self.assertEqual(service.balance(booking),0)
        self.assertEqual(booking.entries.filter(kind='forfeit').count(),1)
        self.assertTrue(is_free(self.room))

    def test_arrival_before_deadline_stops_automatic_expiry(self):
        booking=self.booking()
        self.pay(booking)
        service.mark_arrived(booking.pk,self.owner)
        with patch('django.utils.timezone.now',return_value=booking.hold_until+timedelta(days=1)):
            service.expire_reservations()
            self.assertFalse(is_free(self.room))
        booking.refresh_from_db()
        self.assertEqual(booking.status,'arrived')
        self.assertFalse(booking.entries.filter(kind='forfeit').exists())

    def test_late_payment_and_payment_after_cancel_never_resurrect(self):
        booking=self.booking()
        service.cancel_reservation(booking.pk,reason='Hủy trước khi chuyển')
        self.pay(booking)
        self.assertEqual(booking.status,'cancelled')
        self.assertEqual(booking.settlement,'refund_due')
        second=self.booking()
        with patch('django.utils.timezone.now',return_value=second.payment_deadline+timedelta(minutes=1)):
            self.pay(second)
        self.assertEqual(second.settlement,'refund_due')
        self.assertTrue(is_free(self.room))

    def test_timely_bank_payment_with_delayed_callback_can_hold_if_room_still_free(self):
        booking=self.booking()
        payload=self.payload(booking)
        bank_time=timezone.now()
        with patch('django.utils.timezone.now',return_value=booking.payment_deadline+timedelta(minutes=10)):
            service.expire_reservations()
            receive_event(payload)
        booking.refresh_from_db()
        self.assertEqual(booking.status,'held')
        self.assertAlmostEqual((booking.hold_until-bank_time).total_seconds(),72*3600,delta=2)

    def test_late_extra_payment_does_not_revive_forfeited_hold(self):
        booking=self.booking()
        self.pay(booking)
        with patch('django.utils.timezone.now',return_value=booking.hold_until+timedelta(minutes=1)):
            self.pay(booking,50000)
        self.assertEqual(booking.status,'cancelled')
        self.assertEqual(service.balance(booking),50000)
        self.assertTrue(is_free(self.room))

    def test_wrong_account_outgoing_future_and_ambiguous_references_never_hold(self):
        booking=self.booking()
        for changes in ({'accountNumber':'00000'},{'transferType':'out'},
                        {'transactionDate':(timezone.now()+timedelta(days=1)).isoformat()},
                        {'content':booking.code+' MT'+'A'*20}):
            receive_event(self.payload(booking,**changes))
        booking.refresh_from_db()
        self.assertEqual(booking.status,'pending')
        self.assertEqual(service.received(booking),0)

    def test_webhook_requires_hmac_and_credits_authenticated_live_event(self):
        booking=self.booking()
        body=json.dumps(self.payload(booking)).encode()
        url=reverse('sepay_webhook',args=['live'])
        self.assertEqual(self.client.post(url,data=body,content_type='application/json').status_code,401)
        stamp=str(int(time.time()))
        signature='sha256='+hmac.new(b'isolated-test-key',stamp.encode()+b'.'+body,hashlib.sha256).hexdigest()
        response=self.client.post(url,data=body,content_type='application/json',
                                  HTTP_X_SEPAY_TIMESTAMP=stamp,HTTP_X_SEPAY_SIGNATURE=signature)
        self.assertEqual(response.status_code,201)
        booking.refresh_from_db()
        self.assertEqual(booking.status,'held')

    @override_settings(SEPAY_MODE='disabled')
    def test_local_page_never_offers_fake_success_or_live_qr(self):
        booking=self.booking()
        self.assertContains(self.client.get(reverse('reservation_status',args=[booking.token])),
                            'Thanh toán đặt cọc trực tuyến chưa mở')
        self.assertEqual(self.client.get(reverse('reservation_qr',args=[booking.token])).status_code,404)
        self.assertEqual(service.received(booking),0)

    def test_cancel_http_and_owner_permissions(self):
        booking=self.booking()
        self.pay(booking)
        url=reverse('reservation_cancel',args=[booking.token])
        self.assertEqual(self.client.get(url).status_code,405)
        self.assertEqual(self.client.get(reverse('reservation_detail',args=[booking.pk])).status_code,302)
        self.client.post(url,{'reason':'Bận việc','confirm':'on'})
        booking.refresh_from_db()
        self.assertEqual(booking.status,'cancelled')
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('reservation_detail',args=[booking.pk])).status_code,200)

    def test_deposit_converts_to_contract_once_as_internal_credit(self):
        booking=self.booking()
        self.pay(booking)
        tenant=Tenant.objects.create(full_name='Khách đặt phòng',id_card_number='000000000999',phone=booking.phone)
        args=(self.room,[tenant],tenant,timezone.localdate(),timezone.localdate()+timedelta(days=365),2500000)
        with self.assertRaises(ValidationError):
            create_contract(*args,created_by=self.owner)
        contract=create_contract(*args,created_by=self.owner,reservation_id=booking.pk,service_ids=[])
        booking.refresh_from_db()
        self.assertEqual(booking.status,'converted')
        self.assertEqual(contract.deposit_balance,300000)
        self.assertEqual(service.balance(booking),0)
        self.assertEqual(contract.deposit_entries.get().kind,'transfer_in')
        self.assertEqual(Payment.objects.count(),0)
        with self.assertRaises(ValidationError):
            create_contract(*args,created_by=self.owner,reservation_id=booking.pk)

    def test_refund_cannot_exceed_balance_or_be_recorded_twice(self):
        booking=self.booking()
        self.pay(booking)
        service.cancel_reservation(booking.pk)
        with self.assertRaises(ValidationError):
            service.refund(booking.pk,owner=self.owner,amount=300001,reference='R9',note='Hoàn')
        service.refund(booking.pk,owner=self.owner,amount=300000,reference='R9',note='Đã đối chiếu')
        with self.assertRaises(ValidationError):
            service.refund(booking.pk,owner=self.owner,amount=300000,reference='R9',note='Gửi lại')
        self.assertEqual(service.balance(booking),0)

    def test_owner_can_correct_forfeiture_for_refund_without_new_receipt(self):
        booking=self.booking()
        self.pay(booking)
        with patch('django.utils.timezone.now',return_value=booking.hold_until):
            service.expire_reservations()
        service.restore_for_refund(booking.pk,self.owner,'Khách đã đến, cập nhật chậm')
        self.assertEqual(service.received(booking),300000)
        self.assertEqual(service.balance(booking),300000)
        service.refund(booking.pk,owner=self.owner,amount=300000,reference='R100',note='Đã chuyển hoàn')
        self.assertEqual(service.balance(booking),0)

    def test_rate_limit_and_policy_consent(self):
        data=dict(guest_name='A',phone='0900000011',email='a@example.com')
        with self.assertRaises(ValidationError):
            service.create_reservation(self.room,**data)
        for _ in range(3):
            service.create_reservation(self.room,**data,accepted=True)
        with self.assertRaises(ValidationError):
            service.create_reservation(self.room,**data,accepted=True)

    def test_public_private_pages_and_owner_contract_form_render(self):
        booking=self.booking()
        self.assertRedirects(self.client.get(reverse('reservation_create',args=[self.room.pk])),reverse('public_room_detail',args=[self.room.pk]))
        for name,args in [('reservation_lookup',[]),('public_policies',[])]:
            self.assertEqual(self.client.get(reverse(name,args=args)).status_code,200)
        self.pay(booking)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse('reservation_list')),booking.code)
        self.assertContains(self.client.get(reverse('contract_create'),{'reservation':booking.pk}),'300.000')

    def test_direct_reservation_uses_modal_on_room_detail_and_returns_errors_in_same_modal(self):
        page=self.client.get(reverse('public_room_detail',args=[self.room.pk]))
        self.assertContains(page,'data-bs-target="#roomReservationModal"')
        self.assertContains(page,'data-bs-target="#roomBookingModal"')
        response=self.client.post(reverse('reservation_create',args=[self.room.pk]),{'guest_name':'A'})
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'id="roomReservationModal"')
        self.assertContains(response,'data-open-on-load="true"')
        self.assertEqual(Booking.objects.count(),0)
