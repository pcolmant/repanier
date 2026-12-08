import datetime
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.const import EmailNature, SaleStatus
from repanier.email.email_order import email_order
from repanier.models.emaillog import EmailLog
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.tests.test_exports_access import create_staff_member
from repanier.xlsx.export_file import (
    make_producer_order_token,
    resolve_producer_order_token,
)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class ProducerManualResendTest(TestCase):
    """When the mail provider throttles, the responsible sends each
    producer his order sheet from his own mailbox: the EmailLog rows of
    the producer closing mails carry the producer, so the admin can offer
    a mailto: link and a signed, login-free download of the order sheet.
    """

    @classmethod
    def setUpTestData(cls):
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
        )
        cls.producer = Producer.objects.create(
            short_profile_name="Ferme Zero",
            email="ferme@example.org",
        )
        cls.permanence.producers.add(cls.producer)
        cls.other_producer = Producer.objects.create(
            short_profile_name="Autre ferme",
            email="autre@example.org",
        )

    def test_producer_token_roundtrip_and_tampering(self):
        token = make_producer_order_token(self.permanence.id, self.producer.id)
        self.assertEqual(
            resolve_producer_order_token(token),
            (self.permanence.id, self.producer.id),
        )
        self.assertIsNone(resolve_producer_order_token(token[:-2] + "zz"))

    def test_closing_mail_logs_the_producer(self):
        mail.outbox.clear()
        email_order(self.permanence.id, everything=True)
        self.assertTrue(
            EmailLog.objects.filter(
                producer=self.producer,
                permanence=self.permanence,
                nature=EmailNature.ORDER,
                recipient_email="ferme@example.org",
            ).exists()
        )

    def test_download_serves_the_order_sheet_without_login(self):
        token = make_producer_order_token(self.permanence.id, self.producer.id)
        url = reverse(
            "repanier:producer_order_download",
            args=(self.permanence.id, self.producer.id, token),
        )
        with patch(
            "repanier.xlsx.xlsx_order.generate_producer_xlsx"
        ) as generate:
            generate.return_value = __import__("openpyxl").Workbook()
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("xlsx", response["Content-Disposition"])

    def test_download_rejects_a_bad_token(self):
        token = make_producer_order_token(self.permanence.id, self.producer.id)
        url = reverse(
            "repanier:producer_order_download",
            args=(self.permanence.id, self.producer.id, token[:-2] + "zz"),
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_download_refuses_a_planned_permanence(self):
        self.permanence.status = SaleStatus.PLANNED
        self.permanence.save(update_fields=["status"])
        token = make_producer_order_token(self.permanence.id, self.producer.id)
        url = reverse(
            "repanier:producer_order_download",
            args=(self.permanence.id, self.producer.id, token),
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_download_refuses_a_producer_not_on_the_permanence(self):
        token = make_producer_order_token(
            self.permanence.id, self.other_producer.id
        )
        url = reverse(
            "repanier:producer_order_download",
            args=(self.permanence.id, self.other_producer.id, token),
        )
        with patch(
            "repanier.xlsx.xlsx_order.generate_producer_xlsx"
        ) as generate:
            generate.return_value = __import__("openpyxl").Workbook()
            response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_admin_offers_the_manual_resend_for_producer_mails(self):
        mail.outbox.clear()
        email_order(self.permanence.id, everything=True)
        staff_user = create_staff_member(
            "resend-admin@example.org", "resend-admin@example.org"
        )
        staff_user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="repanier",
                codename="view_emaillog",
            )
        )
        self.client.force_login(staff_user)
        response = self.client.get(
            reverse("admin:repanier_emaillog_changelist")
        )
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        # The mailto: link of the producer closing mail is pre-filled, and
        # the signed download link of his order sheet sits next to it.
        self.assertIn("mailto:ferme@example.org", content)
        self.assertIn(
            "permanence/{}/producer-order/{}/".format(
                self.permanence.id, self.producer.id
            ),
            content,
        )

    def test_admin_shows_no_resend_for_non_producer_mails(self):
        mail.outbox.clear()
        email_order(self.permanence.id, everything=True)
        staff_user = create_staff_member(
            "resend-admin2@example.org", "resend-admin2@example.org"
        )
        staff_user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="repanier",
                codename="view_emaillog",
            )
        )
        self.client.force_login(staff_user)
        response = self.client.get(
            reverse("admin:repanier_emaillog_changelist")
        )
        content = response.content.decode()
        # The staff/responsible closing mails carry no producer: exactly one
        # mailto: link, the one of the producer closing mail.
        self.assertEqual(
            content.count("mailto:"),
            EmailLog.objects.filter(producer__isnull=False).count(),
        )

    def test_reports_screen_links_to_the_producer_mails(self):
        # The "Rapport / listes" screen, producer orders card, carries the
        # entry point: the EmailLog list pre-filtered on this permanence's
        # producer closing mails.
        staff_user = create_staff_member(
            "reports@example.org", "reports@example.org"
        )
        self.client.force_login(staff_user)
        response = self.client.get(
            reverse("repanier:accounting_exports"),
            {"permanence": self.permanence.id, "status": SaleStatus.SEND},
        )
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(reverse("admin:repanier_emaillog_changelist"), content)
        self.assertIn("producer__isempty=0", content)
        self.assertIn("permanence__id__exact={}".format(self.permanence.id), content)

    def test_reports_screen_hides_the_link_for_a_planned_permanence(self):
        self.permanence.status = SaleStatus.PLANNED
        self.permanence.save(update_fields=["status"])
        staff_user = create_staff_member(
            "reports2@example.org", "reports2@example.org"
        )
        self.client.force_login(staff_user)
        response = self.client.get(
            reverse("repanier:accounting_exports"),
            {"permanence": self.permanence.id, "status": SaleStatus.PLANNED},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("producer__isempty=0", response.content.decode())

    def test_reports_screen_hides_the_link_once_invoiced(self):
        # The manual-resend workflow belongs to the closing itself: the
        # link disappears once the permanence moves on to invoicing.
        self.permanence.status = SaleStatus.INVOICED
        self.permanence.save(update_fields=["status"])
        staff_user = create_staff_member(
            "reports3@example.org", "reports3@example.org"
        )
        self.client.force_login(staff_user)
        response = self.client.get(
            reverse("repanier:accounting_exports"),
            {"permanence": self.permanence.id, "status": SaleStatus.INVOICED},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("producer__isempty=0", response.content.decode())


class PermanenceMailFilterTest(TestCase):
    """The permanence facet of the EmailLog list only offers the
    permanences of the mail workflow: orders opened, being closed, or
    closed - not the whole history."""

    @classmethod
    def setUpTestData(cls):
        cls.current = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
        )
        cls.opened = Permanence.objects.create(
            permanence_date=datetime.date.today() + datetime.timedelta(days=7),
            status=SaleStatus.OPENED,
        )
        cls.old = Permanence.objects.create(
            permanence_date=datetime.date.today() - datetime.timedelta(days=30),
            status=SaleStatus.ARCHIVED,
        )
        cls.planned = Permanence.objects.create(
            permanence_date=datetime.date.today() + datetime.timedelta(days=14),
            status=SaleStatus.PLANNED,
        )

    def test_facet_limits_the_permanence_choices(self):
        from django.contrib.admin import AdminSite
        from django.test import RequestFactory

        from repanier.admin.emaillog import (
            EmailLogAdmin,
            PermanenceMailFilter,
        )
        from repanier.models.emaillog import EmailLog as EmailLogModel

        model_admin = EmailLogAdmin(EmailLogModel, AdminSite())
        request = RequestFactory().get("/")
        field = EmailLogModel._meta.get_field("permanence")
        mail_filter = PermanenceMailFilter(
            field, request, {}, EmailLogModel, model_admin, "permanence"
        )
        choice_ids = {pk for pk, _ in mail_filter.field_choices(field, request, model_admin)}
        self.assertIn(self.current.id, choice_ids)
        self.assertIn(self.opened.id, choice_ids)
        self.assertNotIn(self.old.id, choice_ids)
        self.assertNotIn(self.planned.id, choice_ids)
