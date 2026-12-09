"""Server-side guards of the confirm order button: the UI disables the
button outside the open orders and without a basket / chosen delivery,
the server must apply exactly the same rule.
"""
import datetime
from decimal import Decimal as D

from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.const import SaleStatus, Vat
from repanier.models.configuration import Configuration
from repanier.models.invoice import CustomerInvoice
from repanier.models.purchase import Purchase
from repanier.tools import create_or_update_one_cart_item
from repanier.tests.test_ajax_views import AjaxFixtureMixin


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class BtnConfirmOrderGuardTest(AjaxFixtureMixin, TestCase):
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

    def _get(self):
        return self.client.get(
            reverse("repanier:btn_confirm_order_ajax"),
            {"permanence": self.permanence.id},
        )

    def _login(self):
        # RepanierAuthBackend authenticates by email
        self.client.login(username="client@example.com", password="x")

    def test_confirmation_succeeds_on_an_opened_permanence_with_a_basket(self):
        self._login()
        response = self._get()
        self.assertEqual(response.status_code, 200)
        customer_invoice = CustomerInvoice.objects.get(id=self.customer_invoice.id)
        self.assertTrue(customer_invoice.is_order_confirm_send)

    def test_confirmation_is_refused_once_the_permanence_is_no_longer_opened(self):
        self._login()
        self.permanence.status = SaleStatus.CLOSED
        self.permanence.save()
        response = self._get()
        self.assertEqual(response.status_code, 404)
        customer_invoice = CustomerInvoice.objects.get(id=self.customer_invoice.id)
        self.assertFalse(customer_invoice.is_order_confirm_send)

    def test_confirmation_is_refused_without_any_purchase(self):
        self._login()
        Purchase.objects.filter(customer_invoice_id=self.customer_invoice.id).delete()
        response = self._get()
        self.assertEqual(response.status_code, 404)

    def test_confirmation_is_refused_without_a_chosen_delivery(self):
        self._login()
        self.permanence.with_delivery_point = True
        self.permanence.save()
        response = self._get()
        self.assertEqual(response.status_code, 404)
        customer_invoice = CustomerInvoice.objects.get(id=self.customer_invoice.id)
        self.assertFalse(customer_invoice.is_order_confirm_send)

    def test_confirmation_is_refused_for_a_user_without_a_customer(self):
        from django.contrib.auth.models import User

        User.objects.create_superuser(
            username="staff@example.com", email="staff@example.com", password="x"
        )
        self.client.login(username="staff@example.com", password="x")
        response = self._get()
        self.assertEqual(response.status_code, 404)
