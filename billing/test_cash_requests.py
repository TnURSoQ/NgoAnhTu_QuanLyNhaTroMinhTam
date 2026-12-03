from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse

from accounts.models import Tenant, User
from . import sepay, services
from .models import Invoice, Payment, PaymentNotice
from .test_transfers import TransferBase
from .test_sepay import SePayFixture


class CashRequestTests(TransferBase):
    def test_cancelling_pending_cash_request_preserves_debt_and_allows_new_method(self):
        notice=services.request_cash_payment(self.invoice,self.tenant,amount=100000)
        self.client.force_login(self.tenant_user)
        url=reverse('cancel_cash_payment',args=[self.invoice.pk])
        self.assertEqual(self.client.get(url).status_code,405)
        self.assertEqual(self.client.post(url).status_code,302)
        notice.refresh_from_db()
        self.assertEqual(notice.status,PaymentNotice.Status.DA_HUY)
        self.assertEqual(notice.processed_by,self.tenant_user)
        self.assertIsNotNone(notice.processed_at)
        self.assertEqual(self.invoice.total_paid(),0)
        self.assertFalse(Payment.objects.exists())
        with override_settings(SEPAY_MODE='disabled'):
            new=services.report_payment(self.invoice,self.tenant,amount=100000)
        self.assertEqual(new.status,PaymentNotice.Status.CHO_XAC_NHAN)

    def test_cash_cancellation_cannot_undo_a_confirmed_collection_or_another_tenant_request(self):
        notice=services.request_cash_payment(self.invoice,self.tenant,amount=100000)
        with self.assertRaises(ValidationError):
            services.cancel_cash_request(self.invoice,self.tenant,actor=self.owner)
        services.confirm_payment_notice(notice,processed_by=self.owner,amount=100000)
        with self.assertRaises(ValidationError):
            services.cancel_cash_request(self.invoice,self.tenant,actor=self.tenant_user)
        self.assertEqual(self.invoice.total_paid(),100000)

    @override_settings(SEPAY_MODE='disabled',SEPAY_WEBHOOK_SECRET='')
    def test_local_mb_qr_needs_no_webhook_and_never_confirms_a_payment(self):
        services.configure_bank_account(bank_name='MB Bank',account_number='0123456789',account_holder='NGUYEN VAN A')
        self.client.force_login(self.tenant_user)
        page=self.client.get(reverse('my_invoice_detail',args=[self.invoice.pk]))
        self.assertTrue(page.context['payment_ready'])
        self.assertFalse(page.context['payment_automatic'])
        self.assertContains(page,'data-qr-src=')
        self.assertContains(page,'Chờ ghi nhận thanh toán.')
        for text in ['thử nghiệm','Thử nghiệm','xem thử']:
            self.assertNotContains(page,text)
        qr=self.client.get(page.context['payment_qr_url'])
        self.assertEqual(qr.status_code,200)
        self.assertEqual(qr['Content-Type'],'image/png')
        self.assertTrue(qr.content.startswith(b'\x89PNG'))
        self.assertIn('no-store',qr['Cache-Control'])
        self.assertFalse(Payment.objects.exists())
        self.assertEqual(self.invoice.total_paid(),0)
        state=self.client.get(reverse('my_payment_status',args=[self.invoice.pk])).json()
        self.assertFalse(state['settled'])

    def test_request_is_pending_and_does_not_create_receipt_or_reduce_debt(self):
        request = services.request_cash_payment(self.invoice, self.tenant, amount=1000000, note='Tối nay em gửi')
        self.assertEqual(request.method, Payment.Method.TIEN_MAT)
        self.assertEqual(request.status, PaymentNotice.Status.CHO_XAC_NHAN)
        self.assertFalse(Payment.objects.exists())
        self.assertEqual(self.invoice.total_paid(), 0)
        self.assert_status(self.invoice, Invoice.Status.CHUA_THANH_TOAN)
        with self.assertRaises(ValidationError):
            services.request_cash_payment(self.invoice, self.tenant, amount=1000000)

    def test_request_requires_membership_valid_whole_amount_and_outstanding_debt(self):
        other = Tenant.objects.create(full_name='Other', id_card_number='888888889999', phone='0901234567')
        with self.assertRaises(ValidationError):
            services.request_cash_payment(self.invoice, other, amount=1)
        for amount in [0, -1, Decimal('1.1'), self.invoice.total_amount+1]:
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                services.request_cash_payment(self.invoice, self.tenant, amount=amount)
        self.assertFalse(PaymentNotice.objects.exists())
        services.record_payment(self.invoice, amount=self.invoice.total_amount)
        with self.assertRaises(ValidationError):
            services.request_cash_payment(self.invoice, self.tenant, amount=1)

    def test_tenant_form_defaults_to_cash_and_transfer_qr_is_not_loaded(self):
        self.client.force_login(self.tenant_user)
        response = self.client.get(reverse('my_invoice_detail', args=[self.invoice.pk]))
        self.assertContains(response, 'value="cash" aria-controls="paymentCash" checked')
        self.assertContains(response, 'id="paymentTransfer" hidden')
        self.assertContains(response, 'Gửi yêu cầu thanh toán tiền mặt')
        self.assertContains(response, reverse('request_cash_payment', args=[self.invoice.pk]))

    def test_submit_cash_form_then_owner_confirms_actual_cash_even_with_spoofed_method(self):
        self.client.force_login(self.tenant_user)
        url = reverse('request_cash_payment', args=[self.invoice.pk])
        self.assertEqual(self.client.post(url, {'amount':'1.000.000','note':'Tối em gửi'}).status_code, 302)
        notice = PaymentNotice.objects.get()
        self.assertEqual(notice.method, Payment.Method.TIEN_MAT)
        self.assertContains(self.client.get(reverse('my_invoice_detail', args=[self.invoice.pk])), 'đang chờ chủ trọ thu tiền')
        self.assertFalse(Payment.objects.exists())
        self.client.force_login(self.owner)
        owner_url = reverse('payment_notice_confirm', args=[notice.pk])
        response = self.client.get(owner_url)
        self.assertContains(response, 'Xác nhận đã nhận tiền mặt')
        self.assertEqual(response.context['form'].fields['method'].initial, Payment.Method.TIEN_MAT)
        response = self.client.post(owner_url, {'amount':'1.000.000','paid_date':self.today.isoformat(),
                                               'method':Payment.Method.CHUYEN_KHOAN,'note':'Đã nhận trực tiếp'})
        self.assertEqual(response.status_code, 302)
        payment = Payment.objects.get()
        self.assertEqual(payment.method, Payment.Method.TIEN_MAT)
        self.assertEqual(payment.recorded_by, self.owner)
        self.assertEqual(self.invoice.total_paid(), 1000000)
        self.client.post(owner_url, {'amount':'1.000.000','paid_date':self.today.isoformat()})
        self.assertEqual(Payment.objects.count(), 1)

    def test_cash_form_errors_stay_in_cash_panel_and_preserve_notes(self):
        self.client.force_login(self.tenant_user)
        response = self.client.post(reverse('request_cash_payment',args=[self.invoice.pk]),
                                    {'amount':str(self.invoice.total_amount+1),'note':'Giữ lại ghi chú'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'vượt quá số còn nợ')
        self.assertContains(response, 'Giữ lại ghi chú')
        self.assertEqual(response.context['selected_payment_method'], 'cash')
        self.assertFalse(PaymentNotice.objects.exists())

    def test_other_tenant_cannot_request_and_get_cannot_create_notice(self):
        url = reverse('request_cash_payment', args=[self.invoice.pk])
        self.assertEqual(self.client.post(url, {'amount':1}).status_code, 302)
        other_user = User.objects.create_user('cash-outsider',role='tenant')
        Tenant.objects.create(user=other_user,full_name='Other',id_card_number='777777779999',phone='0901234567')
        self.client.force_login(other_user)
        self.assertEqual(self.client.post(url, {'amount':1}).status_code, 404)
        self.client.force_login(self.tenant_user)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertFalse(PaymentNotice.objects.exists())

    def test_owner_rejects_without_credit_and_dashboard_labels_cash_correctly(self):
        notice = services.request_cash_payment(self.invoice,self.tenant,amount=100000)
        self.client.force_login(self.owner)
        response = self.client.get(reverse('owner_dashboard'))
        self.assertContains(response,'Yêu cầu thanh toán tiền mặt')
        from support.services import owner_notification_feed
        self.assertIn('Yêu cầu thanh toán tiền mặt',[x['title'] for x in owner_notification_feed(self.owner)])
        services.reject_payment_notice(notice,processed_by=self.owner,reject_reason='Hẹn lại giờ thu tiền')
        self.assertFalse(Payment.objects.exists())


@override_settings(SEPAY_MODE='sandbox', SEPAY_WEBHOOK_SECRET='test-secret-only')
class CashAndTransferTests(SePayFixture):
    def test_transfer_settles_invoice_with_pending_cash_request_without_claiming_cash_received(self):
        notice = services.request_cash_payment(self.invoice,self.tenant,amount=self.invoice.total_amount)
        self.assertEqual(self.send().status_code,201)
        self.assert_status(self.invoice,Invoice.Status.DA_THANH_TOAN)
        notice.refresh_from_db()
        self.assertEqual(notice.status,PaymentNotice.Status.TU_CHOI)
        self.assertIsNone(notice.payment)
        self.assertFalse(Payment.objects.filter(method=Payment.Method.TIEN_MAT).exists())
        self.client.force_login(self.tenant_user)
        self.assertContains(self.client.get(reverse('my_invoice_detail',args=[self.invoice.pk])),'Chuyển khoản thành công')

    def test_partial_transfer_then_cash_collection_has_correct_remaining_and_methods(self):
        notice = services.request_cash_payment(self.invoice,self.tenant,amount=self.invoice.total_amount)
        self.send(self.payload(transferAmount=1000000))
        remaining=self.invoice.total_amount-1000000
        self.client.force_login(self.owner)
        response=self.client.get(reverse('payment_notice_confirm',args=[notice.pk]))
        self.assertEqual(response.context['form'].initial['amount'],remaining)
        services.confirm_payment_notice(notice,processed_by=self.owner,amount=remaining)
        self.assert_status(self.invoice,Invoice.Status.DA_THANH_TOAN)
        self.assertEqual(Payment.objects.filter(method=Payment.Method.TIEN_MAT).count(),1)
        self.assertEqual(Payment.objects.filter(method=Payment.Method.CHUYEN_KHOAN).count(),1)

    @override_settings(SEPAY_MODE='live')
    def test_live_ui_has_no_sandbox_text_and_reports_success_after_signed_bank_receipt(self):
        self.checkout=sepay.checkout_context(self.invoice,self.invoice.total_amount)
        self.code=self.checkout['transfer_content']
        self.client.force_login(self.tenant_user)
        response=self.client.get(reverse('my_invoice_detail',args=[self.invoice.pk]))
        for text in ['Thử nghiệm','thử nghiệm','không chuyển tiền thật','Không chuyển tiền thật']:
            self.assertNotContains(response,text)
        self.assertContains(response,'data-qr-src=')
        self.assertNotContains(response,'<img src=')
        self.assertEqual(self.send(url=reverse('sepay_webhook',args=['live'])).status_code,201)
        self.assertContains(self.client.get(reverse('my_invoice_detail',args=[self.invoice.pk])),'Chuyển khoản thành công')
