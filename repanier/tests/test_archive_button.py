"""Regression tests for the archive button.

Rule: the archive button is offered on "Historique des offres" (SEND)
and "Offres en préparation" (CLOSED and SEND) for every accounting mode
EXCEPT INTERNAL_BANK, where the bank flow owns the permanence lifecycle
(the button used to disappear for every mode managing accounting after
commit 4b79bd36, then to be offered for every mode including
INTERNAL_BANK).
"""
import datetime
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.accounting_policy import AccountingPolicy
from repanier.admin.permanence_done import PermanenceDoneAdmin
from repanier.admin.permanence_in_preparation import PermanenceInPreparationAdmin
from repanier.const import AccountingMode, SaleStatus
from repanier.models.configuration import Configuration
from repanier.models.permanence import Permanence

# Modes for which archiving is allowed: everything except INTERNAL_BANK.
ARCHIVABLE_MODES = (AccountingMode.PRODUCER_SELLER, AccountingMode.SIMPLE_ORDERS)


def accounting_mode(mode):
    return patch.object(AccountingPolicy, "accounting_mode", return_value=mode)


class ArchiveModelTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(group_name="Test", name="100")

    def _permanence(self, status):
        return Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 13), status=status
        )

    def test_archive_from_send_and_closed_for_non_internal_bank_modes(self):
        for mode in ARCHIVABLE_MODES:
            for status in (SaleStatus.SEND, SaleStatus.CLOSED):
                permanence = self._permanence(status)
                with accounting_mode(mode):
                    permanence.archive()
                permanence.refresh_from_db()
                self.assertEqual(
                    permanence.status,
                    SaleStatus.ARCHIVED,
                    f"archive() did nothing at {status} with mode {mode}",
                )

    def test_archive_is_a_no_op_for_internal_bank(self):
        for status in (SaleStatus.SEND, SaleStatus.CLOSED):
            permanence = self._permanence(status)
            with accounting_mode(AccountingMode.INTERNAL_BANK):
                permanence.archive()
            permanence.refresh_from_db()
            self.assertEqual(permanence.status, status)

    def test_archive_from_planned_is_a_no_op(self):
        permanence = self._permanence(SaleStatus.PLANNED)
        with accounting_mode(AccountingMode.SIMPLE_ORDERS):
            permanence.archive()
        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.PLANNED)


class ArchiveRowActionsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(group_name="Test", name="100")

    def _permanence(self, status):
        return Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 13), status=status
        )

    def test_done_admin_archive_button_at_send_depends_on_the_mode(self):
        done_admin = PermanenceDoneAdmin(Permanence, admin.site)
        permanence = self._permanence(SaleStatus.SEND)
        archive_url = reverse("admin:permanence-archive", args=[permanence.pk])
        for mode in ARCHIVABLE_MODES:
            with accounting_mode(mode), patch.object(
                AccountingPolicy, "use_mobile_preparation", return_value=False
            ):
                html = str(done_admin.get_row_actions(permanence))
            self.assertIn(archive_url, html, f"archive button missing with {mode}")
        with accounting_mode(AccountingMode.INTERNAL_BANK), patch.object(
            AccountingPolicy, "use_mobile_preparation", return_value=False
        ):
            html = str(done_admin.get_row_actions(permanence))
        self.assertNotIn(
            archive_url, html, "archive button must be hidden with INTERNAL_BANK"
        )

    def test_preparation_admin_archive_button_at_closed_and_send(self):
        prep_admin = PermanenceInPreparationAdmin(Permanence, admin.site)
        for status in (SaleStatus.CLOSED, SaleStatus.SEND):
            permanence = self._permanence(status)
            archive_url = reverse("admin:permanence-archive", args=[permanence.pk])
            for mode in ARCHIVABLE_MODES:
                with accounting_mode(mode):
                    html = str(prep_admin.get_row_actions(permanence))
                self.assertIn(
                    archive_url, html, f"archive button missing at {status} with {mode}"
                )
            with accounting_mode(AccountingMode.INTERNAL_BANK):
                html = str(prep_admin.get_row_actions(permanence))
            self.assertNotIn(
                archive_url,
                html,
                f"archive button must be hidden at {status} with INTERNAL_BANK",
            )


# SECURE_SSL_REDIRECT falls back to True (CI ini): the test client would
# get a 301 to https instead of the view's response.
@override_settings(SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class ArchiveViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(group_name="Test", name="100")
        cls.admin = User.objects.create_superuser(
            username="admin@example.com", email="admin@example.com", password="x"
        )

    def _permanence(self, status):
        return Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 13), status=status
        )

    def test_archive_view_archives_at_send_and_closed_for_non_internal_bank(self):
        self.client.force_login(self.admin)
        for mode in ARCHIVABLE_MODES:
            for status in (SaleStatus.SEND, SaleStatus.CLOSED):
                permanence = self._permanence(status)
                url = reverse("admin:permanence-archive", args=[permanence.pk])
                with accounting_mode(mode):
                    response = self.client.get(url)
                    self.assertEqual(
                        response.status_code, 200, f"GET refused at {status} with {mode}"
                    )
                    response = self.client.post(url, {"apply": "1"})
                self.assertEqual(response.status_code, 302)
                permanence.refresh_from_db()
                self.assertEqual(
                    permanence.status,
                    SaleStatus.ARCHIVED,
                    f"POST did not archive at {status} with {mode}",
                )

    def test_archive_view_is_forbidden_for_internal_bank(self):
        self.client.force_login(self.admin)
        for status in (SaleStatus.SEND, SaleStatus.CLOSED):
            permanence = self._permanence(status)
            url = reverse("admin:permanence-archive", args=[permanence.pk])
            with accounting_mode(AccountingMode.INTERNAL_BANK):
                response = self.client.get(url)
                self.assertEqual(
                    response.status_code, 403, f"GET must be refused at {status}"
                )
                response = self.client.post(url, {"apply": "1"})
            self.assertEqual(response.status_code, 403)
            permanence.refresh_from_db()
            self.assertEqual(permanence.status, status)
