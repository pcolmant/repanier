"""Tests for the classify_bank_movements management command.

Movements saved without business_reason stay out of the classified net used
by the dashboard group balance. The command classifies them:
- producer side: CALCULATED_INVOICE with a producer -> PRODUCER_PAYMENT
- customer side: regular customer movements -> CUSTOMER_PAYMENT (cash-in)
  or CUSTOMER_REFUND (cash-out); the group account and internal
  PROFIT/TAX/COMPENSATION/MEMBERSHIP_FEE entries are excluded.
"""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from repanier.const import BankAccountBusinessReason, BankMovement
from repanier.models.bankaccount import BankAccount
from repanier.models.customer import Customer
from repanier.models.producer import Producer

D = Decimal


class ClassifyBankMovementsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.fourmanoy = Producer.objects.create(short_profile_name="F. Fourmanoy")
        cls.other_producer = Producer.objects.create(short_profile_name="Autre")
        cls.group = Customer.get_or_create_group()
        cls.carol = Customer.objects.create(
            user=User.objects.create_user(
                username="carol@example.com", email="carol@example.com", password="x"
            ),
            short_basket_name="Carol",
            may_order=True,
        )

    def _movement(self, producer=None, customer=None, reason="",
                  status=BankMovement.CALCULATED_INVOICE, amount_in=D("0"), amount_out=D("10")):
        return BankAccount.objects.create(
            operation_date=datetime.date(2026, 12, 5),
            operation_status=status,
            producer=producer,
            customer=customer,
            business_reason=reason,
            bank_amount_in=amount_in,
            bank_amount_out=amount_out,
            operation_comment="test",
        )

    # --- producer side -------------------------------------------------

    def test_producer_dry_run_changes_nothing(self):
        movement = self._movement(producer=self.fourmanoy)
        call_command("classify_bank_movements", "--side", "producer", "--dry-run")
        movement.refresh_from_db()
        self.assertEqual(movement.business_reason, "")

    def test_producer_calculated_invoice_classified_as_producer_payment(self):
        movement = self._movement(producer=self.fourmanoy)
        call_command("classify_bank_movements", "--side", "producer")
        movement.refresh_from_db()
        self.assertEqual(
            movement.business_reason, BankAccountBusinessReason.PRODUCER_PAYMENT
        )
        # Idempotent
        call_command("classify_bank_movements", "--side", "producer")
        movement.refresh_from_db()
        self.assertEqual(
            movement.business_reason, BankAccountBusinessReason.PRODUCER_PAYMENT
        )

    def test_producer_filter_restricts_scope(self):
        fourmanoy_movement = self._movement(producer=self.fourmanoy)
        other_movement = self._movement(producer=self.other_producer)
        call_command(
            "classify_bank_movements", "--side", "producer", "--producer", "Fourmanoy"
        )
        fourmanoy_movement.refresh_from_db()
        other_movement.refresh_from_db()
        self.assertEqual(
            fourmanoy_movement.business_reason,
            BankAccountBusinessReason.PRODUCER_PAYMENT,
        )
        self.assertEqual(other_movement.business_reason, "")

    # --- customer side -------------------------------------------------

    def test_customer_cash_in_classified_as_customer_payment(self):
        movement = self._movement(
            customer=self.carol,
            status=BankMovement.NOT_LATEST_TOTAL,
            amount_in=D("20"),
            amount_out=D("0"),
        )
        call_command("classify_bank_movements", "--side", "customer")
        movement.refresh_from_db()
        self.assertEqual(
            movement.business_reason, BankAccountBusinessReason.CUSTOMER_PAYMENT
        )

    def test_customer_cash_out_classified_as_customer_refund(self):
        movement = self._movement(
            customer=self.carol,
            status=BankMovement.NOT_LATEST_TOTAL,
            amount_in=D("0"),
            amount_out=D("15"),
        )
        call_command("classify_bank_movements", "--side", "customer")
        movement.refresh_from_db()
        self.assertEqual(
            movement.business_reason, BankAccountBusinessReason.CUSTOMER_REFUND
        )

    def test_group_account_and_internal_entries_are_excluded(self):
        group_movement = self._movement(
            customer=self.group,
            status=BankMovement.NOT_LATEST_TOTAL,
            amount_in=D("50"),
            amount_out=D("0"),
        )
        profit_movement = self._movement(
            customer=self.carol,
            status=BankMovement.PROFIT,
            amount_in=D("5"),
            amount_out=D("0"),
        )
        call_command("classify_bank_movements", "--side", "customer")
        group_movement.refresh_from_db()
        profit_movement.refresh_from_db()
        self.assertEqual(group_movement.business_reason, "")
        self.assertEqual(profit_movement.business_reason, "")

    def test_customer_side_does_not_touch_producers(self):
        producer_movement = self._movement(producer=self.fourmanoy)
        call_command("classify_bank_movements", "--side", "customer")
        producer_movement.refresh_from_db()
        self.assertEqual(producer_movement.business_reason, "")

    def test_customer_filter_restricts_scope(self):
        carol_movement = self._movement(
            customer=self.carol,
            status=BankMovement.NOT_LATEST_TOTAL,
            amount_in=D("20"),
            amount_out=D("0"),
        )
        call_command(
            "classify_bank_movements", "--side", "customer", "--customer", "Carol"
        )
        carol_movement.refresh_from_db()
        self.assertEqual(
            carol_movement.business_reason, BankAccountBusinessReason.CUSTOMER_PAYMENT
        )

    def test_customer_dry_run_changes_nothing(self):
        movement = self._movement(
            customer=self.carol,
            status=BankMovement.NOT_LATEST_TOTAL,
            amount_in=D("20"),
            amount_out=D("0"),
        )
        call_command("classify_bank_movements", "--side", "customer", "--dry-run")
        movement.refresh_from_db()
        self.assertEqual(movement.business_reason, "")
