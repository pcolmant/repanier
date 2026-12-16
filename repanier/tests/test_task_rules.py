"""Server-side rules of the task registration (task_form_ajax), unchanged
since 2017 but never covered by tests:

- leaving a task (value=0): free while the permanence is PLANNED,
  otherwise only while it is not CLOSED and the registration is less
  than 24 h old;
- registering (value=1): free task + role accepting registrations +
  permanence status <= SEND + member may_order;
- anything else is a silent "ko".
"""
import datetime
import unittest

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from repanier.const import SaleStatus
from repanier.models.customer import Customer
from repanier.models.permanence import Permanence

from django.apps import apps as django_apps

TASKS_INSTALLED = django_apps.is_installed("tasks")
if TASKS_INSTALLED:
    from tasks.models_task import LUT_PermanenceRole, PermanenceBoard
else:
    LUT_PermanenceRole = PermanenceBoard = None

task_required = unittest.skipUnless(
    TASKS_INSTALLED, "repanier-tasks package not installed"
)


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
@task_required
class TaskAjaxRulesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(), status=SaleStatus.OPENED
        )
        cls.user = User.objects.create_user(
            username="member@example.com", email="member@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=cls.user,
            short_basket_name="Membre",
            may_order=True,
        )
        cls.user_no_order = User.objects.create_user(
            username="frozen@example.com", email="frozen@example.com", password="x"
        )
        cls.customer_no_order = Customer.objects.create(
            user=cls.user_no_order,
            short_basket_name="Froid",
            may_order=False,
        )

    def create_board(self, status=None, customer=None, may_register=True):
        if status is not None:
            Permanence.objects.filter(id=self.permanence.id).update(status=status)
        return PermanenceBoard.objects.create(
            permanence=self.permanence,
            permanence_date=self.permanence.permanence_date,
            permanence_role=LUT_PermanenceRole.objects.create(
                short_name_v2="Permanence", customers_may_register=may_register
            ),
            customer=customer,
            is_registered_on=timezone.now() if customer else None,
        )

    def ajax(self, board, value):
        self.client.force_login(self.user)
        return self.client.get(
            reverse("repanier:task_form_ajax"),
            {"task": board.id, "value": value},
        )

    def test_leave_is_free_while_planned(self):
        board = self.create_board(status=SaleStatus.PLANNED, customer=self.customer)
        response = self.ajax(board, 0)
        self.assertEqual(response.json()["status"], "ok")
        board.refresh_from_db()
        self.assertIsNone(board.customer)

    def test_leave_is_allowed_within_24h_of_registration(self):
        board = self.create_board(customer=self.customer)
        response = self.ajax(board, 0)
        self.assertEqual(response.json()["status"], "ok")
        board.refresh_from_db()
        self.assertIsNone(board.customer)

    def test_leave_is_refused_after_24h_of_registration(self):
        board = self.create_board(customer=self.customer)
        PermanenceBoard.objects.filter(id=board.id).update(
            is_registered_on=timezone.now() - datetime.timedelta(hours=25)
        )
        response = self.ajax(board, 0)
        self.assertEqual(response.json()["status"], "ko")
        board.refresh_from_db()
        self.assertEqual(board.customer_id, self.customer.id)

    def test_leave_is_refused_from_closed_on(self):
        board = self.create_board(status=SaleStatus.CLOSED, customer=self.customer)
        response = self.ajax(board, 0)
        self.assertEqual(response.json()["status"], "ko")
        board.refresh_from_db()
        self.assertEqual(board.customer_id, self.customer.id)

    def test_enroll_is_allowed_until_send(self):
        board = self.create_board(status=SaleStatus.SEND)
        response = self.ajax(board, 1)
        self.assertEqual(response.json()["status"], "ok")
        board.refresh_from_db()
        self.assertEqual(board.customer_id, self.customer.id)
        self.assertIsNotNone(board.is_registered_on)

    def test_enroll_is_refused_from_wait_for_invoiced_on(self):
        board = self.create_board(status=SaleStatus.WAIT_FOR_INVOICED)
        response = self.ajax(board, 1)
        self.assertEqual(response.json()["status"], "ko")
        board.refresh_from_db()
        self.assertIsNone(board.customer)

    def test_enroll_is_refused_when_the_task_is_taken(self):
        other_user = User.objects.create_user(
            username="other@example.com", email="other@example.com", password="x"
        )
        other_customer = Customer.objects.create(
            user=other_user, short_basket_name="Autre", may_order=True
        )
        board = self.create_board(customer=other_customer)
        response = self.ajax(board, 1)
        self.assertEqual(response.json()["status"], "ko")
        board.refresh_from_db()
        self.assertEqual(board.customer_id, other_customer.id)

    def test_enroll_is_refused_when_the_role_does_not_accept(self):
        board = self.create_board(may_register=False)
        response = self.ajax(board, 1)
        self.assertEqual(response.json()["status"], "ko")
        board.refresh_from_db()
        self.assertIsNone(board.customer)

    def test_member_who_cannot_order_gets_a_404(self):
        board = self.create_board()
        self.client.force_login(self.user_no_order)
        response = self.client.get(
            reverse("repanier:task_form_ajax"),
            {"task": board.id, "value": 1},
        )
        self.assertEqual(response.status_code, 404)
        board.refresh_from_db()
        self.assertIsNone(board.customer)

    def test_leaving_somebody_else_task_is_refused(self):
        other_user = User.objects.create_user(
            username="other@example.com", email="other@example.com", password="x"
        )
        other_customer = Customer.objects.create(
            user=other_user, short_basket_name="Autre", may_order=True
        )
        board = self.create_board(customer=other_customer)
        response = self.ajax(board, 0)
        self.assertEqual(response.json()["status"], "ko")
        board.refresh_from_db()
        self.assertEqual(board.customer_id, other_customer.id)
