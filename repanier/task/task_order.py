import logging
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone
from repanier import apps
from repanier.const import SaleStatus
from repanier.email import email_offer
from repanier.email import email_order
from repanier.models import Permanence
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.invoice import ProducerInvoice
from repanier.models.offeritem import OfferItemReadOnly
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.tools import reorder_offer_items, debug_parameters
from repanier.tools import reorder_purchases

logger = logging.getLogger(__name__)


@transaction.atomic
def automatically_open():
    something_to_open = False
    for permanence in Permanence.objects.filter(
        status=SaleStatus.PLANNED, automatic_closing_date__isnull=False
    ):
        open_order(permanence.id)
        something_to_open = True
    return something_to_open


# @transaction.atomic
# Important : no @transaction.atomic because otherwise the "clock" in **permanence.get_html_status_display()**
# won't works on the admin screen. The clock is based on the permanence.status state.
def open_order(permanence_id, send_mail=True, mail_slot=None):
    # Be careful : use permanece_id, deliveries_id, ... and not objects
    # for the "thread" processing
    permanence = Permanence.objects.filter(id=permanence_id).first()
    if permanence is None:
        logger.warning("Cannot open missing permanence %s", permanence_id)
        return
    if permanence.status == SaleStatus.OPENED:
        logger.info("open_order: permanence %s already OPENED, skipping", permanence_id)
        return
    if permanence.status == SaleStatus.WAIT_FOR_OPEN:
        # Crash/restart recovery: offer/producers build below is idempotent.
        logger.warning(
            "open_order: resuming permanence %s already in WAIT_FOR_OPEN", permanence_id
        )
    else:
        try:
            permanence.set_status(
                old_status=SaleStatus.PLANNED, new_status=SaleStatus.WAIT_FOR_OPEN
            )
        except ValueError:
            # The admin view may already have set WAIT_FOR_OPEN synchronously
            # before starting this thread.
            permanence.refresh_from_db(fields=["status"])
            if permanence.status == SaleStatus.OPENED:
                return
            if permanence.status != SaleStatus.WAIT_FOR_OPEN:
                logger.info(
                    "Skipping duplicate or stale open-order task for permanence %s (status=%s)",
                    permanence_id,
                    permanence.status,
                )
                return

    try:
        _open_order_body(permanence, permanence_id, send_mail, mail_slot)
    except Exception:
        logger.exception("open_order failed for permanence %s", permanence_id)
        # Avoid an endless admin spinner: leave a recoverable state.
        Permanence.objects.filter(
            id=permanence_id, status=SaleStatus.WAIT_FOR_OPEN
        ).update(status=SaleStatus.PLANNED)
        raise


def _open_order_body(permanence, permanence_id, send_mail=True, mail_slot=None):

    # Create offer items which can be purchased depending on selection in the admin
    producers_in_this_permanence = Producer.objects.filter(
        permanence=permanence, is_active=True
    ).only("id")
    product_queryset = Product.objects.filter(
        producer__in=producers_in_this_permanence, is_into_offer=True
    )
    for product in product_queryset:
        product.get_or_create_offer_item(permanence)

    # Calculate the sort order of the order display screen
    reorder_offer_items(permanence.id)
    # Calculate the Purchase 'sum' for each customer
    permanence.calculate_order_amount()

    # 3 - Keep only producer with offer items which can be ordered
    permanence.producers.clear()
    producer_ids = list(
        OfferItemReadOnly.objects.filter(permanence_id=permanence.id, may_order=True)
        .values_list("producer_id", flat=True)
        .distinct()
    )
    for producer_id in producer_ids:
        permanence.producers.add(producer_id)

    for producer in permanence.producers.all():
        producer_invoice = ProducerInvoice.objects.filter(
            permanence_id=permanence.id, producer_id=producer.id
        )
        if not producer_invoice.exists():
            ProducerInvoice.objects.create(
                permanence_id=permanence.id,
                producer_id=producer.id,
                status=SaleStatus.WAIT_FOR_OPEN,
            )

    if mail_slot is not None:
        # Deferred opening mail: the admin view has already persisted the slot
        # synchronously; send_opening_mail_batch will send the mail at the slot.
        logger.info(
            "open_order permanence=%s: opening mail deferred to slot %s",
            permanence_id,
            mail_slot,
        )
    elif send_mail:
        email_offer.send_open_order(permanence_id)
    permanence.set_status(
        old_status=SaleStatus.WAIT_FOR_OPEN, new_status=SaleStatus.OPENED
    )
    # Reference timestamp of the last opening/reopening: members with a purchase
    # on this permanence updated after this moment already saw the current offer.
    Permanence.objects.filter(id=permanence_id).update(opened_on=timezone.now())


def back_to_scheduled(permanence):
    from repanier.models.invoice import CustomerInvoice

    permanence.refresh_from_db(fields=["status"])
    if permanence.status != SaleStatus.OPENED:
        logger.info(
            "back_to_scheduled: permanence %s not OPENED (status=%s), skipping",
            permanence.id,
            permanence.status,
        )
        return
    permanence.back_to_scheduled()
    permanence.set_status(old_status=SaleStatus.OPENED, new_status=SaleStatus.PLANNED)
    # The confirmed orders keep their confirmation, re-signed on the
    # basis of the current quantities.
    CustomerInvoice.re_sign_all_confirmations(permanence.id)


def automatically_closed():
    now = timezone.now()
    reminder_hours = apps.REPANIER_SETTINGS_REMINDER_HOURS_BEFORE_CLOSING
    something_done = False

    # Send reminders during the configured window before closing.
    if apps.REPANIER_SETTINGS_AUTOMATIC_CLOSING_TIME is not None and reminder_hours > 0:
        reminder_delta = timedelta(hours=reminder_hours)
        for permanence in Permanence.objects.filter(
            status=SaleStatus.OPENED,
            automatic_closing_date__isnull=False,
            reminder_sent_at__isnull=True,
        ):
            closing_dt = permanence.get_automatic_closing_datetime()
            if closing_dt is None:
                continue
            reminder_dt = closing_dt - reminder_delta
            if reminder_dt <= now < closing_dt:
                from repanier.email.email_reminder import send_closing_reminders

                with transaction.atomic():
                    locked = Permanence.objects.select_for_update().filter(
                        id=permanence.id,
                        status=SaleStatus.OPENED,
                        reminder_sent_at__isnull=True,
                    ).first()
                    if locked is None:
                        continue
                    closing_dt = locked.get_automatic_closing_datetime()
                    now_for_reminder = timezone.now()
                    if closing_dt is None or not (
                        closing_dt - reminder_delta <= now_for_reminder < closing_dt
                    ):
                        continue
                    if send_closing_reminders(locked):
                        Permanence.objects.filter(id=locked.id).update(
                            reminder_sent_at=timezone.now()
                        )
                        something_done = True

    for permanence in Permanence.objects.filter(
        status=SaleStatus.OPENED,
        automatic_closing_date__isnull=False,
    ):
        closing_dt = permanence.get_automatic_closing_datetime()
        if closing_dt is None or timezone.now() < closing_dt:
            continue

        if permanence.with_delivery_point:
            deliveries_id = list(
                DeliveryBoard.objects.filter(
                    permanence_id=permanence.id, status=SaleStatus.OPENED
                ).values_list("id", flat=True)
            )
        else:
            deliveries_id = ()

        close_order(
            permanence.id, everything=True, deliveries_id=deliveries_id, send_mail=True
        )
        something_done = True

    return something_done


@transaction.atomic
def resend(permanence_id):
    something_to_resend = False
    if permanence_id is not None:
        permanence = Permanence.objects.filter(
            id=permanence_id,
            status=SaleStatus.WAIT_FOR_SEND
        ).first()
    else:
        permanence = None
    if permanence:
        if permanence.with_delivery_point:
            deliveries_id = list(
                DeliveryBoard.objects.filter(
                    permanence_id=permanence.id, status=SaleStatus.WAIT_FOR_SEND
                ).values_list("id", flat=True)
            )
        else:
            deliveries_id = ()
        send_order(
            permanence, everything=True, deliveries_id=deliveries_id, send_mail=True
        )
        something_to_resend = True
    return something_to_resend


# Important : no @transaction.atomic because otherwise the "clock" in **permanence.get_html_status_display()**
# won't works on the admin screen. The clock is based on the permanence.status state.
@debug_parameters
def close_order(permanence_id, everything=True, deliveries_id=(), send_mail=True):
    # Be careful : use permanece_id, deliveries_id, ... and not objects
    # for the "thread" processing

    # No status filter here: the admin view may already have set
    # WAIT_FOR_CLOSED synchronously before starting this thread (the
    # ValueError guard below then lets the task proceed).
    permanence = Permanence.objects.filter(id=permanence_id).first()
    if permanence is None:
        return
    if permanence.status == SaleStatus.SEND:
        logger.info("close_order: permanence %s already SEND, skipping", permanence_id)
        return
    if permanence.with_delivery_point:
        if len(deliveries_id) == 0:
            # For recovery of an already-closed/waiting-send permanence we can
            # still resume sending without delivery ids.
            if permanence.status not in [
                SaleStatus.CLOSED,
                SaleStatus.WAIT_FOR_SEND,
                SaleStatus.SEND,
            ]:
                return
    # Garde-fou : a deferred opening mail still pending is cancelled when the
    # permanence is closed before the slot (the batch command skips it too).
    Permanence.objects.filter(
        id=permanence_id, opening_mail_slot__isnull=False
    ).update(opening_mail_slot=None)

    if permanence.status == SaleStatus.WAIT_FOR_SEND:
        logger.warning(
            "close_order: resuming permanence %s from WAIT_FOR_SEND (send only)",
            permanence_id,
        )
        send_order(permanence, everything, deliveries_id, send_mail)
        return
    if permanence.status == SaleStatus.CLOSED:
        logger.warning(
            "close_order: resuming permanence %s from CLOSED (mark WAIT_FOR_SEND then send)",
            permanence_id,
        )
        permanence.set_status(
            old_status=SaleStatus.CLOSED,
            new_status=SaleStatus.WAIT_FOR_SEND,
            everything=everything,
            deliveries_id=deliveries_id,
        )
        send_order(permanence, everything, deliveries_id, send_mail)
        return

    try:
        permanence.set_status(
            old_status=SaleStatus.OPENED,
            new_status=SaleStatus.WAIT_FOR_CLOSED,
            everything=everything,
            deliveries_id=deliveries_id,
        )
    except ValueError:
        # The admin view may already have set WAIT_FOR_CLOSED synchronously
        # before starting this thread.
        permanence.refresh_from_db(fields=["status"])
        if permanence.status in [SaleStatus.CLOSED, SaleStatus.WAIT_FOR_SEND, SaleStatus.SEND]:
            logger.warning(
                "close_order: permanence %s already progressed to %s, resuming",
                permanence_id,
                permanence.status,
            )
            close_order(permanence_id, everything, deliveries_id, send_mail)
            return
        if permanence.status != SaleStatus.WAIT_FOR_CLOSED:
            logger.info(
                "Skipping duplicate or stale close-order task for permanence %s (status=%s)",
                permanence_id,
                permanence.status,
            )
            return
        # WAIT_FOR_CLOSED can be either a normal admin-pre-set state (proceed)
        # or a crash/stuck state (ambiguous). No DB marker field: infer from
        # purchase state. set_status() aligned purchases to WAIT_FOR_CLOSED;
        # model.close_order() creates deposit/membership purchases with status
        # OPENED, so OPENED purchases under a WAIT_FOR_CLOSED permanence indicate
        # close_order() already produced closing side effects.
        from repanier.models.purchase import PurchaseWoReceiver

        has_open_status_purchases = PurchaseWoReceiver.objects.filter(
            permanence_id=permanence_id, status=SaleStatus.OPENED
        ).exists()
        if has_open_status_purchases:
            logger.warning(
                "close_order: permanence %s is WAIT_FOR_CLOSED with OPENED purchases (close_order likely completed); resuming status/send only",
                permanence_id,
            )
            permanence.set_status(
                old_status=SaleStatus.WAIT_FOR_CLOSED,
                new_status=SaleStatus.CLOSED,
                everything=everything,
                deliveries_id=deliveries_id,
            )
            permanence.set_status(
                old_status=SaleStatus.CLOSED,
                new_status=SaleStatus.WAIT_FOR_SEND,
                everything=everything,
                deliveries_id=deliveries_id,
            )
            send_order(permanence, everything, deliveries_id, send_mail)
            return
        logger.warning(
            "close_order: permanence %s is WAIT_FOR_CLOSED without OPENED purchase marker; rerunning close_order() (idempotent guards)",
            permanence_id,
        )
    permanence.close_order(
        everything=everything, deliveries_id=deliveries_id, send_mail=send_mail
    )
    permanence.set_status(
        old_status=SaleStatus.WAIT_FOR_CLOSED,
        new_status=SaleStatus.CLOSED,
        everything=everything,
        deliveries_id=deliveries_id,
    )
    permanence.set_status(
        old_status=SaleStatus.CLOSED,
        new_status=SaleStatus.WAIT_FOR_SEND,
        everything=everything,
        deliveries_id=deliveries_id,
    )
    send_order(permanence, everything, deliveries_id, send_mail)


def send_order(permanence: Permanence, everything: bool, deliveries_id: Any, send_mail: bool):
    permanence.refresh_from_db(fields=["status"])
    if permanence.status == SaleStatus.SEND:
        logger.info("send_order: permanence %s already SEND, skipping", permanence.id)
        return
    if permanence.status != SaleStatus.WAIT_FOR_SEND:
        logger.warning(
            "send_order: permanence %s has unexpected status %s (expected WAIT_FOR_SEND)",
            permanence.id,
            permanence.status,
        )
    permanence.send_to_producer()
    permanence.calculate_order_amount()
    reorder_purchases(permanence.id)

    if send_mail:
        email_order.email_order(
            permanence.id, everything=everything, deliveries_id=deliveries_id
        )
    try:
        permanence.set_status(
            old_status=SaleStatus.WAIT_FOR_SEND,
            new_status=SaleStatus.SEND,
            everything=everything,
            deliveries_id=deliveries_id,
        )
    except ValueError:
        permanence.refresh_from_db(fields=["status"])
        if permanence.status == SaleStatus.SEND:
            logger.info("send_order: permanence %s already moved to SEND", permanence.id)
            return
        raise
