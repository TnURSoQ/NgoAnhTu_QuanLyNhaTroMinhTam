from datetime import date, timedelta
from decimal import Decimal
from django.core import signing
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from accounts.models import User, Tenant
from billing.models import Invoice, Payment
from rooms.models import Room, Contract, ContractTenant, RoomReservation, ReservationEntry
from support.models import MaintenanceRequest
from .services import report_period, build_report, cashbook_rows


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class SelectedAndRangeTests(TestCase):
    def setUp(self):
        self.owner=User.objects.create_user('bulk-owner',role='owner')
        self.client.force_login(self.owner)
        self.today=timezone.localdate()
        self.room=Room.objects.create(room_number='101',price=2500000)
        self.tenant=Tenant.objects.create(full_name='Nguoi thue',id_card_number='000000000012',phone='0900000012')
        self.contract=Contract.objects.create(room=self.room,start_date=self.today-timedelta(days=100),
                                              end_date=self.today+timedelta(days=365))
        ContractTenant.objects.create(contract=self.contract,tenant=self.tenant,is_representative=True)

    def invoice(self,month=1,year=2025):
        return Invoice.objects.create(contract=self.contract,month=month,year=year,room_fee=1000000,
                                      total_amount=1000000,due_date=self.today+timedelta(days=1))

    def test_all_periods_invoice_filter_and_status(self):
        first=self.invoice()
        paid=self.invoice(2)
        Payment.objects.create(invoice=paid,amount=1000000,method='tien_mat',paid_date=self.today)
        response=self.client.get(reverse('invoice_list'),{'scope':'all','status':'da_thanh_toan'})
        self.assertEqual([r['invoice'].pk for r in response.context['rows']],[paid.pk])
        response=self.client.get(reverse('invoice_list'),{'scope':'all'})
        self.assertEqual(len(response.context['rows']),2)
        self.assertContains(response,'data-bulk-id',count=4)

    def test_selected_print_contains_only_selected_documents(self):
        first=self.invoice()
        other=self.invoice(2)
        response=self.client.post(reverse('selected_action',args=['invoice']),{'action':'print','ids':[first.pk]})
        self.assertEqual(response.status_code,200)
        self.assertContains(response,f'#{first.pk}')
        self.assertNotContains(response,f'#{other.pk}')
        self.assertContains(response,'Còn phải thanh toán')

    def test_delete_preview_does_not_mutate_and_confirmation_is_required(self):
        inv=self.invoice()
        url=reverse('selected_action',args=['invoice'])
        preview=self.client.post(url,{'action':'delete','ids':[inv.pk]})
        self.assertTrue(Invoice.objects.filter(pk=inv.pk).exists())
        token=preview.context['selection']
        self.assertEqual(self.client.post(url,{'action':'confirm_delete','selection':token}).status_code,400)
        self.client.post(url,{'action':'confirm_delete','selection':token,'confirm':'yes'})
        self.assertFalse(Invoice.objects.filter(pk=inv.pk).exists())

    def test_data_changed_after_preview_blocks_whole_delete_batch(self):
        first,second=self.invoice(),self.invoice(2)
        url=reverse('selected_action',args=['invoice'])
        preview=self.client.post(url,{'action':'delete','ids':[first.pk,second.pk]})
        Payment.objects.create(invoice=second,amount=100,method='tien_mat',paid_date=self.today)
        self.client.post(url,{'action':'confirm_delete','selection':preview.context['selection'],'confirm':'yes'})
        self.assertEqual(Invoice.objects.filter(pk__in=[first.pk,second.pk]).count(),2)

    def test_active_contract_and_completed_repair_are_preserved(self):
        response=self.client.post(reverse('selected_action',args=['contract']),{'action':'delete','ids':[self.contract.pk]})
        self.assertTrue(response.context['blocked'])
        repair=MaintenanceRequest.objects.create(room=self.room,tenant=self.tenant,title='Sua den',category='dien',
                                                 description='Den hong',status='hoan_thanh')
        response=self.client.post(reverse('selected_action',args=['maintenance']),{'action':'delete','ids':[repair.pk]})
        self.assertTrue(response.context['blocked'])

    def test_cancelled_repair_can_be_deleted_after_confirmation(self):
        repair=MaintenanceRequest.objects.create(room=self.room,tenant=self.tenant,title='Huy sua',category='dien',
                                                 description='Da tu sua',status='da_huy')
        url=reverse('selected_action',args=['maintenance'])
        preview=self.client.post(url,{'action':'delete','ids':[repair.pk]})
        self.client.post(url,{'action':'confirm_delete','selection':preview.context['selection'],'confirm':'yes'})
        self.assertFalse(MaintenanceRequest.objects.filter(pk=repair.pk).exists())

    def test_tenant_and_anonymous_cannot_print_or_delete_others_records(self):
        inv=self.invoice()
        url=reverse('selected_action',args=['invoice'])
        self.client.logout()
        self.assertEqual(self.client.post(url,{'action':'print','ids':[inv.pk]}).status_code,302)
        self.client.force_login(self.tenant.user)
        self.assertEqual(self.client.post(url,{'action':'delete','ids':[inv.pk]}).status_code,302)
        self.assertTrue(Invoice.objects.filter(pk=inv.pk).exists())

    def test_ranges_include_today_and_validate_dates(self):
        for days in (7,30,60,90,365):
            period,error=report_period({'range':str(days)},strict=True)
            self.assertFalse(error)
            self.assertEqual((period.last-period.first).days,days-1)
            self.assertEqual(period.last,self.today)
        with self.assertRaises(ValueError):
            report_period({'range':'custom','date_from':'2026-12-02','date_to':'2026-12-01'},strict=True)

    def test_cross_year_range_does_not_merge_months_or_drop_receipts(self):
        inv=self.invoice()
        Payment.objects.create(invoice=inv,amount=100,method='tien_mat',paid_date=date(2025,12,31))
        Payment.objects.create(invoice=inv,amount=200,method='chuyen_khoan',paid_date=date(2026,1,1))
        period,_=report_period({'range':'custom','date_from':'2025-12-31','date_to':'2026-01-02'},strict=True)
        result=build_report(period)
        self.assertEqual(result['cash_received'],300)
        self.assertEqual([r['label'] for r in result['months']],['12/2025','01/2026'])
        self.assertEqual(result['charts']['collections']['cash'],[100,0,0])
        self.assertEqual(result['charts']['collections']['bank'],[0,200,0])

    def test_long_custom_range_groups_invoice_values_by_issue_date(self):
        inv=self.invoice(month=1,year=2025)
        period,_=report_period({'range':'365'},strict=True)
        result=build_report(period)
        self.assertEqual(result['invoice_total'],1000000)
        self.assertEqual(sum(result['charts']['collections']['invoice']),1000000)
        self.assertEqual(result['charts']['collections']['invoice'][-1],1000000)

    def test_booking_deposit_cashbook_exports_without_contract_and_without_rent_revenue(self):
        booking=RoomReservation.objects.create(room=self.room,guest_name='Khach dat',phone='0900000013',
            email='guest@example.com',payment_deadline=timezone.now()+timedelta(minutes=30),policy_version='v1',policy_snapshot='Policy')
        ReservationEntry.objects.create(reservation=booking,kind='receive',amount=300000)
        period,_=report_period({'range':'7'},strict=True)
        result=build_report(period)
        self.assertEqual(result['cash_received'],0)
        self.assertEqual(result['booking_deposit_held'],300000)
        self.assertEqual(result['cash_in'],300000)
        for name in ('report_dashboard','cashbook_csv','report_excel','report_print'):
            response=self.client.get(reverse(name),{'range':'7'})
            self.assertEqual(response.status_code,200,name)

    def test_main_pages_filters_and_professional_prints_render(self):
        inv=self.invoice()
        for name,args in [('invoice_list',[]),('contract_list',[]),('maintenance_list',[]),
                           ('appointments_print',[]),('contract_print',[self.contract.pk]),('invoice_print',[inv.pk])]:
            self.assertEqual(self.client.get(reverse(name,args=args)).status_code,200,name)
        for kind,obj in [('contract',self.contract)]:
            self.assertEqual(self.client.post(reverse('selected_action',args=[kind]),
                             {'action':'print','ids':[obj.pk]}).status_code,200)
