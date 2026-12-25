import datetime
from io import BytesIO

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.translation import gettext as _
from django.conf import settings
from openpyxl import load_workbook

from repanier.const import AccountingMode, OrderUnit, SaleStatus, Vat
from repanier.models.customer import Customer
from repanier.models.invoice import ProducerInvoice
from repanier.models.permanence import Permanence
from repanier.models.offeritem import OfferItem
from repanier.models.product import Product
from repanier.models.producer import Producer
from repanier.tests.test_exports_access import create_staff_member
from repanier.views.accounting_exports_view import AccountingExportFilterForm
from repanier.xlsx.xlsx_accounting_exports import (
    AccountingExportFilters,
    export_member_accounts,
    export_member_accounts_response,
    export_producer_closures,
    export_closing_producer_response,
    export_purchase_lines,
)


class AccountingExportsTest(TestCase):
    def setUp(self):
        self.previous_mode = settings.REPANIER_SETTINGS_ACCOUNTING_MODE
        self.previous_groups = settings.REPANIER_SETTINGS_USE_GROUPS
        self.previous_deposits = settings.REPANIER_SETTINGS_USE_DEPOSITS
        self.previous_cache_mode = cache.get("repanier_accounting_mode")
        self.previous_cache_groups = cache.get("repanier_use_groups")
        self.previous_cache_deposits = cache.get("repanier_use_deposits")
        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = AccountingMode.INTERNAL_BANK
        settings.REPANIER_SETTINGS_USE_GROUPS = True
        settings.REPANIER_SETTINGS_USE_DEPOSITS = True
        cache.set("repanier_accounting_mode", AccountingMode.INTERNAL_BANK, None)
        cache.set("repanier_use_groups", True, None)
        cache.set("repanier_use_deposits", True, None)

        producer_user = User.objects.create_user(
            username="export-producer",
            email="export-producer@example.com",
            password="password",
        )
        member_user = User.objects.create_user(
            username="export-member",
            email="export-member@example.com",
            password="password",
        )
        self.member = Customer.objects.create(
            user=member_user,
            short_basket_name="Export member",
            may_order=True,
        )
        self.producer = Producer.objects.create(short_profile_name="Export producer")
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.INVOICED,
        )
        self.permanence.producers.add(self.producer)
        ProducerInvoice.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            status=SaleStatus.INVOICED,
            to_be_paid=True,
            invoice_reference="EXPORT-1",
        )

    def tearDown(self):
        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = self.previous_mode
        settings.REPANIER_SETTINGS_USE_GROUPS = self.previous_groups
        settings.REPANIER_SETTINGS_USE_DEPOSITS = self.previous_deposits
        for key, value in (
            ("repanier_accounting_mode", self.previous_cache_mode),
            ("repanier_use_groups", self.previous_cache_groups),
            ("repanier_use_deposits", self.previous_cache_deposits),
        ):
            if value is None:
                cache.delete(key)
            else:
                cache.set(key, value, None)

    def test_filter_form_accepts_combined_filters(self):
        form = AccountingExportFilterForm(
            {
                "year": "2026",
                "permanence": self.permanence.pk,
                "producer": self.producer.pk,
                "status": SaleStatus.INVOICED,
            }
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_producer_closure_export_is_xlsx(self):
        filters = AccountingExportFilters(
            {
                "permanence": str(self.permanence.pk),
                "producer": str(self.producer.pk),
                "status": SaleStatus.INVOICED,
            }
        )
        wb = export_producer_closures(filters)
        self.assertIsNotNone(wb)
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        workbook = load_workbook(buffer, data_only=True)
        self.assertIn(str(_("Producer closures")), workbook.sheetnames)

    def test_member_account_export_is_xlsx(self):
        filters = AccountingExportFilters({"customer": str(self.member.pk)})
        wb = export_member_accounts(filters)
        self.assertIsNotNone(wb)
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        workbook = load_workbook(buffer, data_only=True)
        self.assertIn(str(_("Account verification")), workbook.sheetnames)
        self.assertIn(str(_("Accounted history")), workbook.sheetnames)
        self.assertIn(str(_("In progress (not accounted)")), workbook.sheetnames)

    def test_producer_closure_http_response(self):
        response = export_closing_producer_response(
            AccountingExportFilters({"permanence": str(self.permanence.pk)})
        )
        self.assertIsNotNone(response)
        self.assertIn(
            "application/vnd.openxmlformats",
            response["Content-Type"],
        )
        workbook = load_workbook(BytesIO(response.content), data_only=True)
        self.assertIn(str(_("Producer closures")), workbook.sheetnames)

    def test_member_account_http_response(self):
        filters = AccountingExportFilters({"customer": str(self.member.pk)})
        response = export_member_accounts_response(filters)
        self.assertIsNotNone(response)
        workbook = load_workbook(BytesIO(response.content), data_only=True)
        self.assertIn(str(_("Account verification")), workbook.sheetnames)
        self.assertIn(str(_("Accounted history")), workbook.sheetnames)
        self.assertIn(str(_("In progress (not accounted)")), workbook.sheetnames)

    def test_simple_orders_disables_exports(self):
        previous = settings.REPANIER_SETTINGS_ACCOUNTING_MODE
        previous_cache = cache.get("repanier_accounting_mode")
        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = AccountingMode.SIMPLE_ORDERS
        cache.set("repanier_accounting_mode", AccountingMode.SIMPLE_ORDERS, None)
        try:
            self.assertIsNone(export_producer_closures())
            self.assertIsNone(export_member_accounts())
        finally:
            settings.REPANIER_SETTINGS_ACCOUNTING_MODE = previous
            if previous_cache is None:
                cache.delete("repanier_accounting_mode")
            else:
                cache.set("repanier_accounting_mode", previous_cache, None)

    def test_producer_seller_disables_member_bank_sheet(self):
        previous = settings.REPANIER_SETTINGS_ACCOUNTING_MODE
        previous_cache = cache.get("repanier_accounting_mode")
        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = AccountingMode.PRODUCER_SELLER
        cache.set("repanier_accounting_mode", AccountingMode.PRODUCER_SELLER, None)
        try:
            filters = AccountingExportFilters({"customer": str(self.member.pk)})
            wb = export_member_accounts(filters)
            if wb is not None:
                self.assertNotIn("Member movements", wb.sheetnames)
        finally:
            settings.REPANIER_SETTINGS_ACCOUNTING_MODE = previous
            if previous_cache is None:
                cache.delete("repanier_accounting_mode")
            else:
                cache.set("repanier_accounting_mode", previous_cache, None)

    def test_groups_disabled_filters_out_group_memberships(self):
        settings.REPANIER_SETTINGS_USE_GROUPS = False
        cache.set("repanier_use_groups", False, None)
        filters = AccountingExportFilters({"group": "1"})
        customers = filters.member_accounts()
        self.assertEqual(customers.count(), 1)
        self.assertIsNone(customers.first().group)

    def test_offer_filter_is_accepted(self):
        product = Product.objects.create(
            producer=self.producer,
            long_name_v2="Export offer",
            order_unit=OrderUnit.PC,
            producer_unit_price="2.00",
            customer_unit_price="2.50",
            vat_level=Vat.VAT_100,
            stock="99",
        )
        offer = OfferItem.objects.create(
            permanence=self.permanence,
            product=product,
            producer=self.producer,
            long_name_v2="Export offer",
            order_unit=OrderUnit.PC,
            producer_unit_price="2.00",
            customer_unit_price="2.50",
        )
        form = AccountingExportFilterForm(
            {
                "offer": str(offer.pk),
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        filters = AccountingExportFilters(
            {
                "offer": str(offer.pk),
            }
        )
        closures = filters.producer_closures()
        no_offer_closures = AccountingExportFilters().producer_closures()
        self.assertEqual(closures.count(), no_offer_closures.count())
        self.assertEqual(
            filters.purchase_lines().count(),
            0,
        )
        wb = export_purchase_lines(filters)
        self.assertIsNotNone(wb)
        self.assertIn(str(_("Purchase lines")), wb.sheetnames)

    def test_status_filter(self):
        filters = AccountingExportFilters({"status": SaleStatus.INVOICED})
        invoices = filters.producer_closures()
        self.assertEqual(invoices.count(), 1)

    def test_operation_status_filter(self):
        filters = AccountingExportFilters({"operation_status": "450"})
        movements = filters.bank_movements()
        self.assertEqual(movements.count(), 0)



@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class ExportsRoleAccessTest(TestCase):
    """The "Report / lists" screen and its autocompletes are open to the
    order responsible as well as to the invoice responsible, and both may
    read the EmailLog (producer mails manual resend)."""

    @classmethod
    def setUpTestData(cls):
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
        )
        cls.order_manager = create_staff_member(
            "order-manager@example.com",
            "order-manager@example.com",
            is_repanier_admin=False,
            is_order_manager=True,
        )
        cls.invoice_manager = create_staff_member(
            "invoice-manager@example.com",
            "invoice-manager@example.com",
            is_repanier_admin=False,
            is_invoice_manager=True,
        )

    def setUp(self):
        from django.contrib.auth.models import Permission

        for user in (self.order_manager, self.invoice_manager):
            user.user_permissions.add(
                Permission.objects.get(
                    content_type__app_label="repanier",
                    codename="view_emaillog",
                )
            )

    def test_order_manager_opens_the_reports_screen(self):
        self.client.force_login(self.order_manager)
        response = self.client.get(reverse("repanier:accounting_exports"))
        self.assertEqual(response.status_code, 200)

    def test_order_manager_permanence_autocomplete_lists_permanences(self):
        self.client.force_login(self.order_manager)
        response = self.client.get(
            reverse("repanier:accounting_export_autocomplete_permanence"),
            {"q": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(str(self.permanence.id), response.content.decode())

    def test_invoice_manager_opens_the_reports_screen(self):
        self.client.force_login(self.invoice_manager)
        response = self.client.get(reverse("repanier:accounting_exports"))
        self.assertEqual(response.status_code, 200)

    def test_both_roles_read_the_email_log(self):
        for user in (self.order_manager, self.invoice_manager):
            self.client.force_login(user)
            response = self.client.get(
                reverse("admin:repanier_emaillog_changelist")
            )
            self.assertEqual(response.status_code, 200)
