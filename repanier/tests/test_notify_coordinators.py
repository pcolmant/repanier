import datetime

from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.const import SaleStatus
from repanier.models.customer import Customer
from repanier.models.lut import LUT_PermanenceRole
from repanier.models.permanence import Permanence
from repanier.models.permanenceboard import PermanenceBoard
from repanier.tests.test_exports_access import create_staff_member


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class NotifyCoordinatorsBadgeTest(TestCase):
    """The "upcoming permanence" dot on the notify form is a hint tied to
    the selected permanence: it stays hidden until the user picks one of
    the near permanences containing that person."""

    @classmethod
    def setUpTestData(cls):
        cls.on_duty = create_staff_member("duty@example.com", "duty@example.com")
        cls.viewer = create_staff_member("viewer@example.com", "viewer@example.com")
        cls.on_duty_customer = Customer.objects.get(user=cls.on_duty)
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today() + datetime.timedelta(days=3),
            status=SaleStatus.PLANNED,
        )
        cls.board = PermanenceBoard.objects.create(
            permanence=cls.permanence,
            permanence_date=cls.permanence.permanence_date,
            permanence_role=LUT_PermanenceRole.objects.create(short_name_v2="Permanence"),
            customer=cls.on_duty_customer,
        )

    def get_page(self):
        self.client.force_login(self.viewer)
        return self.client.get(reverse("repanier:send_mail_to_coordinators_view"))

    def test_badge_is_rendered_hidden_before_any_selection(self):
        response = self.get_page()
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        # The markup only; the string alone also matches the JS selector.
        self.assertGreaterEqual(content.count("near-permanence-badge d-none"), 1)

    def test_only_the_person_on_duty_carries_a_badge(self):
        response = self.get_page()
        content = response.content.decode()
        self.assertEqual(content.count("near-permanence-badge d-none"), 1)

    def test_no_badge_without_near_permanence_task(self):
        self.board.delete()
        response = self.get_page()
        content = response.content.decode()
        self.assertNotIn("near-permanence-badge d-none", content)
