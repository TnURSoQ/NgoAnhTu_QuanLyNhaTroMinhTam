from datetime import timedelta

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from billing.models import UtilityRate
from billing.services import create_invoice
from .services import create_contract
from .test_contracts import make_room, make_tenant


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ContractUtilityInformationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today=timezone.localdate()
        cls.owner=User.objects.create_user('utility-owner',role='owner')
        cls.rate=UtilityRate.objects.create(electric_price=3500,water_price=50000,
            water_billing_method='per_person',effective_date=cls.today-timedelta(days=60))
        cls.room=make_room('101',price=2500000)
        cls.tenant=make_tenant('012345678991','Nguyễn Minh Anh')
        cls.other=make_tenant('012345678992','Trần Thị An')
        cls.contract=create_contract(cls.room,[cls.tenant,cls.other],cls.tenant,
            cls.today-timedelta(days=30),cls.today+timedelta(days=365),0,
            initial_electric=100,service_ids=[])
        cls.tenant.refresh_from_db()

    def contract_pages(self):
        for user,names in [(self.owner,['contract_detail','contract_print']),
                           (self.tenant.user,['my_contract_detail','my_contract_print'])]:
            self.client.force_login(user)
            for name in names:
                yield self.client.get(reverse(name,args=[self.contract.pk]))

    def test_owner_and_tenant_contracts_and_prints_show_water_price_and_calculation(self):
        for response in self.contract_pages():
            self.assertEqual(response.status_code,200)
            self.assertContains(response,'50.000 đ/người/tháng')
            self.assertContains(response,'3.500 đ/kWh')
            self.assertContains(response,'Tiền nước = đơn giá × số người tính nước trong kỳ.')
            self.assertContains(response,'không chia theo ngày ở')
        self.client.force_login(self.owner)
        form=self.client.get(reverse('contract_create'))
        self.assertContains(form,'50.000 đ/người/tháng')
        self.assertNotIn('initial_water',form.context['form'].fields)

    def test_metered_mode_shows_unit_price_and_meter_formula(self):
        UtilityRate.objects.create(electric_price=3500,water_price=17000,
            water_billing_method='metered',effective_date=self.today)
        for response in self.contract_pages():
            self.assertContains(response,'17.000 đ/m³')
            self.assertContains(response,'chỉ số mới − chỉ số cũ')
            self.assertNotContains(response,'không chia theo ngày ở')
        self.client.force_login(self.owner)
        form=self.client.get(reverse('contract_create'))
        self.assertContains(form,'17.000 đ/m³')
        self.assertIn('initial_water',form.context['form'].fields)

    def test_missing_configuration_is_explicit_instead_of_inventing_a_water_price(self):
        UtilityRate.objects.all().delete()
        for response in self.contract_pages():
            self.assertContains(response,'Chưa cấu hình' if response.wsgi_request.user.role=='owner' else 'Vui lòng liên hệ chủ trọ')
            self.assertNotContains(response,'50.000 đ/người/tháng')
        self.client.force_login(self.owner)
        form=self.client.get(reverse('contract_create'))
        self.assertContains(form,'Chưa cấu hình đơn giá nước')

    def test_displaying_new_current_rate_never_rewrites_an_issued_bill(self):
        invoice=create_invoice(room=self.room,month=self.today.month,year=self.today.year,
            new_electric=110,water_people_count=2)
        self.assertEqual(invoice.water_fee,100000)
        UtilityRate.objects.create(electric_price=4000,water_price=70000,
            water_billing_method='per_person',effective_date=self.today)
        self.client.force_login(self.owner)
        with CaptureQueriesContext(connection) as queries:
            response=self.client.get(reverse('contract_detail',args=[self.contract.pk]))
            printed=self.client.get(reverse('contract_print',args=[self.contract.pk]))
        self.assertContains(response,'70.000 đ/người/tháng')
        self.assertContains(printed,'70.000 đ/người/tháng')
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('UPDATE','INSERT','DELETE')) for q in queries))
        invoice.refresh_from_db()
        self.assertEqual(invoice.water_unit_price,50000)
        self.assertEqual(invoice.water_people_count,2)
        self.assertEqual(invoice.water_fee,100000)
