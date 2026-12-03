from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import BankAccount
from billing.sepay import receive_event
from .models import Room, ReservationEntry
from . import reservations as service
from . import reservation_settlement as settlement
from .reservation_policies import POLICY_VERSION
from .services import is_free


@override_settings(SEPAY_MODE='live', SEPAY_WEBHOOK_SECRET='policy-test-key', PUBLIC_SITE_URL='https://nhatro.example',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='owner@example.com',
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FairDepositPolicyTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('fair-owner', role='owner')
        self.tenant = User.objects.create_user('fair-tenant', role='tenant')
        BankAccount.objects.create(bank_name='MB', account_number='123456789', account_holder='CHU TRO')
        self.index = 0

    def booking(self, *, legacy=False, phone=None):
        self.index += 1
        room = Room.objects.create(room_number=f'P{self.index}', price=2700000)
        return service.create_reservation(room, guest_name=f'Khách {self.index}', phone=phone or f'090000{self.index:04}',
            email='guest@gmail.com', accepted=True, planned_arrival_at=None if legacy else timezone.now()+timedelta(days=2))

    def pay(self, booking, amount=300000):
        self.index += 1
        receive_event({'id':1000+self.index, 'transferAmount':amount, 'transactionDate':timezone.now().isoformat(),
            'transferType':'in', 'accountNumber':'123456789', 'referenceCode':f'BANK-{self.index}',
            'content':booking.code, 'gateway':'MBBank'})
        booking.refresh_from_db()

    def funded(self, *, legacy=False):
        booking = self.booking(legacy=legacy)
        self.pay(booking)
        return booking

    def cancel_exception(self, booking):
        service.cancel_reservation(booking.pk, reason='Sự kiện cần đối chiếu', category='exception')
        booking.refresh_from_db()

    def token(self, booking):
        booking.refresh_from_db()
        return settlement.proposal_token(booking)

    def test_new_guest_change_of_mind_is_disclosed_and_retains_only_the_agreed_deposit(self):
        booking = self.funded()
        response = self.client.get(reverse('reservation_status', args=[booking.token]))
        self.assertContains(response, 'không hoàn theo chính sách đã đồng ý')
        self.assertContains(response, 'name="category"')
        url = reverse('reservation_cancel', args=[booking.token])
        for data in ({'reason':'Đổi kế hoạch','confirm':'on'}, {'reason':'Đổi kế hoạch','category':'change_of_mind'}):
            self.client.post(url, data)
            booking.refresh_from_db()
            self.assertEqual(booking.status, 'held')
        self.client.post(url, {'reason':'Đổi kế hoạch','category':'change_of_mind','confirm':'on'})
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'cancelled')
        self.assertEqual(booking.settlement, 'forfeited')
        self.assertEqual(settlement.net_forfeit(booking), 300000)
        self.assertEqual(service.balance(booking), 0)
        self.assertTrue(is_free(booking.room))

    def test_overpayment_is_not_forfeited_when_guest_changes_their_mind(self):
        booking = self.funded()
        self.pay(booking, 50000)
        service.cancel_reservation(booking.pk, reason='Đổi ý', category='change_of_mind')
        booking.refresh_from_db()
        self.assertEqual(settlement.net_forfeit(booking), 300000)
        self.assertEqual(service.balance(booking), 50000)
        self.assertEqual(booking.settlement, 'refund_due')
        service.refund(booking.pk, owner=self.owner, amount=50000, reference='REF-EXCESS', note='Hoàn phần chuyển dư')
        self.assertEqual(service.balance(booking), 0)

    def test_cancel_before_holding_returns_partial_money_and_does_not_charge_a_penalty(self):
        booking = self.booking()
        self.pay(booking, 150000)
        service.cancel_reservation(booking.pk, reason='Dừng yêu cầu')
        booking.refresh_from_db()
        self.assertEqual(booking.settlement, 'refund_due')
        self.assertFalse(booking.entries.filter(kind='forfeit').exists())
        self.assertEqual(service.balance(booking), 150000)
        self.assertEqual(booking.compensation_due, 0)

    def test_no_show_opens_review_and_releases_room_without_automatic_forfeiture(self):
        booking = self.funded()
        with patch('django.utils.timezone.now', return_value=booking.hold_until):
            service.expire_reservations()
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'expired')
        self.assertEqual(booking.review_state, 'open')
        self.assertEqual(booking.settlement, 'review')
        self.assertFalse(booking.entries.filter(kind='forfeit').exists())
        self.assertEqual(service.balance(booking), 300000)
        self.assertTrue(is_free(booking.room))

    def test_force_majeure_review_can_return_all_money_without_forfeiture(self):
        booking = self.funded()
        self.cancel_exception(booking)
        self.assertEqual(booking.review_state, 'open')
        settlement.propose_resolution(booking.pk, self.owner, resolution='refund_full', note='Đã đối chiếu nguyên nhân khách quan')
        booking.refresh_from_db()
        self.assertEqual(booking.review_state, 'resolved')
        self.assertEqual(booking.compensation_due, 0)
        self.assertEqual(service.balance(booking), 300000)
        self.assertFalse(booking.entries.filter(kind='refund').exists())
        service.refund(booking.pk, owner=self.owner, amount=300000, reference='REF-UNAVOIDABLE', note='Đã hoàn thực tế')
        booking.refresh_from_db()
        self.assertEqual(booking.settlement, 'refunded')

    def test_valid_reason_support_request_keeps_deposit_for_review_and_can_receive_full_refund(self):
        booking=self.funded()
        self.assertContains(self.client.get(reverse('reservation_status',args=[booking.token])),
                            'Có lý do chính đáng, đề nghị hỗ trợ hoàn cọc')
        self.client.post(reverse('reservation_cancel',args=[booking.token]),{
            'category':'support','reason':'Có việc gia đình khẩn cấp, đã báo chủ trọ trước ngày nhận phòng',
            'confirm':'on'})
        booking.refresh_from_db()
        self.assertEqual((booking.status,booking.review_state,booking.cancellation_category),('cancelled','open','support'))
        self.assertEqual(service.balance(booking),300000)
        self.assertFalse(booking.entries.filter(kind='forfeit').exists())
        self.assertTrue(is_free(booking.room))
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse('reservation_detail',args=[booking.pk])),
                            'Khách đề nghị hỗ trợ hoàn cọc vì lý do chính đáng')
        settlement.propose_resolution(booking.pk,self.owner,resolution='refund_full',note='Đã đối chiếu, hỗ trợ hoàn đủ cọc')
        booking.refresh_from_db()
        self.assertEqual(booking.settlement,'refund_due')
        self.assertFalse(booking.entries.filter(kind='refund').exists())
        service.refund(booking.pk,owner=self.owner,amount=300000,reference='REF-SUPPORT',note='Đã chuyển hoàn')
        booking.refresh_from_db()
        self.assertEqual(booking.settlement,'refunded')

    def test_owner_fault_returns_principal_and_owes_an_equal_separate_penalty(self):
        booking = self.funded()
        service.cancel_reservation(booking.pk, actor=self.owner, category='owner_fault', reason='Không giao được phòng đã cam kết')
        booking.refresh_from_db()
        self.assertEqual(booking.compensation_due, 300000)
        self.assertEqual(service.balance(booking), 300000)
        settlement.record_compensation(booking.pk, self.owner, amount=300000, reference='PEN-001', note='Đã chuyển khoản riêng')
        self.assertEqual(service.balance(booking), 300000)
        self.assertEqual(settlement.compensation_remaining(booking), 0)
        service.refund(booking.pk, owner=self.owner, amount=300000, reference='REF-001', note='Hoàn cọc')
        self.assertEqual(service.balance(booking), 0)
        self.assertEqual(booking.entries.count(), 3)

    def test_owner_cannot_classify_a_guest_request_as_automatic_forfeiture(self):
        booking = self.funded()
        with self.assertRaises(ValidationError):
            service.cancel_reservation(booking.pk, actor=self.owner, category='change_of_mind', reason='Gán lỗi cho khách')
        service.cancel_reservation(booking.pk, actor=self.owner, category='guest_request', reason='Khách liên hệ xin hủy')
        booking.refresh_from_db()
        self.assertEqual(booking.review_state, 'open')
        self.assertEqual(service.balance(booking), 300000)

    def test_proposal_does_not_move_money_until_customer_accepts(self):
        booking = self.funded()
        self.cancel_exception(booking)
        settlement.propose_resolution(booking.pk, self.owner, resolution='proposal', refund_amount=100000, note='Hai bên xem xét hoàn một phần')
        booking.refresh_from_db()
        self.assertEqual(booking.review_state, 'proposed')
        self.assertEqual(service.balance(booking), 300000)
        self.assertFalse(booking.entries.filter(kind='forfeit').exists())
        with self.assertRaises(ValidationError):
            service.refund(booking.pk, owner=self.owner, amount=100000, reference='EARLY', note='Bỏ qua đối chiếu')
        url = reverse('reservation_deposit_response', args=[booking.token])
        self.client.post(url, {'action':'accept','proposal_token':self.token(booking)})
        self.assertEqual(service.balance(booking), 300000)
        self.client.post(url, {'action':'accept','confirm':'on','proposal_token':self.token(booking)})
        booking.refresh_from_db()
        self.assertEqual(service.balance(booking), 100000)
        self.assertEqual(settlement.net_forfeit(booking), 200000)
        service.refund(booking.pk, owner=self.owner, amount=100000, reference='REF-PART', note='Hoàn phần đã thống nhất')
        booking.refresh_from_db()
        self.assertEqual(booking.settlement, 'settled')

    def test_declining_proposal_keeps_review_open_without_deducting_money(self):
        booking = self.funded()
        self.cancel_exception(booking)
        settlement.propose_resolution(booking.pk, self.owner, resolution='proposal', refund_amount=0, note='Đề xuất giữ cọc')
        settlement.respond_resolution(booking.pk, accept=False, note='Tôi có thông tin cần bổ sung')
        booking.refresh_from_db()
        self.assertEqual(booking.review_state, 'disputed')
        self.assertEqual(service.balance(booking), 300000)
        self.assertFalse(booking.entries.filter(kind='forfeit').exists())

    def test_old_proposal_token_cannot_accept_revised_amounts_or_notes(self):
        booking = self.funded()
        self.cancel_exception(booking)
        settlement.propose_resolution(booking.pk, self.owner, resolution='proposal', refund_amount=200000, note='Đề xuất lần đầu')
        old = self.token(booking)
        settlement.propose_resolution(booking.pk, self.owner, resolution='proposal', refund_amount=0, note='Đề xuất đã sửa')
        with self.assertRaises(ValidationError):
            settlement.respond_resolution(booking.pk, accept=True, token=old)
        with self.assertRaises(ValidationError):
            settlement.respond_resolution(booking.pk, accept=True, token='tampered')
        self.assertEqual(service.balance(booking), 300000)

    def test_extra_bank_money_makes_an_existing_proposal_stale_and_must_be_returned(self):
        booking = self.funded()
        self.cancel_exception(booking)
        settlement.propose_resolution(booking.pk, self.owner, resolution='proposal', refund_amount=100000, note='Đề xuất ban đầu')
        token = self.token(booking)
        self.pay(booking, 50000)
        with self.assertRaises(ValidationError):
            settlement.respond_resolution(booking.pk, accept=True, token=token)
        with self.assertRaises(ValidationError):
            settlement.propose_resolution(booking.pk, self.owner, resolution='proposal', refund_amount=0, note='Không hoàn phần dư')
        self.assertFalse(booking.entries.filter(kind='forfeit').exists())

    def test_a_guest_can_request_review_after_change_of_mind_without_silent_restoration(self):
        booking = self.funded()
        service.cancel_reservation(booking.pk, reason='Đổi ý', category='change_of_mind')
        settlement.request_review(booking.pk, reason='Tôi đề nghị đối chiếu lại nguyên nhân')
        booking.refresh_from_db()
        self.assertEqual(booking.review_state, 'open')
        self.assertEqual(service.balance(booking), 0)
        self.assertEqual(settlement.net_forfeit(booking), 300000)
        settlement.propose_resolution(booking.pk, self.owner, resolution='refund_full', note='Đã đối chiếu, chấp thuận hoàn đủ')
        self.assertEqual(service.balance(booking), 300000)
        self.assertEqual(settlement.net_forfeit(booking), 0)

    def test_legacy_terms_and_existing_snapshots_keep_their_original_refund_rule(self):
        for version in ('20261202-2','20261203-1'):
            booking = self.funded(legacy=True)
            original = 'Khách hủy trước hạn được hoàn đủ cọc đã nhận.'
            booking.policy_version, booking.policy_snapshot = version, original
            booking.save(update_fields=['policy_version','policy_snapshot'])
            service.cancel_reservation(booking.pk, reason='Đổi kế hoạch')
            booking.refresh_from_db()
            self.assertEqual(booking.settlement, 'refund_due')
            self.assertEqual(booking.policy_snapshot, original)
            self.assertFalse(booking.entries.filter(kind='forfeit').exists())

    def test_same_contact_can_still_reserve_two_rooms_for_relatives(self):
        first = self.booking(phone='0901234567')
        second = self.booking(phone='0901234567')
        self.pay(first)
        self.pay(second)
        self.assertEqual(first.status, 'held')
        self.assertEqual(second.status, 'held')
        self.assertNotEqual(first.room_id, second.room_id)

    def test_compensation_cannot_exceed_liability_or_reuse_an_outgoing_reference(self):
        booking = self.funded()
        service.cancel_reservation(booking.pk, actor=self.owner, category='owner_fault', reason='Không giao được phòng')
        with self.assertRaises(ValidationError):
            settlement.record_compensation(booking.pk, self.owner, amount=300001, reference='BAD', note='Quá mức')
        service.refund(booking.pk, owner=self.owner, amount=300000, reference='SAME-REF', note='Hoàn cọc')
        with self.assertRaises(ValidationError):
            settlement.record_compensation(booking.pk, self.owner, amount=300000, reference='same-ref', note='Trùng chuyển khoản')
        booking.refresh_from_db()
        self.assertEqual(settlement.compensation_remaining(booking), 300000)

    def test_overview_keeps_unpaid_penalty_visible_after_principal_is_refunded(self):
        booking = self.funded()
        service.cancel_reservation(booking.pk, actor=self.owner, category='owner_fault', reason='Không giao được phòng')
        service.refund(booking.pk, owner=self.owner, amount=300000, reference='OVERVIEW-REF', note='Hoàn đủ cọc')
        self.client.force_login(self.owner)
        response = self.client.get(reverse('owner_dashboard'))
        self.assertContains(response, 'Phạt cọc chờ chi trả')
        settlement.record_compensation(booking.pk, self.owner, amount=300000, reference='OVERVIEW-PEN', note='Đã chi trả')
        self.assertNotContains(self.client.get(reverse('owner_dashboard')), 'Phạt cọc chờ chi trả')

    def test_recipient_snapshot_is_not_rewritten_when_contact_account_changes(self):
        booking = self.funded()
        self.cancel_exception(booking)
        settlement.propose_resolution(booking.pk, self.owner, resolution='refund_full', note='Hoàn đủ sau đối chiếu')
        service.refund(booking.pk, owner=self.owner, amount=300000, reference='DEST-SNAPSHOT', note='Đã chuyển',
                       beneficiary_bank='MB', beneficiary_account='0000123456', beneficiary_name='NGUOI NHAN')
        entry = booking.entries.get(kind='refund')
        booking.refund_account='9999999999'
        booking.save(update_fields=['refund_account'])
        self.client.force_login(self.owner)
        response = self.client.get(reverse('reservation_entry_print', args=[booking.pk,entry.pk]))
        self.assertContains(response, '0000123456')
        self.assertNotContains(response, '9999999999')

    def test_report_keeps_compensation_separate_from_principal_and_invoice_revenue(self):
        from reports.services import build_report, ReportPeriod
        booking = self.funded()
        service.cancel_reservation(booking.pk, actor=self.owner, category='owner_fault', reason='Không giao được phòng')
        settlement.record_compensation(booking.pk, self.owner, amount=300000, reference='REPORT-PEN', note='Phạt cọc')
        service.refund(booking.pk, owner=self.owner, amount=300000, reference='REPORT-REF', note='Hoàn cọc')
        day = timezone.localdate()
        report = build_report(ReportPeriod(day.year,day.month))
        self.assertEqual(report['booking_deposit_held'], 0)
        self.assertEqual(report['booking_compensation_paid'], 300000)
        self.assertEqual(report['cash_in'], 300000)
        self.assertEqual(report['cash_out'], 600000)
        self.assertEqual(report['cash_received'], 0)

    def test_owner_review_permissions_and_guest_private_response_scope(self):
        booking = self.funded()
        self.cancel_exception(booking)
        with self.assertRaises(ValidationError):
            settlement.propose_resolution(booking.pk, self.tenant, resolution='refund_full', note='Không có quyền')
        with self.assertRaises(ValidationError):
            settlement.record_compensation(booking.pk, self.tenant, amount=1, reference='X', note='Không có quyền')
        url = reverse('reservation_deposit_response', args=[booking.token])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(reverse('reservation_deposit_response', args=['00000000-0000-0000-0000-000000000000']),
                                         {'action':'accept','confirm':'on'}).status_code, 404)

    def test_outdated_proposal_email_is_skipped_when_owner_revises_it(self):
        booking = self.funded()
        self.cancel_exception(booking)
        settlement.propose_resolution(booking.pk, self.owner, resolution='proposal', refund_amount=100000, note='Thông tin cũ')
        old = booking.events.filter(title='Đề xuất xử lý tiền cọc').latest('pk')
        settlement.propose_resolution(booking.pk, self.owner, resolution='proposal', refund_amount=200000, note='Thông tin mới')
        self.assertEqual(service.send_reservation_emails(event_ids=[old.pk]), 0)
        self.assertFalse(mail.outbox)

    def test_print_documents_and_guest_page_show_liability_without_claiming_payment(self):
        booking = self.funded()
        service.cancel_reservation(booking.pk, actor=self.owner, category='owner_fault', reason='Không giao được phòng')
        guest = self.client.get(reverse('reservation_status',args=[booking.token]))
        self.assertContains(guest, 'Còn phải chi trả')
        self.client.force_login(self.owner)
        printed = self.client.get(reverse('reservation_print', args=[booking.pk]))
        self.assertContains(printed, 'Phạt cọc chủ trọ phải chi trả riêng')
        self.assertContains(printed, 'Đã chi trả: 0')
        self.assertEqual(printed.context['compensation_remaining'], 300000)
