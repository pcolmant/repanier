"""The confirmation seal: timestamp, author and snapshot hash laid by
confirm_order, cleared by cancel_confirm_order and by the reopen flows,
and enforced by the member download view.
"""
import datetime
from decimal import Decimal as D

from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.const import OrderConfirmedBy, SaleStatus, Vat
from repanier.models.configuration import Configuration
from repanier.models.invoice import CustomerInvoice
from repanier.tools import create_or_update_one_cart_item
from repanier.tests.test_ajax_views import AjaxFixtureMixin


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class OrderSealTest(AjaxFixtureMixin, TestCase):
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

    def test_confirm_order_lays_the_seal(self):
        invoice = self._order()
        self._confirm(invoice)
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertIsNotNone(invoice.order_confirmed_at)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.MEMBER)
        self.assertEqual(len(invoice.order_seal), 64)

    def test_the_seal_is_stable_and_tracks_the_basket(self):
        invoice = self._order(D("2"))
        self._confirm(invoice)
        first_seal = invoice.order_seal
        # Re-signing the same basket yields the same content hash (the
        # timestamp changes, the seal does not).
        self._confirm(invoice)
        self.assertEqual(invoice.order_seal, first_seal)
        # A bigger basket yields a different seal.
        self._order(D("3"))
        self._confirm(invoice)
        self.assertNotEqual(invoice.order_seal, first_seal)

    def test_admin_confirmation_is_signed_as_admin(self):
        invoice = self._order()
        self._confirm(invoice)
        self._confirm(invoice, actor=OrderConfirmedBy.ADMIN)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.ADMIN)

    def test_cancel_confirm_order_clears_the_whole_seal(self):
        invoice = self._order()
        self._confirm(invoice)
        self.assertTrue(invoice.cancel_confirm_order())
        invoice.save()
        invoice.refresh_from_db()
        self.assertFalse(invoice.is_order_confirm_send)
        self.assertIsNone(invoice.order_confirmed_at)
        self.assertEqual(invoice.order_confirmed_by, "")
        self.assertEqual(invoice.order_seal, "")

    def test_cancel_all_confirmations_clears_the_seal_too(self):
        invoice = self._order()
        self._confirm(invoice)
        CustomerInvoice.cancel_all_confirmations(self.permanence.id)
        invoice.refresh_from_db()
        self.assertFalse(invoice.is_order_confirm_send)
        self.assertIsNone(invoice.order_confirmed_at)
        self.assertEqual(invoice.order_seal, "")


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class DownloadOrderConfirmationTest(AjaxFixtureMixin, TestCase):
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

    def _url(self):
        return reverse(
            "repanier:download_order_confirmation", args=(self.customer_invoice.id,)
        )

    def _login(self, username="client@example.com"):
        self.client.login(username=username, password="x")

    def test_the_owner_downloads_the_confirmed_order(self):
        self.customer_invoice.confirm_order()
        self.customer_invoice.save()
        self._login()
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def test_another_customer_gets_a_404(self):
        from django.contrib.auth.models import User
        from repanier.models.customer import Customer

        other_user = User.objects.create_user(
            username="other@example.com", email="other@example.com", password="x"
        )
        Customer.objects.create(
            user=other_user, short_basket_name="Other", may_order=True
        )
        self.customer_invoice.confirm_order()
        self.customer_invoice.save()
        self._login("other@example.com")
        self.assertEqual(self.client.get(self._url()).status_code, 404)

    def test_anonymous_gets_a_404(self):
        self.assertEqual(self.client.get(self._url()).status_code, 404)

    def test_unconfirmed_order_gets_a_404(self):
        self._login()
        self.assertEqual(self.client.get(self._url()).status_code, 404)

    def test_booked_invoice_gets_a_404(self):
        self.customer_invoice.confirm_order()
        self.customer_invoice.save()
        self.customer_invoice.status = SaleStatus.INVOICED
        self.customer_invoice.save()
        self._login()
        self.assertEqual(self.client.get(self._url()).status_code, 404)

    def test_staff_downloads_of_his_own_account_and_of_members(self):
        from repanier.models.customer import Customer
        from repanier.tests.test_exports_access import create_staff_member

        create_staff_member("coordi@example.com", "coordi@example.com")
        self.customer_invoice.confirm_order()
        self.customer_invoice.save()
        self._login("coordi@example.com")
        # The staff reads the member confirmation...
        self.assertEqual(self.client.get(self._url()).status_code, 200)
        # ... and downloads his own confirmed order.
        staff_customer = Customer.objects.get(user__email="coordi@example.com")
        CustomerInvoice.get_or_create_invoice(
            permanence_id=self.permanence.id,
            customer_id=staff_customer.id,
            status=SaleStatus.OPENED,
        )
        create_or_update_one_cart_item(
            customer=staff_customer,
            offer_item_id=self.offer_item.id,
            q_order=D("1"),
            comment="",
        )
        staff_invoice = CustomerInvoice.objects.get(
            permanence_id=self.permanence.id, customer_id=staff_customer.id
        )
        staff_invoice.confirm_order()
        staff_invoice.save()
        response = self.client.get(
            reverse(
                "repanier:download_order_confirmation", args=(staff_invoice.id,)
            )
        )
        self.assertEqual(response.status_code, 200)
