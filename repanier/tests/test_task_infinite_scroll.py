"""Infinite scrolling of the task screen.

The old Bootstrap 3 waypoints infinite.min.js plugin was removed with
the BS3 decommissioning (commit 7e45114e): the order screen was
migrated to the HTMX trigger pattern, the task screen was left with
dead infinite-container/infinite-item classes and a plain "Loading..."
link. These tests pin the migrated behaviour: the full page carries the
next-page HTMX trigger, and the HX requests return the task lines only.
"""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.const import SaleStatus
from repanier.models.customer import Customer
from repanier.models.permanence import Permanence

import unittest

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
class TaskViewInfiniteScrollTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(), status=SaleStatus.OPENED
        )
        # 60 tasks: the first page holds 50, the second the last 10.
        for i in range(1, 61):
            PermanenceBoard.objects.create(
                permanence=cls.permanence,
                permanence_date=cls.permanence.permanence_date,
                permanence_role=LUT_PermanenceRole.objects.create(
                    short_name_v2=f"Tâche {i}", customers_may_register=True
                ),
            )

    def test_full_page_carries_the_next_page_trigger(self):
        response = self.client.get(reverse("repanier:task_view"))
        self.assertEqual(response.status_code, 200)
        # The full scaffold renders, with the first 50 lines only.
        self.assertContains(response, "infinite-container")
        self.assertContains(response, "backToTop")
        self.assertContains(response, "infinite-item", count=50)
        # The next page is loaded by the HTMX trigger, not by a link.
        self.assertContains(response, 'hx-get="?page=2"')
        self.assertContains(response, 'hx-trigger="load delay:300ms"')
        self.assertContains(response, 'hx-swap="outerHTML"')

    def test_htmx_request_returns_the_partial_only(self):
        response = self.client.get(
            reverse("repanier:task_view"), {"page": 2}, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(response.status_code, 200)
        # The last 10 lines, without the page scaffold.
        self.assertContains(response, "infinite-item", count=10)
        self.assertNotContains(response, "backToTop")
        self.assertNotContains(response, "infinite-container")
        # Last page: no further trigger.
        self.assertNotContains(response, "hx-get=")

    def test_htmx_first_page_also_returns_the_partial(self):
        response = self.client.get(reverse("repanier:task_view"), HTTP_HX_REQUEST="true")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "infinite-item", count=50)
        self.assertNotContains(response, "backToTop")
        self.assertContains(response, 'hx-get="?page=2"')

    def test_preparation_lists_button_of_an_enrolled_task_survives_the_scroll(self):
        # A member enrolled on a task of the second page: the
        # "preparation lists" button of his task must render when the
        # infinite scrolling loads that page, exactly like the
        # first-screen rendering (the renderer is shared with the
        # task_form_ajax answer).
        user = User.objects.create_user(
            username="enrolled@example.com", email="enrolled@example.com", password="x"
        )
        customer = Customer.objects.create(
            user=user, short_basket_name="Inscrit", may_order=True
        )
        enrolled_board = PermanenceBoard.objects.create(
            permanence=self.permanence,
            permanence_date=self.permanence.permanence_date,
            permanence_role=LUT_PermanenceRole.objects.create(
                short_name_v2="Tâche inscrite", customers_may_register=True
            ),
            customer=customer,
            is_registered_on=datetime.datetime.now().astimezone(),
        )
        # 61 tasks now: the enrolled one, created last, is on page 2.
        self.client.force_login(user)

        response = self.client.get(reverse("repanier:task_view"))
        self.assertEqual(response.status_code, 200)
        # Page 1 does not show the enrolled task: no button yet.
        self.assertNotContains(response, "listes de préparation")

        response = self.client.get(
            reverse("repanier:task_view"), {"page": 2}, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tâche inscrite")
        self.assertContains(
            response,
            reverse("repanier:permanence_exports", args=(self.permanence.id,)),
        )
        self.assertContains(response, "listes de préparation")
