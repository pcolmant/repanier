import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from repanier.const import EmailNature, SaleStatus
from repanier.models.emaillog import EmailLog
from repanier.models.permanence import Permanence

logger = logging.getLogger("repanier.mailwatch")

OVERDUE_MINUTES = 60
STUCK_MINUTES = 15


class Command(BaseCommand):
    help = (
        "Watchdog for the deferred opening mails: alert ADMINS (throttled "
        "mail, at most 1/hour - logger repanier.mailwatch) when a slot is "
        "overdue by more than %d min without an OPENING EmailLog, i.e. "
        "when the send_opening_mail_batch cron is not running. Also "
        "reports open/close threads stuck in WAIT_FOR_* for more than "
        "%d min. Read-only: it never sends mails nor clears slots."
        % (OVERDUE_MINUTES, STUCK_MINUTES)
    )

    def handle(self, *args, **options):
        now = timezone.now()
        threshold = now - timedelta(minutes=OVERDUE_MINUTES)
        problems = []
        for permanence in Permanence.objects.filter(
            opening_mail_slot__isnull=False, opening_mail_slot__lte=threshold
        ).order_by("opening_mail_slot"):
            already_sent = EmailLog.objects.filter(
                permanence_id=permanence.id, nature=EmailNature.OPENING
            ).exists()
            if not already_sent:
                problems.append(
                    "permanence id=%s status=%s slot=%s"
                    % (
                        permanence.id,
                        permanence.status,
                        permanence.opening_mail_slot,
                    )
                )
        if problems:
            logger.error(
                "Deferred opening mail(s) overdue >%d min without send - "
                "is the send_opening_mail_batch cron running? %s",
                OVERDUE_MINUTES,
                "; ".join(problems),
            )
        stuck_threshold = now - timedelta(minutes=STUCK_MINUTES)
        stuck = Permanence.objects.filter(
            status__in=(SaleStatus.WAIT_FOR_OPEN, SaleStatus.WAIT_FOR_CLOSED),
            is_updated_on__lt=stuck_threshold,
        ).count()
        if stuck:
            logger.error(
                "%d open/close thread(s) stuck in WAIT_FOR_* for more "
                "than %d min",
                stuck,
                STUCK_MINUTES,
            )
        self.stdout.write(
            "check_opening_mails: %d overdue mail(s), %d stuck thread(s)"
            % (len(problems), stuck)
        )
