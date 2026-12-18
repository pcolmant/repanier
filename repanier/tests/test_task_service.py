"""Degradation contract of the task-domain service boundary (phase 1).

When no task adapter is registered (or a NullTaskService is forced),
the core must keep working with neutral values: permanence exports stay
staff-only, the opening-mail reader filter loses the task criterion,
participation counters are zero, the dashboard task cards show 0/0 and
the permanence board column renders empty.
"""
import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.models.customer import Customer
from repanier.models.permanence import Permanence
from repanier.services.tasks import (
    NullTaskService,
    get_task_service,
    register_task_service,
    reset_task_service,
)


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class NullTaskServiceTest(TestCase):
    def setUp(self):
        register_task_service(NullTaskService())

    def tearDown(self):
        reset_task_service()

    def test_neutral_defaults(self):
        service = get_task_service()
        self.assertIsInstance(service, NullTaskService)
        self.assertFalse(service.is_enabled())
        self.assertFalse(service.has_task(1, 1))
        self.assertEqual(service.roles_by_customer(1), {})
        self.assertEqual(service.build_task_notice(["x"]), "")
        self.assertEqual(service.board_customers(1), [])
        self.assertEqual(
            service.participation_counter(1, "2026-01-01", "2026-12-31"), Decimal(0)
        )
        self.assertEqual(service.board_html(Permanence(id=1)), "")
        self.assertEqual(service.board_composition_html(Permanence(id=1)), "")
        self.assertEqual(
            service.dashboard_task_stats([]),
            {"slots": 0, "filled": 0, "understaffed": []},
        )
        self.assertEqual(service.upcoming_boards(1), [])
        self.assertEqual(service.activity_count(1, "2026-01-01"), 0)
        self.assertEqual(service.coordinator_boards("2026-01-01", "2026-01-31"), [])
        self.assertEqual(service.xlsx_boards(Permanence(id=1)), [])
        self.assertFalse(service.any_board_exists())
        self.assertIsNone(service.board_by_id(1))
        self.assertEqual(service.boards_of(1), [])
        self.assertEqual(service.board_reader_customer_ids("2026-01-01"), set())
        self.assertEqual(service.customer_upcoming_boards(1, "2026-01-01"), [])
        # No-op writes must not raise.
        service.duplicate_boards(None, None)
        service.delete_boards(1)
        service.update_boards_date(1, "2026-01-01")

    def test_participation_counter_delegates_to_service(self):
        user = User.objects.create_user(username="m1", email="m1@example.com")
        customer = Customer.objects.create(
            user=user, short_basket_name="Member 1", may_order=True
        )
        self.assertEqual(customer.get_participation_counter(), Decimal(0))

    def test_permanence_board_column_is_empty(self):
        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today()
        )
        self.assertEqual(permanence.get_board, "")
        self.assertEqual(permanence.get_html_board_composition(), "")
        permanence.duplicate_permanence_board(
            Permanence.objects.create(permanence_date=datetime.date.today())
        )
        permanence.duplicate_permanence_board_and_registration(
            Permanence.objects.create(permanence_date=datetime.date.today())
        )

    def test_exports_view_staff_only_without_task(self):
        user = User.objects.create_user(
            username="member", email="member@example.com", password="x"
        )
        Customer.objects.create(
            user=user, short_basket_name="Member", may_order=True
        )
        self.client.force_login(user)
        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today()
        )
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(permanence.id,))
        )
        self.assertEqual(response.status_code, 403)


class CheckTasksTablesTest(TestCase):
    """The check_tasks_tables guard must flag destructive migrations on the
    protected task tables unless they are state-only adoption operations."""

    def _migration(self, operations):
        from django.db.migrations.migration import Migration

        migration = Migration("0099_test", "repanier")
        migration.operations = operations
        return {("repanier", "0099_test"): migration}

    def test_top_level_delete_model_is_flagged(self):
        from django.db.migrations.operations.models import DeleteModel

        from repanier.management.commands.check_tasks_tables import (
            find_destructive_task_ops,
        )

        migrations = self._migration([DeleteModel("PermanenceBoard")])
        problems = find_destructive_task_ops(migrations)
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0][0], "repanier")
        self.assertIsInstance(problems[0][2], DeleteModel)

    def test_delete_tourestimate_is_flagged(self):
        from django.db.migrations.operations.models import DeleteModel

        from repanier.management.commands.check_tasks_tables import (
            find_destructive_task_ops,
        )

        migrations = self._migration([DeleteModel("TourEstimate")])
        problems = find_destructive_task_ops(migrations)
        self.assertEqual(len(problems), 1)

    def test_state_only_adoption_is_allowed(self):
        from django.db.migrations.operations.models import DeleteModel
        from django.db.migrations.operations.special import SeparateDatabaseAndState

        from repanier.management.commands.check_tasks_tables import (
            find_destructive_task_ops,
        )

        migrations = self._migration(
            [
                SeparateDatabaseAndState(
                    state_operations=[
                        DeleteModel("LUT_PermanenceRole"),
                        DeleteModel("PermanenceBoard"),
                    ],
                    database_operations=[],
                )
            ]
        )
        self.assertEqual(find_destructive_task_ops(migrations), [])

    def test_unrelated_delete_model_is_allowed(self):
        from django.db.migrations.operations.models import DeleteModel

        from repanier.management.commands.check_tasks_tables import (
            find_destructive_task_ops,
        )

        migrations = self._migration([DeleteModel("SomeOtherModel")])
        self.assertEqual(find_destructive_task_ops(migrations), [])
