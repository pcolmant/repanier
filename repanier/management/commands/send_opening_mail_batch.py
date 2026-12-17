import logging
from collections import defaultdict
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from repanier.const import EmailNature, SaleStatus
from repanier.email import email_offer
from repanier.models.emaillog import EmailLog
from repanier.models.permanence import Permanence

logger = logging.getLogger(__name__)

STUCK_MINUTES = 15


class Command(BaseCommand):
    help = (
        "Send the deferred opening mails whose 8h/17h slot (Europe/Brussels) has "
        "been reached. Permanences sharing the same slot are merged into a single "
        "mail per member (one block per permanence). Idempotent and crash-safe: "
        "the slot is cleared only after a successful send, an already-sent mail "
        "(EmailLog OPENING) is never sent twice, and a permanence closed before "
        "its slot gets no mail. "
        "With --recover-stuck, also re-queues open/close threads stuck in "
        "WAIT_FOR_* for more than 15 minutes (e.g. after a crash/reload)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--recover-stuck",
            action="store_true",
            help="Re-queue open/close threads stuck in WAIT_FOR_OPEN/WAIT_FOR_CLOSED "
            "for more than %d minutes." % STUCK_MINUTES,
        )

    def handle(self, *args, **options):
        sent, groups, already_sent, skipped_closed = send_due_opening_mails()
        self.stdout.write(
            "Opening mails sent: %d permanence(s) in %d merged mail group(s), "
            "already sent (dedup): %d, skipped (closed before slot): %d"
            % (sent, groups, already_sent, skipped_closed)
        )

        if options["recover_stuck"]:
            requeued = _recover_stuck(timezone.now())
            self.stdout.write("Stuck WAIT_FOR_* jobs re-queued: %d" % requeued)


def send_due_opening_mails(force=False):
    """Send the pending opening mails and return
    (sent, merged_groups, already_sent, skipped_closed).

    With force=False (default), only the slots already reached are sent.
    With force=True, every OPENED permanence with a pending slot is sent
    now, whatever the slot time (development/testing helper)."""
    now = timezone.now()
    sent = skipped_closed = already_sent = 0
    due_by_slot = defaultdict(list)
    qs = Permanence.objects.filter(opening_mail_slot__isnull=False)
    if not force:
        qs = qs.filter(opening_mail_slot__lte=now)
    for permanence in qs.order_by("opening_mail_slot", "id"):
        if permanence.status == SaleStatus.WAIT_FOR_OPEN:
            # The open thread may still be running: retry on the next run.
            continue
        if permanence.status != SaleStatus.OPENED:
            # Garde-fou: closed (or beyond) before the slot -> no mail.
            Permanence.objects.filter(id=permanence.id).update(
                opening_mail_slot=None
            )
            skipped_closed += 1
            continue
        if EmailLog.objects.filter(
            permanence_id=permanence.id, nature=EmailNature.OPENING
        ).exists():
            # Crash between send and slot clearing: never send twice.
            Permanence.objects.filter(id=permanence.id).update(
                opening_mail_slot=None
            )
            already_sent += 1
            continue
        due_by_slot[permanence.opening_mail_slot].append(permanence)
    for slot, permanences in due_by_slot.items():
        permanence_ids = [p.id for p in permanences]
        try:
            email_offer.send_open_orders(permanence_ids)
        except Exception as error_str:
            # The slots are kept: the next run retries these permanences.
            logger.exception(
                "send_opening_mail_batch failed for slot=%s permanences=%s: %s",
                slot,
                permanence_ids,
                error_str,
            )
            continue
        Permanence.objects.filter(id__in=permanence_ids).update(
            opening_mail_slot=None
        )
        sent += len(permanence_ids)
    return sent, len(due_by_slot), already_sent, skipped_closed


def _recover_stuck(now):
    from repanier.admin.background import start_background_task
    from repanier.task.task_order import close_order, open_order

    threshold = now - timedelta(minutes=STUCK_MINUTES)
    requeued = 0
    for permanence in Permanence.objects.filter(
        status=SaleStatus.WAIT_FOR_OPEN, is_updated_on__lt=threshold
    ):
        # If a deferred mail slot is set, do not send now: the batch will.
        start_background_task(
            f"open-order-{permanence.id}",
            open_order,
            permanence.id,
            permanence.opening_mail_slot is None,
            None,
        )
        requeued += 1
    for permanence in Permanence.objects.filter(
        status=SaleStatus.WAIT_FOR_CLOSED, is_updated_on__lt=threshold
    ):
        start_background_task(
            f"close-order-{permanence.id}", close_order, permanence.id
        )
        requeued += 1
    return requeued
