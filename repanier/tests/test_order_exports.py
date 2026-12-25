import os
import tempfile
import unittest

from django.apps import apps as django_apps

TASKS_INSTALLED = django_apps.is_installed("tasks")

task_required = unittest.skipUnless(
    TASKS_INSTALLED, "repanier-tasks package not installed"
)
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
from repanier.const import SaleStatus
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
    def test_save_sanitizes_the_filename(self):
        # The export file name embeds the permanence name, and a
        # permanence may carry slashes in its name (a date like
        # 12/12/2026): without sanitizing, the save fails and the
        # exports page stays on "available at the closing" forever.
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                permanence = Permanence.objects.create(
                    permanence_date=timezone.now().date()
                )
                from openpyxl import Workbook

                wb = Workbook()
                relative = save_permanence_export(
                    permanence, wb, "Commande-livraison du 12/12/2026.xlsx"
                )
                self.assertNotIn("/", os.path.basename(relative))
                self.assertTrue(os.path.isfile(os.path.join(media, relative)))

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
@task_required
class PermanenceExportsViewsTest(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(self.media.cleanup)

        self.permanence = Permanence.objects.create(
            permanence_date=timezone.now().date(),
            # The download button only exists once the export is served,
            # i.e. from the order closing on (do not rely on the language
            # chooser repeating the page url to find "exports/").
            status=SaleStatus.SEND,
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
        # Since the exports page hands the 30-day login-free signed link,
        # it is reserved to members with a task on the permanence.
        from tasks.models_task import LUT_PermanenceRole
        from tasks.models_task import PermanenceBoard

        PermanenceBoard.objects.create(
            permanence=self.permanence,
            permanence_date=self.permanence.permanence_date,
            permanence_role=LUT_PermanenceRole.objects.create(
                short_name_v2="Permanence"
            ),
            customer=self.customer,
        )
        self.client.force_login(self.customer.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=[self.permanence.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "exports/")

    def test_exports_page_refuses_member_without_task(self):
        self.client.force_login(self.customer.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=[self.permanence.id])
        )
        self.assertEqual(response.status_code, 403)

    def test_download_with_valid_token(self):
        # The export is only served for a closed-offer permanence.
        Permanence.objects.filter(pk=self.permanence.pk).update(
            status="500"
        )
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


class ProducerClosingMailLinkTest(TestCase):
    """The producer closing mail carries no xlsx attachment anymore: the
    order sheet lives behind the signed, login-free download button."""

    def _send_closing_mail(self, producer_mail_template=None, producer_updates=None):
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                customer, producer, permanence, offer_item, product = (
                    build_journey_to_send()
                )
                producer.email = "ferme@example.org"
                if producer_updates:
                    for field, value in producer_updates.items():
                        setattr(producer, field, value)
                producer.save(update_fields=["email", *(producer_updates or {})])
                create_or_update_one_cart_item(
                    customer=customer,
                    offer_item_id=offer_item.id,
                    q_order=D("1"),
                    comment="",
                )
                if producer_mail_template is not None:
                    config = Configuration.objects.first()
                    config.order_producer_mail_v2 = producer_mail_template
                    config.save()
                from unittest.mock import patch

                from openpyxl import Workbook

                from repanier.email import email_order

                with patch(
                    "repanier.email.email_order.generate_customer_xlsx",
                    lambda *a, **kw: (Workbook(), None),
                ):
                    email_order.email_order(permanence.id, everything=True)
                return producer

    def _producer_mail(self, producer):
        producer_mails = [
            m for m in mail.outbox if m.to == ["ferme@example.org"]
        ]
        self.assertEqual(len(producer_mails), 1)
        m = producer_mails[0]
        return (
            m.alternatives[0][0] if m.alternatives else m.body
        )

    def test_button_instead_of_attachment(self):
        producer = self._send_closing_mail()
        html = self._producer_mail(producer)
        self.assertIn("producer-order/{}/".format(producer.id), html)
        self.assertIn("Télécharger votre bon de commande", html)
        # No real attachment left (the cid-embedded logo is an image).
        m = [m for m in mail.outbox if m.to == ["ferme@example.org"]][0]
        real_attachments = [
            a
            for a in m.attachments
            if not (
                getattr(a, "mimetype", None) or a.get_content_type()
            ).startswith("image/")
        ]
        self.assertEqual(real_attachments, [])

    def test_no_button_when_the_producer_has_no_order(self):
        # A permanence closed without any purchase: order_empty, no
        # download link to hand out.
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                customer, producer, permanence, offer_item, product = (
                    build_journey_to_send()
                )
                producer.email = "ferme@example.org"
                producer.save(update_fields=["email"])
                from unittest.mock import patch

                from openpyxl import Workbook

                from repanier.email import email_order

                with patch(
                    "repanier.email.email_order.generate_customer_xlsx",
                    lambda *a, **kw: (Workbook(), None),
                ), patch(
                    "repanier.email.email_order.generate_producer_xlsx",
                    lambda *a, **kw: None,
                ):
                    email_order.email_order(permanence.id, everything=True)
                producer_mails = [
                    m for m in mail.outbox if m.to == ["ferme@example.org"]
                ]
                self.assertEqual(len(producer_mails), 1)
                html = (
                    producer_mails[0].alternatives[0][0]
                    if producer_mails[0].alternatives
                    else producer_mails[0].body
                )
                self.assertNotIn("producer-order/", html)

    def test_custom_template_with_the_placeholder_renders_the_button_once(self):
        template = (
            "Cher/Chère {{ name }},<br>{{ order_download_link }}<br>{{ signature }}"
        )
        producer = self._send_closing_mail(producer_mail_template=template)
        html = self._producer_mail(producer)
        self.assertEqual(html.count("producer-order/{}/".format(producer.id)), 1)
        self.assertEqual(html.count("Télécharger votre bon de commande"), 1)
        # Rendered at the placeholder, not prepended on top.
        self.assertGreater(html.find("producer-order/"), html.find("Cher/Chère"))

    def test_template_without_the_placeholder_still_gets_the_button(self):
        # A template without {{ order_download_link }} (old "pièce jointe"
        # wording): the required tag is re-inserted at the top of the mail
        # by ensure_required_placeholders(), exactly once.
        template = "Cher/Chère {{ name }},<br>{{ signature }}"
        producer = self._send_closing_mail(producer_mail_template=template)
        html = self._producer_mail(producer)
        self.assertEqual(html.count("producer-order/{}/".format(producer.id)), 1)
        self.assertEqual(html.count("Télécharger votre bon de commande"), 1)
        self.assertLess(html.find("producer-order/"), html.find("Cher/Chère"))

    def test_deprecated_alias_long_profile_name_still_renders(self):
        # {{ long_profile_name }} is a deprecated alias of {{ name }}:
        # it is rewritten to the canonical tag before rendering.
        template = "Cher/Chère {{ long_profile_name }},<br>{{ order_download_link }}<br>{{ signature }}"
        producer = self._send_closing_mail(
            producer_mail_template=template,
            producer_updates={"long_profile_name": "Ferme du Verger"},
        )
        html = self._producer_mail(producer)
        self.assertIn("Cher/Chère Ferme du Verger,", html)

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
                # attachment. The members receive no closing mail any more:
                # their proof is the downloadable document in Repanier, and
                # the cancellation notice is the countdown on their screen.
                # (image attachments = the Repanier logo embedded via cid)
                def has_real_attachment(m):
                    for a in m.attachments:
                        mimetype = getattr(a, "mimetype", None) or a.get_content_type()
                        if not mimetype.startswith("image/"):
                            return True
                    return False

                attached = [m for m in mail.outbox if has_real_attachment(m)]
                self.assertEqual(len(attached), 0)
                staff_mails = [m for m in mail.outbox if not has_real_attachment(m)]
                self.assertTrue(staff_mails)


@task_required
class ClosingTaskMemberMailTest(TestCase):
    def test_closing_mail_to_task_member_has_amber_block_with_exports_link(self):
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                customer, producer, permanence, offer_item, product = (
                    build_journey_to_send()
                )
                from unittest.mock import patch

                from openpyxl import Workbook

                from repanier import apps
                from repanier.email import email_order
                from tasks.models_task import LUT_PermanenceRole
                from tasks.models_task import PermanenceBoard
                from repanier.xlsx.export_file import permanence_exports_url

                # A member enrolled to a task on this permanence
                task_user = User.objects.create_user(
                    username="task@example.com", email="task@example.com", password="x"
                )
                task_customer = Customer.objects.create(
                    user=task_user, short_basket_name="Tacheur", may_order=True
                )
                role = LUT_PermanenceRole.objects.create(
                    short_name_v2="1a. Le Buisson & Peter"
                )
                PermanenceBoard.objects.create(
                    permanence=permanence, permanence_role=role, customer=task_customer
                )

                with patch(
                    "repanier.email.email_order.generate_customer_xlsx",
                    lambda *a, **kw: (Workbook(), None),
                ):
                    email_order.email_order(permanence.id, everything=True)

                task_mails = [m for m in mail.outbox if m.to == [task_user.email]]
                self.assertEqual(len(task_mails), 1)
                html = (
                    task_mails[0].alternatives[0][0]
                    if task_mails[0].alternatives
                    else task_mails[0].body
                )
                # The amber task block, with the member's own roles and the
                # preparation-lists button (same as in the opening mail).
                # It appears exactly once: prepended at the top of the mail,
                # NOT again before the signature (regression: the placeholder
                # was auto-added AND the block prepended).
                self.assertEqual(html.count("#fff3cd"), 1)
                self.assertIn("1a. Le Buisson &amp; Peter", html)
                self.assertIn("Accéder aux listes de préparation", html)
                self.assertIn(permanence_exports_url(permanence), html)
                # At closing, the "place your own order before closing"
                # sentence is dropped from the block.
                self.assertNotIn("N'oubliez pas de passer votre propre commande", html)
                self.assertNotIn("Don't forget to place your own order", html)
                # The shared mail to the order responsible keeps the exports
                # link (amber manager notice since d0bb926c) but carries no
                # personal task reminder.
                responsible_mails = [m for m in mail.outbox if m.to == [customer.user.email]]
                self.assertTrue(responsible_mails)
                responsible_html = (
                    responsible_mails[0].alternatives[0][0]
                    if responsible_mails[0].alternatives
                    else responsible_mails[0].body
                )
                self.assertIn("Accéder aux listes de préparation", responsible_html)
                self.assertIn(permanence_exports_url(permanence), responsible_html)
                self.assertNotIn("inscrit(e) à une tâche", responsible_html)

    def test_closing_mail_with_custom_placeholder_renders_block_once_in_place(self):
        # A group whose order_staff_mail_v2 explicitly places
        # {{ permanence_board_reminder }}: the block renders there, exactly
        # once, and is not prepended on top.
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                customer, producer, permanence, offer_item, product = (
                    build_journey_to_send()
                )
                from unittest.mock import patch

                from openpyxl import Workbook

                from repanier import apps
                from repanier.email import email_order
                from tasks.models_task import LUT_PermanenceRole
                from tasks.models_task import PermanenceBoard

                task_user = User.objects.create_user(
                    username="task2@example.com", email="task2@example.com", password="x"
                )
                task_customer = Customer.objects.create(
                    user=task_user, short_basket_name="Tacheur2", may_order=True
                )
                role = LUT_PermanenceRole.objects.create(short_name_v2="2a. Vincent")
                PermanenceBoard.objects.create(
                    permanence=permanence, permanence_role=role, customer=task_customer
                )
                config = Configuration.objects.first()
                config.order_staff_mail_v2 = (
                    "Cher/Chère membre de l'équipe de préparation,<br>"
                    "{{ permanence_board_reminder }}<br>"
                    "{{ board_composition_and_description }}<br>"
                    "{{ signature }}"
                )
                config.save()

                with patch(
                    "repanier.email.email_order.generate_customer_xlsx",
                    lambda *a, **kw: (Workbook(), None),
                ):
                    email_order.email_order(permanence.id, everything=True)

                task_mails = [m for m in mail.outbox if m.to == [task_user.email]]
                self.assertEqual(len(task_mails), 1)
                html = (
                    task_mails[0].alternatives[0][0]
                    if task_mails[0].alternatives
                    else task_mails[0].body
                )
                self.assertEqual(html.count("#fff3cd"), 1)
                # Rendered at the placeholder, i.e. after the greeting and
                # not at the very top of the mail.
                self.assertGreater(html.find("#fff3cd"), html.find("équipe de préparation"))


class StaffMailDefaultTemplateTest(TestCase):
    def test_default_staff_mail_explains_where_to_find_the_list(self):
        # No attachment anymore: the default closing staff mail must say
        # where the preparation list lives (amber button / exports link),
        # not "en pièce jointe".
        config = Configuration.objects.create(group_name="Test", name="100")
        config.init_email()
        template = config.order_staff_mail_v2
        self.assertIn("{{ exports_link }}", template)
        self.assertIn("Accéder aux listes de préparation pour faire ma tâche", template)
        self.assertNotIn("pièce jointe vous trouverez", template.lower())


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
        self.assertNotIn("send_order_mail_to_board", flat)
