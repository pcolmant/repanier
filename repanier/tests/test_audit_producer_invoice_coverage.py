"""Tests for the audit_producer_invoice_coverage management command (read-only)."""
import datetime
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from repanier.const import SaleStatus
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerProducerInvoice, ProducerInvoice
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer

D = Decimal


class AuditProducerInvoiceCoverageTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.producer = Producer.objects.create(short_profile_name="F. Fourmanoy")
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 5), status=SaleStatus.INVOICED
        )
        user_a = User.objects.create_user(
            username="a@example.com", email="a@example.com", password="x"
        )
        user_b = User.objects.create_user(
            username="b@example.com", email="b@example.com", password="x"
        )
        cls.alice = Customer.objects.create(
            user=user_a, short_basket_name="Alice", may_order=True
        )
        cls.bob = Customer.objects.create(
            user=user_b, short_basket_name="Bob", may_order=True
        )

    def _producer_invoice(self, calculated, claimed):
        return ProducerInvoice.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            status=SaleStatus.INVOICED,
            calculated_invoiced_balance=calculated,
            to_be_invoiced_balance=claimed,
            total_price_with_tax=claimed,
        )

    def _booking(self, customer, purchase_amount):
        return CustomerProducerInvoice.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            customer=customer,
            total_purchase_with_tax=purchase_amount,
            total_selling_with_tax=purchase_amount,
        )

    def _run(self, *args):
        out = StringIO()
        call_command("audit_producer_invoice_coverage", *args, stdout=out)
        return out.getvalue()

    def test_fully_covered_invoice_reports_no_gap(self):
        self._producer_invoice(calculated=D("100"), claimed=D("100"))
        self._booking(self.alice, D("60"))
        self._booking(self.bob, D("40"))
        output = self._run("--producer", "Fourmanoy")
        self.assertIn("ecart=0", output)
        self.assertIn("Toutes les factures sont couvertes", output)
        self.assertIn("Alice", output)
        self.assertIn("Bob", output)

    def test_uncovered_invoice_is_flagged_with_members_detail(self):
        self._producer_invoice(calculated=D("100"), claimed=D("100"))
        self._booking(self.alice, D("60"))
        output = self._run("--producer", "Fourmanoy")
        self.assertIn("ecart=40", output)
        self.assertIn("ALERTE", output)
        self.assertIn("1 facture(s) non couverte(s)", output)
        self.assertIn("Alice", output)
        self.assertNotIn("Bob", output)

    def test_producer_filter_excludes_other_producers(self):
        other = Producer.objects.create(short_profile_name="Autre")
        ProducerInvoice.objects.create(
            permanence=self.permanence,
            producer=other,
            status=SaleStatus.INVOICED,
            calculated_invoiced_balance=D("50"),
            to_be_invoiced_balance=D("50"),
            total_price_with_tax=D("50"),
        )
        self._producer_invoice(calculated=D("100"), claimed=D("100"))
        self._booking(self.alice, D("100"))
        output = self._run("--producer", "Fourmanoy")
        self.assertIn("Factures producteur analysées: 1", output)
        self.assertNotIn("Autre", output)
