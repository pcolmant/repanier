"""GROUP_INCOME / GROUP_EXPENSE movements must be booked on the group account.

Since the bank anchor (LATEST_TOTAL) is recalculated at invoicing from the
movements attached to a customer or a producer (Permanence.invoice), group
income/expense movements left on customer=None would never move the anchor.
They are now forced onto the buying group account
(Customer.represent_this_buyinggroup=True).
"""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import RequestFactory, TestCase

from repanier.const import (
    BankAccountBusinessReason,
    BankMovement,
    SaleStatus,
)
from repanier.models.bankaccount import BankAccount
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer

D = Decimal
GROUP_REASONS = (
    BankAccountBusinessReason.GROUP_EXPENSE,
    BankAccountBusinessReason.GROUP_INCOME,
)


class GroupMovementValidationTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.group = Customer.get_or_create_group()
        user = User.objects.create_user(
            username="alice@example.com", email="alice@example.com", password="x"
        )
        cls.other = Customer.objects.create(
            user=user, short_basket_name="Alice", may_order=True
        )
        cls.producer = Producer.objects.create(short_profile_name="Ferme")

    def test_group_expense_without_customer_rejected(self):
        with self.assertRaises(ValidationError):
            BankAccount.validate_explicit_movement(
                business_reason=BankAccountBusinessReason.GROUP_EXPENSE,
                customer=None,
                producer=None,
                bank_amount_in=D("0"),
                bank_amount_out=D("10"),
            )

    def test_group_expense_on_regular_customer_rejected(self):
        with self.assertRaises(ValidationError):
            BankAccount.validate_explicit_movement(
                business_reason=BankAccountBusinessReason.GROUP_EXPENSE,
                customer=self.other,
                producer=None,
                bank_amount_in=D("0"),
                bank_amount_out=D("10"),
            )

    def test_group_expense_on_producer_rejected(self):
        with self.assertRaises(ValidationError):
            BankAccount.validate_explicit_movement(
                business_reason=BankAccountBusinessReason.GROUP_EXPENSE,
                customer=self.group,
                producer=self.producer,
                bank_amount_in=D("0"),
                bank_amount_out=D("10"),
            )

    def test_group_expense_on_group_account_ok(self):
        unusual = BankAccount.validate_explicit_movement(
            business_reason=BankAccountBusinessReason.GROUP_EXPENSE,
            customer=self.group,
            producer=None,
            bank_amount_in=D("0"),
            bank_amount_out=D("10"),
        )
        self.assertFalse(unusual)

    def test_group_income_on_group_account_ok(self):
        unusual = BankAccount.validate_explicit_movement(
            business_reason=BankAccountBusinessReason.GROUP_INCOME,
            customer=self.group,
            producer=None,
            bank_amount_in=D("25"),
            bank_amount_out=D("0"),
        )
        self.assertFalse(unusual)

    def test_group_income_wrong_direction_rejected(self):
        with self.assertRaises(ValidationError):
            BankAccount.validate_explicit_movement(
                business_reason=BankAccountBusinessReason.GROUP_INCOME,
                customer=self.group,
                producer=None,
                bank_amount_in=D("0"),
                bank_amount_out=D("25"),
            )


class AssignGroupMovementsCommandTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.group = Customer.get_or_create_group()

    def _legacy_group_movement(self, reason, amount_in, amount_out):
        # Legacy movements were saved without customer: bypass the new validation
        movement = BankAccount(
            operation_date=datetime.date.today(),
            operation_status=BankMovement.NOT_LATEST_TOTAL,
            business_reason=reason,
            customer=None,
            producer=None,
            bank_amount_in=amount_in,
            bank_amount_out=amount_out,
            operation_comment="legacy",
        )
        movement.save(skip_explicit_validation=True)
        return movement

    def test_dry_run_changes_nothing(self):
        movement = self._legacy_group_movement(
            BankAccountBusinessReason.GROUP_EXPENSE, D("0"), D("10")
        )
        call_command("assign_group_movements_to_buyinggroup", "--dry-run")
        movement.refresh_from_db()
        self.assertIsNone(movement.customer_id)

    def test_assigns_legacy_movements_to_buyinggroup(self):
        expense = self._legacy_group_movement(
            BankAccountBusinessReason.GROUP_EXPENSE, D("0"), D("10")
        )
        income = self._legacy_group_movement(
            BankAccountBusinessReason.GROUP_INCOME, D("5"), D("0")
        )
        call_command("assign_group_movements_to_buyinggroup")
        expense.refresh_from_db()
        income.refresh_from_db()
        self.assertEqual(expense.customer_id, self.group.id)
        self.assertEqual(income.customer_id, self.group.id)
        self.assertIsNone(expense.producer_id)
        # Idempotent: a second run finds nothing to do
        call_command("assign_group_movements_to_buyinggroup")
        expense.refresh_from_db()
        self.assertEqual(expense.customer_id, self.group.id)


class GroupAccountNotProposedInAutocompletesTest(TestCase):
    """The buying group account must not appear in the member/producer pickers
    of the bank movement form (it is forced server-side for GROUP_* only)."""

    @classmethod
    def setUpTestData(cls):
        cls.group_customer = Customer.get_or_create_group()
        cls.group_producer = Producer.get_or_create_group()
        cls.staff = User.objects.create_user(
            username="staff@example.com",
            email="staff@example.com",
            password="x",
            is_staff=True,
        )
        cls.other = Customer.objects.create(
            user=User.objects.create_user(
                username="bob@example.com", email="bob@example.com", password="x"
            ),
            short_basket_name="Bob",
            may_order=True,
        )
        cls.other_producer = Producer.objects.create(short_profile_name="Ferme Bob")

    def _qs(self, view_class):
        from repanier.admin.bankaccount import CustomerAutocomplete, ProducerAutocomplete

        request = RequestFactory().get("/")
        request.user = self.staff
        view = view_class()
        view.request = request
        view.kwargs = {}
        view.q = ""
        return view.get_queryset()

    def test_customer_autocomplete_excludes_buyinggroup(self):
        from repanier.admin.bankaccount import CustomerAutocomplete

        pks = list(self._qs(CustomerAutocomplete).values_list("pk", flat=True))
        self.assertNotIn(self.group_customer.pk, pks)
        self.assertIn(self.other.pk, pks)

    def test_producer_autocomplete_excludes_buyinggroup(self):
        from repanier.admin.bankaccount import ProducerAutocomplete

        pks = list(self._qs(ProducerAutocomplete).values_list("pk", flat=True))
        self.assertNotIn(self.group_producer.pk, pks)
        self.assertIn(self.other_producer.pk, pks)


class GroupMovementInAnchorTest(TestCase):
    """A group expense booked on the group account must move the bank anchor
    at the next invoicing."""

    def test_group_expense_moves_the_anchor_at_invoicing(self):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        BankAccount.objects.create(
            operation_status=BankMovement.LATEST_TOTAL,
            operation_date=datetime.date(2026, 12, 1),
            bank_amount_in=D("100"),
            bank_amount_out=D("0"),
            operation_comment="Relevé bancaire",
        )
        group = Customer.get_or_create_group()
        BankAccount.objects.create(
            operation_date=datetime.date(2026, 12, 2),
            operation_status=BankMovement.NOT_LATEST_TOTAL,
            business_reason=BankAccountBusinessReason.GROUP_EXPENSE,
            customer=group,
            producer=None,
            bank_amount_in=D("0"),
            bank_amount_out=D("30"),
            operation_comment="Dépense du groupe",
        )
        permanence = Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 3), status=SaleStatus.SEND
        )
        permanence.invoice(payment_date=datetime.date(2026, 12, 3))
        anchor = BankAccount.get_latest_total()
        net = anchor.bank_amount_in.amount - anchor.bank_amount_out.amount
        self.assertEqual(net, D("70"))


class MembershipFeeBankMovementBlockedTest(TestCase):
    """Membership fee bank movements (status 150) cannot be created manually
    or imported: the membership fee is managed via the Configuration screen
    and applied automatically at order closing."""

    def _movement(self):
        customer = Customer.objects.create(
            user=User.objects.create_user(
                username="dana@example.com", email="dana@example.com", password="x"
            ),
            short_basket_name="Dana",
            may_order=True,
        )
        return BankAccount(
            operation_date=datetime.date(2026, 12, 5),
            operation_status=BankMovement.MEMBERSHIP_FEE,
            customer=customer,
            bank_amount_in=D("15"),
            bank_amount_out=D("0"),
            operation_comment="cotisation manuelle",
        )

    def test_save_rejects_membership_fee_status(self):
        with self.assertRaises(ValidationError):
            self._movement().save()

    def test_save_rejects_even_with_skip_explicit_validation(self):
        with self.assertRaises(ValidationError):
            self._movement().save(skip_explicit_validation=True)

    def test_clean_rejects_membership_fee_status(self):
        with self.assertRaises(ValidationError):
            self._movement().clean()
