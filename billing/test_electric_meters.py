from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.core.exceptions import ValidationError
from django.db import connection, IntegrityError, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .form_fields import ElectricMeterFormField, ElectricMeterInput
from .meters import electric_reading
from .models import UtilityReading, Invoice, Payment
from .test_owner import BillingBase
from .test_drafts import DraftBase


class ElectricMeterInputTests(SimpleTestCase):
    def test_vietnamese_grouping_and_whole_kwh_are_unambiguous(self):
        field = ElectricMeterFormField()
        for text, expected in [('1.611', '1611'), ('1611', '1611'), ('99.999', '99999'), ('0', '0')]:
            with self.subTest(text=text):
                self.assertEqual(field.clean(text), Decimal(expected))
        self.assertEqual(ElectricMeterInput().format_value(Decimal('1611')), '1.611')
        self.assertEqual(ElectricMeterInput().format_value(Decimal('1611.0')), '1.611')
        self.assertEqual(field.widget.attrs['inputmode'], 'numeric')

    def test_extra_decimal_digits_and_overflow_are_rejected_without_rounding(self):
        for value in ['1.611,1', '1.611,9', '1611.1', '1611,1', '0,1', '99.999,9',
                      '1.611,16', '1611.16', '1611.10', '100000', '100.000', '-1', 'NaN', 'Infinity']:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                ElectricMeterFormField().clean(value)
        for value in [Decimal('0.1'), Decimal('0.01'), Decimal('1611.9'), Decimal('1611.16'), Decimal('100000'), Decimal('NaN')]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                electric_reading(value)
        self.assertEqual(electric_reading(Decimal('1611.00')), Decimal('1611'))
        self.assertIsNone(ElectricMeterFormField(required=False).clean(''))


class ElectricMeterInvoiceTests(BillingBase):
    def test_whole_readings_are_billed_printed_and_exported_consistently(self):
        invoice = self.create(old_electric=1500, new_electric=1611)
        self.assertEqual(invoice.utility_reading.electric_usage(), 111)
        self.assertEqual(invoice.electric_fee, 388500)
        self.client.force_login(self.owner)
        for route in ('invoice_detail', 'invoice_print'):
            response = self.client.get(reverse(route, args=[invoice.pk]))
            self.assertContains(response, '1.611')
            self.assertContains(response, '111 kWh')
            self.assertNotContains(response, '1.611,')
            self.assertNotContains(response, '111,0 kWh')
        response = self.client.get(reverse('report_excel'), {'month': self.today.month, 'year': self.today.year})
        book = load_workbook(BytesIO(response.content))
        row = list(book['Đối soát điện nước'].iter_rows(min_row=2))[0]
        self.assertEqual(row[3].value, 1611)
        self.assertEqual(row[3].number_format, '#,##0')
        self.assertEqual(row[6].value, 388500)

    def test_service_and_direct_model_writes_reject_hundredths(self):
        for value in (Decimal('1611.1'), Decimal('1611.16'), Decimal('100000')):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                self.create(old_electric=0, new_electric=value)
        self.assertFalse(UtilityReading.objects.exists())
        with self.assertRaises(ValidationError):
            UtilityReading.objects.create(room=self.room, contract=self.contract, year=self.today.year,
                month=self.today.month, old_electric=0, new_electric=Decimal('0.01'))
        with self.assertRaises(ValidationError):
            type(self.contract).objects.filter(pk=self.contract.pk).update(initial_electric=Decimal('1611.16'))

    def test_previous_fractional_reading_is_preserved_and_whole_part_starts_new_period(self):
        previous = self.today.replace(day=1) - timedelta(days=1)
        reading = UtilityReading.objects.create(room=self.room, contract=self.contract, month=previous.month,
            year=previous.year, old_electric=1500, new_electric=Decimal('1611.9'), whole_kwh=False,
            old_water=10,new_water=12)
        old = Invoice.objects.create(contract=self.contract, utility_reading=reading, month=previous.month,
            year=previous.year, room_fee=2500000, electric_unit_price=3500, electric_fee=391650,
            total_amount=2891650, due_date=previous)
        payment = Payment.objects.create(invoice=old, amount=1000000, paid_date=previous)
        invoice = self.create(new_electric=1711)
        self.assertEqual(invoice.utility_reading.old_electric, 1611)
        self.assertEqual(invoice.utility_reading.electric_usage(), 100)
        self.assertEqual(invoice.electric_fee, 350000)
        self.assertTrue(invoice.utility_reading.whole_kwh)
        reading.refresh_from_db();old.refresh_from_db();payment.refresh_from_db()
        self.assertEqual(reading.new_electric, Decimal('1611.9'))
        self.assertEqual((old.electric_fee, old.total_amount, payment.amount),(391650,2891650,1000000))
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse('invoice_print',args=[old.pk])), '1.611,9')

    def test_fractional_handover_is_preserved_but_new_billing_starts_at_its_whole_part(self):
        type(self.contract).objects.filter(pk=self.contract.pk).update(initial_electric=Decimal('1611.9'),initial_water=10)
        self.contract.refresh_from_db()
        self.contract.save(update_fields=['end_date'])
        invoice=self.create(new_electric=1711)
        self.assertEqual(invoice.utility_reading.old_electric,1611)
        self.contract.refresh_from_db()
        self.assertEqual(self.contract.initial_electric,Decimal('1611.9'))

    def test_database_rule_blocks_fractional_updates_to_new_readings(self):
        invoice=self.create()
        with self.assertRaises(IntegrityError),transaction.atomic():
            UtilityReading.objects.filter(pk=invoice.utility_reading_id).update(new_electric=Decimal('150.1'))

    def test_initial_reading_changes_and_new_contracts_require_whole_kwh(self):
        self.contract.initial_electric=Decimal('100.1')
        with self.assertRaises(ValidationError):self.contract.save()


class ElectricMeterDraftTests(DraftBase):
    def test_draft_rejects_hundredths_and_keeps_revision_on_failure(self):
        draft = self.generate()
        with self.assertRaises(ValidationError):
            self.save(self.row(draft, old_electric=0, new_electric=Decimal('0.01')))
        draft.refresh_from_db()
        self.assertEqual(draft.revision, 0)
        self.assertIsNone(draft.new_electric)
        draft.old_electric, draft.new_electric = Decimal(0), Decimal('0.01')
        self.assertFalse(draft.is_ready)


class ElectricMeterMigrationTests(TransactionTestCase):
    def test_precision_migration_archives_originals_and_preserves_issued_money_and_can_reverse(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        before = [node for node in latest if node[0] not in ('billing', 'rooms')]
        before += [('billing', '0015_water_per_person'), ('rooms', '0018_contract_checkout_terms_contract_payment_terms_and_more')]
        try:
            executor.migrate(before)
            apps = executor.loader.project_state(before).apps
            Room = apps.get_model('rooms', 'Room')
            Contract = apps.get_model('rooms', 'Contract')
            Reading = apps.get_model('billing', 'UtilityReading')
            Invoice = apps.get_model('billing', 'Invoice')
            Payment = apps.get_model('billing', 'Payment')
            Draft = apps.get_model('billing', 'InvoiceDraft')
            today = timezone.localdate()
            room = Room.objects.create(room_number='PRECISION', price=2500000)
            contract = Contract.objects.create(room=room, start_date=today, end_date=today + timedelta(days=365),
                initial_electric=Decimal('1000.12'))
            reading = Reading.objects.create(room=room, contract=contract, year=today.year, month=1,
                old_electric=Decimal('1000.12'), new_electric=Decimal('1611.16'), old_water=Decimal('10.23'), new_water=Decimal('12.45'))
            invoice = Invoice.objects.create(contract=contract, utility_reading=reading, year=today.year, month=1,
                room_fee=2500000, electric_fee=1000000, total_amount=3500000, due_date=today)
            payment = Payment.objects.create(invoice=invoice, amount=500000, paid_date=today)
            draft = Draft.objects.create(contract=contract, year=today.year, month=2, room_fee=2500000,
                old_electric=Decimal('1611.16'), new_electric=Decimal('1711.26'), revision=10)
            after=[node for node in latest if node[0] not in ('billing','rooms')]
            after += [('billing','0016_electric_meter_tenths'),('rooms','0019_electric_meter_tenths')]
            MigrationExecutor(connection).migrate(after)
            apps = MigrationExecutor(connection).loader.project_state(after).apps
            current = apps.get_model('billing', 'UtilityReading').objects.get(pk=reading.pk)
            self.assertEqual(current.old_electric, Decimal('1000.1'))
            self.assertEqual(current.new_electric, Decimal('1611.1'))
            self.assertEqual(current.old_water, Decimal('10.23'))
            self.assertEqual(apps.get_model('billing', 'InvoiceDraft').objects.get(pk=draft.pk).revision, 11)
            audit = apps.get_model('billing', 'ElectricMeterPrecisionAudit').objects.get(source_model='billing.utilityreading', source_pk=reading.pk)
            self.assertEqual(audit.original_values['new_electric'], '1611.16')
            issued = apps.get_model('billing', 'Invoice').objects.get(pk=invoice.pk)
            self.assertEqual(issued.electric_fee, 1000000)
            self.assertEqual(issued.total_amount, 3500000)
            self.assertEqual(apps.get_model('billing', 'Payment').objects.get(pk=payment.pk).amount, 500000)
            MigrationExecutor(connection).migrate(before)
            apps = MigrationExecutor(connection).loader.project_state(before).apps
            restored = apps.get_model('billing', 'UtilityReading').objects.get(pk=reading.pk)
            self.assertEqual(restored.new_electric, Decimal('1611.16'))
            self.assertEqual(apps.get_model('rooms', 'Contract').objects.get(pk=contract.pk).initial_electric, Decimal('1000.12'))
            self.assertEqual(apps.get_model('billing', 'InvoiceDraft').objects.get(pk=draft.pk).revision, 10)
        finally:
            MigrationExecutor(connection).migrate(latest)


class WholeKwhMigrationTests(TransactionTestCase):
    def test_upgrade_preserves_issued_records_and_archives_only_unissued_drafts(self):
        executor=MigrationExecutor(connection)
        latest=executor.loader.graph.leaf_nodes()
        before=[node for node in latest if node[0] not in ('billing','rooms')]
        before += [('billing','0020_sepaytransaction_reservation'),('rooms','0029_property_contact_links')]
        try:
            executor.migrate(before)
            apps=executor.loader.project_state(before).apps
            Room=apps.get_model('rooms','Room');Contract=apps.get_model('rooms','Contract')
            Reading=apps.get_model('billing','UtilityReading');Draft=apps.get_model('billing','InvoiceDraft')
            Issued=apps.get_model('billing','Invoice');Receipt=apps.get_model('billing','Payment')
            today=timezone.localdate()
            room=Room.objects.create(room_number='WHOLE',price=2500000)
            contract=Contract.objects.create(room=room,start_date=today,end_date=today+timedelta(days=365),initial_electric='1500.9')
            reading=Reading.objects.create(room=room,contract=contract,month=1,year=today.year,
                old_electric='1500.9',new_electric='1611.9')
            invoice=Issued.objects.create(contract=contract,utility_reading=reading,month=1,year=today.year,
                room_fee=2500000,electric_fee=388500,total_amount=2888500,due_date=today)
            receipt=Receipt.objects.create(invoice=invoice,amount=1000000,paid_date=today)
            published=Draft.objects.create(contract=contract,month=1,year=today.year,invoice=invoice,
                room_fee=2500000,old_electric='1500.9',new_electric='1611.9',revision=8)
            draft=Draft.objects.create(contract=contract,month=2,year=today.year,room_fee=2500000,
                old_electric='1611.9',new_electric='1711.1',revision=4)
            MigrationExecutor(connection).migrate(latest)
            apps=MigrationExecutor(connection).loader.project_state(latest).apps
            migrated=apps.get_model('billing','UtilityReading').objects.get(pk=reading.pk)
            self.assertFalse(migrated.whole_kwh)
            self.assertEqual(migrated.new_electric,Decimal('1611.9'))
            self.assertEqual(apps.get_model('rooms','Contract').objects.get(pk=contract.pk).initial_electric,Decimal('1500.9'))
            self.assertEqual(apps.get_model('billing','Invoice').objects.get(pk=invoice.pk).total_amount,2888500)
            self.assertEqual(apps.get_model('billing','Payment').objects.get(pk=receipt.pk).amount,1000000)
            p=apps.get_model('billing','InvoiceDraft').objects.get(pk=published.pk)
            self.assertEqual((p.old_electric,p.new_electric,p.revision),(Decimal('1500.9'),Decimal('1611.9'),8))
            d=apps.get_model('billing','InvoiceDraft').objects.get(pk=draft.pk)
            self.assertEqual((d.old_electric,d.new_electric,d.revision),(1611,1711,5))
            audit=apps.get_model('billing','ElectricMeterPrecisionAudit').objects.get(
                source_model='billing.invoicedraft.whole_kwh',source_pk=draft.pk)
            self.assertEqual(audit.original_values['old_electric'],'1611.9')
            # An older deployment omits the new column; the database default keeps it compatible.
            with connection.cursor() as cursor:
                cursor.execute('INSERT INTO billing_utilityreading (room_id, contract_id, month, year, old_electric, new_electric) '
                    'VALUES (%s, %s, %s, %s, %s, %s)',[room.pk,contract.pk,3,today.year,'1711.1','1811.1'])
            self.assertFalse(apps.get_model('billing','UtilityReading').objects.get(month=3).whole_kwh)
            MigrationExecutor(connection).migrate(before)
            apps=MigrationExecutor(connection).loader.project_state(before).apps
            restored=apps.get_model('billing','InvoiceDraft').objects.get(pk=draft.pk)
            self.assertEqual((restored.old_electric,restored.new_electric,restored.revision),
                             (Decimal('1611.9'),Decimal('1711.1'),4))
            MigrationExecutor(connection).migrate(latest)
            apps=MigrationExecutor(connection).loader.project_state(latest).apps
            apps.get_model('billing','InvoiceDraft').objects.filter(pk=draft.pk).update(new_electric=2000,revision=7)
            MigrationExecutor(connection).migrate(before)
            apps=MigrationExecutor(connection).loader.project_state(before).apps
            edited=apps.get_model('billing','InvoiceDraft').objects.get(pk=draft.pk)
            self.assertEqual((edited.new_electric,edited.revision),(2000,7))
        finally:
            MigrationExecutor(connection).migrate(latest)
