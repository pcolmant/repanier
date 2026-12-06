import os
import tempfile
from datetime import timedelta
from decimal import Decimal as D

from django.contrib import admin
from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from repanier.admin.configuration import ConfigurationAdmin
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.permanence import Permanence
from repanier.tests.test_adjustments import build_journey_to_send
from repanier.tools import create_or_update_one_cart_item
from repanier.xlsx.export_file import (
    make_export_token,
    resolve_export_token,
    save_permanence_export,
)


class ExportTokenTest(TestCase):
    def test_token_roundtrip(self):
        permanence = Permanence.objects.create(
            permanence_date=timezone.now().date()
        )
        token = make_export_token(permanence)
        self.assertEqual(resolve_export_token(token), permanence.id)

    def test_tampered_token_is_rejected(self):
        permanence = Permanence.objects.create(
            permanence_date=timezone.now().date()
        )
        token = make_export_token(permanence)[:-2] + "xx"
        self.assertIsNone(resolve_export_token(token))
        self.assertIsNone(resolve_export_token("not-a-token"))


class SaveExportTest(TestCase):
    def test_save_writes_file_and_updates_permanence(self):
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                permanence = Permanence.objects.create(
                    permanence_date=timezone.now().date()
                )
                from openpyxl import Workbook

                wb = Workbook()
                relative = save_permanence_export(permanence, wb, "order.xlsx")
                permanence.refresh_from_db()
                self.assertEqual(permanence.export_xlsx, relative)
                self.assertIsNotNone(permanence.export_generated_on)
                self.assertTrue(
                    os.path.isfile(os.path.join(media, relative))
                )


class CleanupOldExportsTest(TestCase):
    def test_old_export_removed_recent_kept(self):
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                from openpyxl import Workbook

                old = Permanence.objects.create(permanence_date=timezone.now().date())
                recent = Permanence.objects.create(permanence_date=timezone.now().date())
                save_permanence_export(old, Workbook(), "old.xlsx")
                save_permanence_export(recent, Workbook(), "recent.xlsx")
                Permanence.objects.filter(pk=old.pk).update(
                    export_generated_on=timezone.now() - timedelta(days=40)
                )
                call_command("cleanup_old_exports", "--days", "30")
                old.refresh_from_db()
                recent.refresh_from_db()
                self.assertEqual(old.export_xlsx, "")
                self.assertIsNone(old.export_generated_on)
                self.assertTrue(recent.export_xlsx)
                self.assertTrue(
                    os.path.isfile(os.path.join(media, recent.export_xlsx))
                )


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class PermanenceExportsViewsTest(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(self.media.cleanup)

        self.permanence = Permanence.objects.create(
            permanence_date=timezone.now().date()
        )
        user = User.objects.create_user(
            username="m@example.org", email="m@example.org", password="x"
        )
        self.customer = Customer.objects.create(
            user=user, short_basket_name="Membre", may_order=True
        )
        from openpyxl import Workbook

        save_permanence_export(self.permanence, Workbook(), "order.xlsx")

    def test_exports_page_requires_login(self):
        response = self.client.get(
            reverse("repanier:permanence_exports", args=[self.permanence.id])
        )
        self.assertEqual(response.status_code, 302)

    def test_exports_page_lists_download_for_member(self):
        self.client.force_login(self.customer.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=[self.permanence.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "exports/")

    def test_download_with_valid_token(self):
        token = make_export_token(self.permanence)
        response = self.client.get(
            reverse(
                "repanier:permanence_export_download",
                args=[self.permanence.id, token],
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Disposition"].startswith("attachment"))

    def test_download_rejects_bad_token(self):
        response = self.client.get(
            reverse(
                "repanier:permanence_export_download",
                args=[self.permanence.id, "badtoken"],
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_download_404_without_export(self):
        other = Permanence.objects.create(permanence_date=timezone.now().date())
        token = make_export_token(other)
        response = self.client.get(
            reverse("repanier:permanence_export_download", args=[other.id, token])
        )
        self.assertEqual(response.status_code, 404)


class ClosingStaffMailTest(TestCase):
    def test_closing_mail_has_link_not_attachment_and_export_is_saved(self):
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                customer, producer, permanence, offer_item, product = (
                    build_journey_to_send()
                )
                create_or_update_one_cart_item(
                    customer=customer,
                    offer_item_id=offer_item.id,
                    q_order=D("1"),
                    comment="",
                )
                from unittest.mock import patch

                from openpyxl import Workbook

                from repanier.email import email_order

                # The xlsx content is irrelevant here: stub the generator so the
                # test also runs on SQLite (CI), which has no DISTINCT ON fields.
                with patch(
                    "repanier.email.email_order.generate_customer_xlsx",
                    lambda *a, **kw: (Workbook(), None),
                ):
                    email_order.email_order(permanence.id, everything=True)

                permanence.refresh_from_db()
                self.assertTrue(permanence.export_xlsx)
                self.assertTrue(
                    os.path.isfile(os.path.join(media, permanence.export_xlsx))
                )
                # The staff closing mail carries the exports link and no xlsx
                # attachment. Only the per-customer closing mail (transactional,
                # with payment info) keeps its own xlsx.
                # Note: the auto-created coordinator reuses the very first
                # customer, so recipient filtering cannot tell the two mails
                # apart — count attachments instead.
                # (image attachments = the Repanier logo embedded via cid)
                def has_real_attachment(m):
                    for a in m.attachments:
                        mimetype = getattr(a, "mimetype", None) or a.get_content_type()
                        if not mimetype.startswith("image/"):
                            return True
                    return False

                attached = [m for m in mail.outbox if has_real_attachment(m)]
                self.assertEqual(len(attached), 1)
                self.assertEqual(attached[0].to, [customer.user.email])
                staff_mails = [m for m in mail.outbox if not has_real_attachment(m)]
                self.assertTrue(staff_mails)


class ReopenClearsExportTest(TestCase):
    def test_reopen_clears_export_fields(self):
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                from openpyxl import Workbook

                from repanier.const import SaleStatus

                permanence = Permanence.objects.create(
                    permanence_date=timezone.now().date(), status=SaleStatus.SEND
                )
                save_permanence_export(permanence, Workbook(), "order.xlsx")
                permanence.refresh_from_db()
                self.assertTrue(permanence.export_xlsx)

                call_command("reopen_closed_order", str(permanence.id))

                permanence.refresh_from_db()
                self.assertEqual(permanence.export_xlsx, "")
                self.assertIsNone(permanence.export_generated_on)
                self.assertEqual(str(permanence.status), str(SaleStatus.OPENED))


class ExportSaveFailureTest(TestCase):
    def test_save_failure_does_not_break_closing_mail(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                customer, producer, permanence, offer_item, product = (
                    build_journey_to_send()
                )
                create_or_update_one_cart_item(
                    customer=customer,
                    offer_item_id=offer_item.id,
                    q_order=D("1"),
                    comment="",
                )
                from openpyxl import Workbook

                from repanier.email import email_order

                # Stub the xlsx generator: SQLite (CI) has no DISTINCT ON fields.
                with patch(
                    "repanier.email.email_order.generate_customer_xlsx",
                    lambda *a, **kw: (Workbook(), None),
                ), patch(
                    "repanier.xlsx.export_file.save_permanence_export",
                    side_effect=OSError("disk full"),
                ):
                    email_order.email_order(permanence.id, everything=True)

                permanence.refresh_from_db()
                self.assertEqual(permanence.export_xlsx, "")
                # The staff mail is still sent, without real attachment
                # (only the cid-embedded Repanier logo image is attached)
                self.assertTrue(mail.outbox)
                self.assertTrue(
                    any(
                        all(
                            (getattr(a, "mimetype", None) or a.get_content_type())
                            .startswith("image/")
                            for a in m.attachments
                        )
                        for m in mail.outbox
                    )
                )


class ConfigurationAdminTest(TestCase):
    def test_abstract_order_option_removed_from_fieldsets(self):
        user = User.objects.create_user(
            username="admin@example.org", email="admin@example.org",
            is_staff=True, is_superuser=True,
        )
        request = RequestFactory().get("/")
        request.user = user
        model_admin = ConfigurationAdmin(Configuration, admin.site)
        all_fields = [
            field
            for _, opts in model_admin.get_fieldsets(request)
            for field in opts["fields"]
        ]
        flat = []
        for field in all_fields:
            flat.extend(field if isinstance(field, (list, tuple)) else [field])
        self.assertNotIn("send_abstract_order_mail_to_customer", flat)
        self.assertIn("send_order_mail_to_board", flat)
