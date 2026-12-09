"""The order confirmation journal: append-only OrderConfirmation
entries recorded by confirm_order, superseded confirmations reported
to the staff, and the download of the last sealed snapshot.
"""
from decimal import Decimal as D
from io import BytesIO

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from openpyxl import load_workbook

from repanier.const import OrderConfirmedBy, SaleStatus
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.order_confirmation import OrderConfirmation
from repanier.models.permanence import Permanence
from repanier.models.purchase import PurchaseWoReceiver
from repanier.tools import create_or_update_one_cart_item
from repanier.tests.test_ajax_views import AjaxFixtureMixin


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class OrderConfirmationJournalTest(AjaxFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.build_fixture()

    def _order(self, qty=D("2")):
        create_or_update_one_cart_item(
            customer=self.customer,
            offer_item_id=self.offer_item.id,
            q_order=qty,
            comment="",
        )
        return CustomerInvoice.objects.get(id=self.customer_invoice.id)

    def _confirm(self, invoice, actor=OrderConfirmedBy.MEMBER):
        invoice.confirm_order(actor=actor)
        invoice.save()
        invoice.refresh_from_db()
        return invoice

    def _entries(self, invoice):
        return list(OrderConfirmation.objects.filter(customer_invoice_id=invoice.id))

    def test_confirm_order_appends_a_journal_entry(self):
        invoice = self._order()
        self._confirm(invoice)
        entries = self._entries(invoice)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry.confirmed_by, OrderConfirmedBy.MEMBER)
        self.assertEqual(entry.seal, invoice.order_seal)
        self.assertEqual(entry.confirmed_at, invoice.order_confirmed_at)
        self.assertEqual(entry.permanence_id, invoice.permanence_id)
        # The display snapshot carries the labels needed to rebuild the
        # document later.
        self.assertEqual(entry.snapshot["customer"], str(self.customer))
        lines = entry.snapshot["lines"]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["long_name"], "Poires")
        self.assertEqual(D(lines[0]["quantity"]), D("2"))

    def test_re_signing_the_same_content_adds_no_entry(self):
        invoice = self._order()
        self._confirm(invoice)
        confirmed_at = invoice.order_confirmed_at
        # Same content: same seal, original timestamp, no new entry.
        self._confirm(invoice)
        entries = self._entries(invoice)
        self.assertEqual(len(entries), 1)
        self.assertEqual(invoice.order_confirmed_at, confirmed_at)

    def test_modified_then_admin_confirmed_leaves_two_entries(self):
        invoice = self._order(D("2"))
        self._confirm(invoice)
        # The member increases the basket (the view cancels the
        # confirmation on any modification): the flag is off, the seal
        # stays as the floor reference.
        self._order(D("4"))
        invoice.cancel_confirm_order()
        invoice.save()
        invoice.refresh_from_db()
        self.assertFalse(invoice.is_order_confirm_send)
        member_entry = self._entries(invoice)[0]
        # The staff re-confirms: a second entry records the new seal.
        self._confirm(invoice, actor=OrderConfirmedBy.ADMIN)
        entries = self._entries(invoice)
        self.assertEqual(len(entries), 2)
        # Ordering: last confirmation first.
        self.assertEqual(entries[0].confirmed_by, OrderConfirmedBy.ADMIN)
        self.assertEqual(entries[0].seal, invoice.order_seal)
        self.assertEqual(entries[1].id, member_entry.id)
        # A member confirmation superseded by another seal: the badge.
        self.assertTrue(invoice.has_superseded_member_confirmation())

    def test_no_superseded_confirmation_when_the_member_is_the_latest(self):
        invoice = self._order()
        self._confirm(invoice)
        self.assertFalse(invoice.has_superseded_member_confirmation())

    def test_reopen_re_signs_modified_quantities_with_an_admin_entry(self):
        invoice = self._order()
        self._confirm(invoice)
        member_seal = invoice.order_seal
        PurchaseWoReceiver.objects.filter(customer_invoice_id=invoice.id).update(
            quantity_ordered=D("7")
        )
        re_signed = CustomerInvoice.re_sign_all_confirmations(self.permanence.id)
        self.assertEqual(re_signed, 1)
        invoice.refresh_from_db()
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertNotEqual(invoice.order_seal, member_seal)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.ADMIN)
        entries = self._entries(invoice)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].confirmed_by, OrderConfirmedBy.ADMIN)

    def test_reopen_without_content_change_adds_no_entry(self):
        invoice = self._order()
        self._confirm(invoice)
        confirmed_at = invoice.order_confirmed_at
        re_signed = CustomerInvoice.re_sign_all_confirmations(self.permanence.id)
        self.assertEqual(re_signed, 0)
        invoice.refresh_from_db()
        self.assertEqual(invoice.order_confirmed_at, confirmed_at)
        self.assertEqual(len(self._entries(invoice)), 1)

    def test_group_invoices_are_never_re_signed(self):
        invoice = self._order()
        self._confirm(invoice)
        CustomerInvoice.objects.filter(id=invoice.id).update(is_group=True)
        re_signed = CustomerInvoice.re_sign_all_confirmations(self.permanence.id)
        self.assertEqual(re_signed, 0)


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class DownloadOrderConfirmationEntryTest(AjaxFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.build_fixture()
        create_or_update_one_cart_item(
            customer=cls.customer,
            offer_item_id=cls.offer_item.id,
            q_order=D("2"),
            comment="",
        )
        other_user = User.objects.create_user(
            username="other@example.com", email="other@example.com", password="x"
        )
        cls.other_customer = Customer.objects.create(
            user=other_user, short_basket_name="Other", may_order=True
        )

    def _url(self):
        return reverse(
            "repanier:download_order_confirmation_entry",
            args=(self.customer_invoice.id,),
        )

    def _confirmed_invoice(self):
        customer_invoice = CustomerInvoice.objects.get(id=self.customer_invoice.id)
        customer_invoice.confirm_order()
        customer_invoice.save()
        customer_invoice.refresh_from_db()
        return customer_invoice

    def test_the_owner_downloads_the_last_confirmation(self):
        self._confirmed_invoice()
        self.client.login(username="client@example.com", password="x")
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        # The workbook is rebuilt from the sealed snapshot.
        wb = load_workbook(BytesIO(response.content))
        ws = wb.active
        texts = [str(cell.value) for row in ws.iter_rows() for cell in row]
        self.assertTrue(any("ClientTest" in text for text in texts))

    def test_another_customer_gets_a_404(self):
        self._confirmed_invoice()
        self.client.login(username="other@example.com", password="x")
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    def test_anonymous_gets_a_404(self):
        self._confirmed_invoice()
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    def test_no_journal_entry_gets_a_404(self):
        # A never-confirmed invoice has no journal entry.
        self.client.login(username="client@example.com", password="x")
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    def test_download_works_even_when_the_order_was_modified_afterwards(self):
        customer_invoice = self._confirmed_invoice()
        # The member modifies then loses the confirmation (the view
        # cancels it on any modification): the last sealed document
        # stays available from the journal.
        create_or_update_one_cart_item(
            customer=self.customer,
            offer_item_id=self.offer_item.id,
            q_order=D("5"),
            comment="",
        )
        customer_invoice.cancel_confirm_order()
        customer_invoice.save()
        customer_invoice.refresh_from_db()
        self.assertFalse(customer_invoice.is_order_confirm_send)
        self.client.login(username="client@example.com", password="x")
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)
        wb = load_workbook(BytesIO(response.content))
        ws = wb.active
        texts = [str(cell.value) for row in ws.iter_rows() for cell in row]
        # The snapshot: the confirmed quantity, not the new one.
        self.assertTrue(any(text == "2.0000" for text in texts))
