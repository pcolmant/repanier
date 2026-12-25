"""The confirmation seal: timestamp, author and snapshot hash laid by
confirm_order, kept as the floor reference by cancel_confirm_order,
re-signed by the reopen flows and the admin paths, and enforced by the
member download view.
"""
import datetime
from decimal import Decimal as D

from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.const import OrderConfirmedBy, SaleStatus, Vat
from repanier.models.configuration import Configuration
from repanier.models.invoice import CustomerInvoice
from repanier.models.purchase import PurchaseWoReceiver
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
        first_confirmed_at = invoice.order_confirmed_at
        # Re-signing the same basket yields the same content hash and
        # keeps the original timestamp: the equality of the seal proves
        # the content is unchanged since that confirmation.
        self._confirm(invoice)
        self.assertEqual(invoice.order_seal, first_seal)
        self.assertEqual(invoice.order_confirmed_at, first_confirmed_at)
        # A bigger basket yields a different seal and a fresh timestamp.
        self._order(D("3"))
        self._confirm(invoice)
        self.assertNotEqual(invoice.order_seal, first_seal)
        self.assertGreater(invoice.order_confirmed_at, first_confirmed_at)

    def test_admin_confirmation_is_signed_as_admin(self):
        invoice = self._order()
        self._confirm(invoice)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.MEMBER)
        # The staff changes the quantities: his save re-signs the order.
        self._order(D("5"))
        self._confirm(invoice, actor=OrderConfirmedBy.ADMIN)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.ADMIN)

    def test_cancel_confirm_order_keeps_the_seal_as_the_floor_reference(self):
        invoice = self._order()
        self._confirm(invoice)
        confirmed_at = invoice.order_confirmed_at
        seal = invoice.order_seal
        self.assertTrue(invoice.cancel_confirm_order())
        invoice.save()
        invoice.refresh_from_db()
        self.assertFalse(invoice.is_order_confirm_send)
        # The seal and its timestamp survive: they remain the reference
        # of the confirmed floor. The countdown is armed.
        self.assertEqual(invoice.order_seal, seal)
        self.assertEqual(invoice.order_confirmed_at, confirmed_at)
        self.assertIsNotNone(invoice.reservation_expires_at)

    def test_re_sign_all_confirmations_keeps_the_confirmation(self):
        invoice = self._order()
        self._confirm(invoice)
        seal = invoice.order_seal
        confirmed_at = invoice.order_confirmed_at
        CustomerInvoice.re_sign_all_confirmations(self.permanence.id)
        invoice.refresh_from_db()
        # Unchanged content: the confirmation is kept as is, with its
        # original timestamp and author.
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertEqual(invoice.order_seal, seal)
        self.assertEqual(invoice.order_confirmed_at, confirmed_at)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.MEMBER)

    def test_re_sign_all_confirmations_re_signs_modified_quantities(self):
        invoice = self._order()
        self._confirm(invoice)
        member_seal = invoice.order_seal
        confirmed_at = invoice.order_confirmed_at
        # The admin modified the quantities at the closing (admin path,
        # the confirmation is not cancelled), then the permanence is
        # reopened: the confirmation is kept but re-signed by the
        # admin with the new quantities.
        PurchaseWoReceiver.objects.filter(customer_invoice_id=invoice.id).update(
            quantity_ordered=D("5")
        )
        CustomerInvoice.re_sign_all_confirmations(self.permanence.id)
        invoice.refresh_from_db()
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertNotEqual(invoice.order_seal, member_seal)
        self.assertGreater(invoice.order_confirmed_at, confirmed_at)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.ADMIN)


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
    REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER=True,
)
class DownloadOrderConfirmationTest(AjaxFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
            customer_must_confirm_order=True,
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

    def test_without_forced_confirmation_the_basket_is_downloadable(self):
        # No seal exists on a site which does not force the
        # confirmation: the document is the live basket summary, not a
        # confirmation — downloadable while the invoice is not booked.
        with override_settings(REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER=False):
            self._login()
            self.assertEqual(self.client.get(self._url()).status_code, 200)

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
