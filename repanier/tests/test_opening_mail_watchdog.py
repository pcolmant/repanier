"""Tests of the check_opening_mails watchdog command."""
import datetime
from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from repanier.const import EmailNature, SaleStatus
from repanier.models.emaillog import EmailLog
from repanier.models.permanence import Permanence


class CheckOpeningMailsTest(TestCase):
    def _permanence(self, slot, status=SaleStatus.OPENED):
        return Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=status,
            opening_mail_slot=slot,
        )

    def test_an_overdue_slot_without_mail_raises_an_alert(self):
        slot = timezone.now() - timedelta(hours=2)
        self._permanence(slot)
        with self.assertLogs("repanier.mailwatch", level="ERROR") as captured:
            call_command("check_opening_mails")
        self.assertTrue(any("overdue" in message for message in captured.output))

    def test_an_overdue_slot_with_an_opening_mail_is_silent(self):
        slot = timezone.now() - timedelta(hours=2)
        permanence = self._permanence(slot)
        EmailLog.objects.create(
            permanence=permanence,
            nature=EmailNature.OPENING,
            recipient_email="member@example.com",
        )
        with self.assertNoLogs("repanier.mailwatch", level="ERROR"):
            call_command("check_opening_mails")

    def test_a_recent_slot_is_not_overdue(self):
        slot = timezone.now() - timedelta(minutes=10)
        self._permanence(slot)
        with self.assertNoLogs("repanier.mailwatch", level="ERROR"):
            call_command("check_opening_mails")

    def test_a_stuck_wait_for_open_thread_raises_an_alert(self):
        slot = timezone.now() - timedelta(hours=2)
        permanence = self._permanence(slot, status=SaleStatus.WAIT_FOR_OPEN)
        old = timezone.now() - timedelta(hours=1)
        Permanence.objects.filter(id=permanence.id).update(is_updated_on=old)
        with self.assertLogs("repanier.mailwatch", level="ERROR") as captured:
            call_command("check_opening_mails")
        self.assertTrue(any("stuck" in message for message in captured.output))
