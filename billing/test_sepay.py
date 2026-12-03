import hashlib
import hmac
import json
import sqlite3
import tempfile
import time
from contextlib import closing
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Tenant, User
from . import sepay, services
from .models import BankAccount, Invoice, Payment, PaymentNotice, SePayTransaction, TransferIntent
from .test_transfers import TransferBase


@override_settings(SEPAY_MODE='sandbox', SEPAY_WEBHOOK_SECRET='test-secret-only')
class SePayFixture(TransferBase):
    def setUp(self):
        services.configure_bank_account(bank_name='MB Bank', account_number='0000000001', account_holder='NGUYEN VAN TEST')
        self.checkout = sepay.checkout_context(self.invoice, self.invoice.total_amount)
        self.code = self.checkout['transfer_content']
        self.url = reverse('sepay_webhook', args=['sandbox'])

    def payload(self, **changes):
        data = dict(id=101, gateway='MBBank', transactionDate=timezone.localtime().strftime('%Y-%m-%d %H:%M:%S'),
                    accountNumber='0000000001', subAccount=None, code=self.code,
                    content=f'Thanh toan {self.code}', transferType='in',
                    transferAmount=int(self.invoice.total_amount), referenceCode='FT101')
        data.update(changes)
        return data

    def send(self, data=None, *, stamp=None, secret='test-secret-only', body=None, client=None, url=None):
        body = body if body is not None else json.dumps(data or self.payload(), ensure_ascii=False).encode()
        stamp = str(stamp if stamp is not None else int(time.time()))
        signature = 'sha256=' + hmac.new(secret.encode(), stamp.encode() + b'.' + body, hashlib.sha256).hexdigest()
        return (client or self.client).post(url or self.url, data=body, content_type='application/json',
            HTTP_X_SEPAY_TIMESTAMP=stamp, HTTP_X_SEPAY_SIGNATURE=signature)


class SePayTests(SePayFixture):
    def test_valid_transfer_creates_receipt_and_settles_invoice_without_login(self):
        response = self.send(client=Client(enforce_csrf_checks=True))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {'success': True})
        payment = Payment.objects.get()
        self.assertEqual(payment.amount, self.invoice.total_amount)
        self.assertEqual(payment.method, Payment.Method.CHUYEN_KHOAN)
        self.assertIsNone(payment.recorded_by)
        self.assert_status(self.invoice, Invoice.Status.DA_THANH_TOAN)
        self.assertEqual(SePayTransaction.objects.get().payment, payment)
        self.client.force_login(self.tenant_user)
        for name in ['my_payment_detail', 'my_payment_print']:
            page=self.client.get(reverse(name, args=[payment.pk]))
            self.assertContains(page, 'Ngân hàng')
            self.assertNotContains(page, 'Hệ thống · SePay')
        self.assertNotContains(self.client.get(reverse('my_payment_print', args=[payment.pk])), 'DỮ LIỆU THỬ NGHIỆM')

    def test_partial_transfer_then_top_up_recalculates_balance_and_qr(self):
        self.send(self.payload(transferAmount=1000000))
        self.assertEqual(self.invoice.total_paid(), 1000000)
        remaining = self.invoice.total_amount - 1000000
        checkout = sepay.checkout_context(self.invoice, remaining)
        self.assertEqual(checkout['transfer_content'], self.code)
        self.assertEqual(checkout['payment_remaining'], remaining)
        self.send(self.payload(id=102, referenceCode='FT102', transferAmount=int(remaining)))
        self.assertEqual(Payment.objects.count(), 2)
        self.assert_status(self.invoice, Invoice.Status.DA_THANH_TOAN)
        self.assertFalse(sepay.checkout_context(self.invoice, 0)['payment_ready'])

    def test_duplicate_event_and_duplicate_bank_reference_do_not_double_credit(self):
        payload = self.payload(transferAmount=100000)
        for data in [payload, payload, {**payload, 'id': 999}]:
            self.assertEqual(self.send(data).status_code, 201)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(SePayTransaction.objects.count(), 1)
        self.assertEqual(self.invoice.total_paid(), 100000)

    def test_duplicate_with_changed_amount_is_rejected(self):
        self.send(self.payload(transferAmount=100000))
        self.assertEqual(self.send(self.payload(transferAmount=200000)).status_code, 400)
        self.assertEqual(self.invoice.total_paid(), 100000)

    def test_replayed_receipt_after_void_does_not_restore_voided_payment(self):
        self.send()
        from .services import void_payment
        void_payment(Payment.objects.get(), actor=self.owner, reason='Kiểm tra sao kê')
        self.send()
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(self.invoice.total_paid(), 0)

    def test_bad_signature_missing_signature_expiry_future_timestamp_and_tampering(self):
        self.assertEqual(self.client.post(self.url, data='{}', content_type='application/json').status_code, 401)
        for options in [{'secret': 'wrong'}, {'stamp': int(time.time()) - 301}, {'stamp': int(time.time()) + 301}]:
            with self.subTest(options=options):
                self.assertEqual(self.send(**options).status_code, 401)
        self.assertFalse(sepay.verify_signature(b'changed', str(int(time.time())), 'sha256=' + 'a'*64))
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(SePayTransaction.objects.exists())

    def test_malformed_payload_is_rejected_without_creating_financial_records(self):
        for change in [{'id': True}, {'id': -1}, {'transferAmount': 0}, {'transferAmount': -10},
                       {'transferAmount': 100.5}, {'transferAmount': 'NaN'}, {'transferAmount': True},
                       {'transactionDate': 'invalid'}, {'accountNumber': None}, {'gateway': None},
                       {'transferType': 'unknown'}, {'content': ['bad']}]:
            with self.subTest(change=change):
                self.assertEqual(self.send(self.payload(**change)).status_code, 400)
        for raw in [b'{', b'null', b'[]', b'"hello"']:
            self.assertEqual(self.send(body=raw).status_code, 400)
        self.assertEqual(self.send(body=b' '*33000).status_code, 413)
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(SePayTransaction.objects.exists())

    def test_wrong_environment_disabled_and_missing_secret_fail_closed(self):
        self.assertEqual(self.send(url=reverse('sepay_webhook', args=['live'])).status_code, 503)
        for config in [dict(SEPAY_MODE='disabled'), dict(SEPAY_WEBHOOK_SECRET='')]:
            with override_settings(**config):
                self.assertEqual(self.send().status_code, 503)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.client.post(self.url, data='a=1', content_type='text/plain').status_code, 415)
        self.assertFalse(Payment.objects.exists())

    def test_wrong_receiver_outgoing_other_bank_and_va_are_logged_without_receipts(self):
        for i, change in enumerate([{'accountNumber': '99999'}, {'transferType': 'out'},
                                    {'gateway': 'ACB'}, {'subAccount': 'VA123'}]):
            self.send(self.payload(id=200+i, referenceCode=f'FT{200+i}', **change))
        self.assertEqual(SePayTransaction.objects.filter(status='ignored').count(), 4)
        self.assertFalse(Payment.objects.exists())

    def test_missing_unknown_ambiguous_or_embedded_code_is_held_for_review(self):
        for i, text in enumerate(['P101 T11.2026', 'MT'+'B'*20, 'X'+self.code+'X',
                                   self.code+' MT'+'B'*20]):
            self.send(self.payload(id=300+i, referenceCode=f'FT{300+i}', code=None, content=text))
        self.assertEqual(SePayTransaction.objects.filter(status='review').count(), 4)
        self.assertFalse(Payment.objects.exists())

    def test_code_can_be_extracted_from_content_when_provider_code_is_null(self):
        self.assertEqual(self.send(self.payload(code=None)).status_code, 201)
        self.assertEqual(Payment.objects.count(), 1)

    def test_overpayment_and_already_paid_invoice_are_reviewed(self):
        self.send(self.payload(transferAmount=int(self.invoice.total_amount)+1))
        self.assertEqual(SePayTransaction.objects.get().status, 'review')
        self.assertFalse(Payment.objects.exists())
        services.record_payment(self.invoice, amount=self.invoice.total_amount)
        self.send(self.payload(id=102, referenceCode='FT102'))
        self.assertEqual(SePayTransaction.objects.filter(status='review').count(), 2)
        self.assertEqual(Payment.objects.count(), 1)

    def test_old_and_future_transactions_are_reviewed(self):
        for i, offset in enumerate([-2, 2]):
            date = (timezone.localtime() + timedelta(days=offset)).strftime('%Y-%m-%d %H:%M:%S')
            self.send(self.payload(id=400+i, referenceCode=f'FT{400+i}', transactionDate=date))
        self.assertEqual(SePayTransaction.objects.filter(status='review').count(), 2)
        self.assertFalse(Payment.objects.exists())

    def test_pending_legacy_notice_blocks_auto_credit_and_new_reports(self):
        with override_settings(SEPAY_MODE='disabled'):
            services.report_payment(self.invoice, self.tenant)
        self.send()
        self.assertEqual(SePayTransaction.objects.get().status, 'review')
        self.assertFalse(Payment.objects.exists())
        with self.assertRaisesMessage(ValidationError, 'tự động'):
            services.report_payment(self.invoice, self.tenant)

    def test_changed_receiver_does_not_accept_old_account_intent(self):
        services.configure_bank_account(bank_name='MB Bank', account_number='0000000002', account_holder='TEST')
        self.send()
        self.assertEqual(SePayTransaction.objects.get().status, 'ignored')
        self.assertFalse(Payment.objects.exists())
        new = sepay.checkout_context(self.invoice, self.invoice.total_amount)
        self.assertNotEqual(new['transfer_content'], self.code)

    def test_status_endpoint_requires_invoice_membership_and_never_caches(self):
        url = reverse('my_payment_status', args=[self.invoice.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.tenant_user)
        response = self.client.get(url)
        self.assertEqual(response.json()['remaining'], self.invoice.total_amount)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.send()
        self.assertTrue(self.client.get(url).json()['settled'])
        other = User.objects.create_user('outsider-sepay', role='tenant')
        Tenant.objects.create(user=other, full_name='Other', id_card_number='555555555555', phone='0901234567')
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_tenant_checkout_shows_two_methods_qr_and_no_secret_or_self_confirmation(self):
        self.client.force_login(self.tenant_user)
        for url in [reverse('my_room'), reverse('my_invoice_detail', args=[self.invoice.pk])]:
            response = self.client.get(url)
            for text in ['Tiền mặt', 'Chuyển khoản', self.code, '/ma-qr/', 'data-payment-status=']:
                self.assertContains(response, text)
            self.assertNotContains(response, 'thử nghiệm')
            self.assertNotContains(response, 'test-secret-only')
            self.assertNotContains(response, 'Tôi đã chuyển khoản')
        self.send()
        response = self.client.get(reverse('my_invoice_detail', args=[self.invoice.pk]))
        self.assertContains(response, 'Đã thanh toán đủ')
        self.assertNotContains(response, 'data-payment-qr')

    def test_missing_bank_or_secret_never_renders_a_qr(self):
        BankAccount.objects.all().delete()
        self.client.force_login(self.tenant_user)
        response = self.client.get(reverse('my_invoice_detail', args=[self.invoice.pk]))
        self.assertContains(response, 'Chủ trọ chưa cập nhật')
        self.assertNotContains(response, 'data-payment-qr')
        with override_settings(SEPAY_WEBHOOK_SECRET=''):
            self.assertFalse(sepay.checkout_context(self.invoice, self.invoice.total_amount)['payment_ready'])

    def test_local_qr_endpoint_requires_membership_and_returns_uncached_png(self):
        url = reverse('my_payment_qr', args=[self.invoice.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.tenant_user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertIn('no-store', response['Cache-Control'])
        self.send()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_local_qr_contains_exact_bank_amount_and_reference(self):
        from .vietqr import transfer_payload
        # Public interoperability vector for NAPAS QRIBFTTA.
        expected = '00020101021238570010A00000072701270006970415011300110019324180208QRIBFTTA530370454061200005802VN62170813ung ho lu lut6304C15C'
        result = transfer_payload('970415', '0011001932418', 120000, 'ung ho lu lut')
        self.assertEqual(result, expected)
        result = transfer_payload('970422', '0000000001', 1745000, self.code)
        self.assertIn('000697042201100000000001', result)
        self.assertIn('54071745000', result)
        self.assertIn('0822' + self.code, result)

    def test_owner_can_resolve_once_with_audit_and_tenant_cannot(self):
        self.send(self.payload(code=None, content='Chuyen tien'))
        event = SePayTransaction.objects.get()
        url = reverse('sepay_transaction_detail', args=[event.pk])
        self.client.force_login(self.tenant_user)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('sepay_transaction_list')).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 200)
        data = dict(action='record', invoice=self.invoice.pk, note='Đã kiểm tra sao kê')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.client.post(url, data)
        self.assertEqual(Payment.objects.count(), 1)
        event.refresh_from_db()
        self.assertEqual(event.processed_by, self.owner)
        self.assertEqual(event.status, 'paid')
        self.assertEqual(event.payment.recorded_by, self.owner)

    def test_review_dismissal_needs_reason_and_cannot_create_money(self):
        self.send(self.payload(transferAmount=int(self.invoice.total_amount)+1))
        event = SePayTransaction.objects.get()
        with self.assertRaises(ValidationError):
            sepay.resolve_event(event.pk, owner=self.owner, action='dismiss', note='')
        with self.assertRaises(ValidationError):
            sepay.resolve_event(event.pk, owner=self.owner, action='record', note='Đối soát', invoice_id=self.invoice.pk)
        self.assertFalse(Payment.objects.exists())
        event = sepay.resolve_event(event.pk, owner=self.owner, action='dismiss', note='Đã hoàn lại tiền dư, đối soát riêng')
        self.assertEqual(event.status, 'ignored')
        self.assertIsNotNone(event.processed_at)


class SandboxPreparationTests(SimpleTestCase):
    def test_clone_preserves_original_and_clears_live_receiver_and_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'db.sqlite3'
            target = root / '.backups' / 'sepay-sandbox.sqlite3'
            with closing(sqlite3.connect(source)) as conn, conn:
                conn.execute('CREATE TABLE billing_bankaccount (id INTEGER)')
                conn.execute('INSERT INTO billing_bankaccount VALUES (1)')
                conn.execute('CREATE TABLE django_session (id INTEGER)')
                conn.execute('INSERT INTO django_session VALUES (1)')
            before = source.read_bytes()
            # Django commands can create a zero-byte sqlite file during checks.
            target.parent.mkdir()
            target.touch()
            config = {'default': {'NAME': target, 'ENGINE': 'django.db.backends.sqlite3'}}
            with override_settings(BASE_DIR=root, SEPAY_MODE='sandbox', DATABASES=config), \
                    patch('billing.management.commands.prepare_sepay_sandbox.connections.close_all'), \
                    patch('billing.management.commands.prepare_sepay_sandbox.call_command'):
                call_command('prepare_sepay_sandbox', stdout=StringIO())
                call_command('prepare_sepay_sandbox', stdout=StringIO())
            self.assertEqual(source.read_bytes(), before)
            with closing(sqlite3.connect(target)) as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM billing_bankaccount').fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM django_session').fetchone()[0], 0)
