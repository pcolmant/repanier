"""The reminder link flow.

The reminder link travels in the opening mail: a plain GET (mail
scanner, link previewer) must only render a confirmation page - the
POST of that page registers the reminder. The token signs the
request, no login is needed.
"""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from repanier.const import SaleStatus
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.permanence import Permanence
from repanier.models.permanence_reminder import PermanenceReminder


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
    REPANIER_SETTINGS_AUTOMATIC_CLOSING_TIME=datetime.time(18, 0),
    REPANIER_SETTINGS_REMINDER_HOURS_BEFORE_CLOSING=24,
)
class ReminderViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(group_name="Test", name="100")
        user = User.objects.create_user(
            username="reader@example.com", email="reader@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=user, short_basket_name="Reader", may_order=True
        )
        closing_date = datetime.date.today() + datetime.timedelta(days=10)
        cls.permanence = Permanence.objects.create(
            permanence_date=closing_date,
            automatic_closing_date=closing_date,
            status=SaleStatus.OPENED,
        )
        cls.token = PermanenceReminder.make_token(cls.permanence.id, cls.customer.id)

    def _url(self):
        # The mails of the tests run with the French catalog: the
        # language aware middleware prefixes the unprefixed url with
        # /fr, turning a posted form into a get - the browser lands on
        # the prefixed page, so the test uses it directly.
        return "/fr/repanier/rappeler/{}/".format(self.token)

    def _has_reminder(self):
        return PermanenceReminder.objects.filter(
            permanence=self.permanence, customer=self.customer
        ).exists()

    def test_the_get_only_shows_the_confirmation_page(self):
        response = self.client.get(self._url(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'method="post"')
        self.assertFalse(self._has_reminder())

    def test_the_post_registers_the_reminder(self):
        response = self.client.post(self._url(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self._has_reminder())

    def test_a_wrong_token_is_refused(self):
        response = self.client.get("/fr/repanier/rappeler/wrong-token/", follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PermanenceReminder.objects.exists())
