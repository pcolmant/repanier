import datetime

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from unittest.mock import patch

from repanier.const import SaleStatus
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanence import Permanence


class CustomerInvoiceStatusTest(TestCase):
    def test_is_cancelled(self):
        invoice = CustomerInvoice(status=SaleStatus.CANCELLED)
        self.assertTrue(invoice.is_cancelled())
        self.assertFalse(invoice.is_pending())
        self.assertFalse(invoice.is_invoiced())
        self.assertFalse(invoice.is_archived())

        invoice.status = SaleStatus.INVOICED
        self.assertFalse(invoice.is_cancelled())


class CustomerInvoiceViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=cls.user,
            short_basket_name="Client",
            long_basket_name="Client Test",
            is_active=True,
            may_order=True,
        )
        today = timezone.localdate()
        cls.permanence = Permanence.objects.create(
            permanence_date=today,
            status=SaleStatus.CLOSED,
        )

    def _login(self):
        self.client.force_login(self.user)

    @patch("repanier.views.customer_invoice_class.AccountingPolicy.manage_member_balances", return_value=True)
    def test_cancelled_invoice_renders(self, _mock):
        invoice = CustomerInvoice.objects.create(
            customer=self.customer,
            permanence=self.permanence,
            status=SaleStatus.CANCELLED,
            date_previous_balance=self.permanence.permanence_date,
            date_balance=self.permanence.permanence_date,
            customer_charged_id=self.customer.id,
        )
        self._login()
        url = reverse("repanier:customer_invoice_view", args=[invoice.id, self.customer.id])
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, _("Cancelled delivery"))

    @patch("repanier.views.customer_invoice_class.AccountingPolicy.manage_member_balances", return_value=True)
    def test_pending_invoice_renders(self, _mock):
        invoice = CustomerInvoice.objects.create(
            customer=self.customer,
            permanence=self.permanence,
            status=SaleStatus.OPENED,
            date_previous_balance=self.permanence.permanence_date,
            date_balance=self.permanence.permanence_date,
            customer_charged_id=self.customer.id,
        )
        self._login()
        url = reverse("repanier:customer_invoice_view", args=[invoice.id, self.customer.id])
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, _("Estimated balance after this purchase"))

    @patch("repanier.views.customer_invoice_class.AccountingPolicy.manage_member_balances", return_value=True)
    def test_invoiced_invoice_with_null_sort_order_does_not_crash(self, _mock):
        invoice = CustomerInvoice.objects.create(
            customer=self.customer,
            permanence=self.permanence,
            status=SaleStatus.INVOICED,
            invoice_sort_order=None,
            date_previous_balance=self.permanence.permanence_date,
            date_balance=self.permanence.permanence_date,
            customer_charged_id=self.customer.id,
        )
        self._login()
        url = reverse("repanier:customer_invoice_view", args=[invoice.id, self.customer.id])
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)
