import hashlib
import decimal
import uuid
from datetime import timedelta
from decimal import Decimal

from django.core import signing
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from repanier.const import (
    DECIMAL_ZERO,
    OrderUnit,
    PreparationOrigin,
    PreparationStatus,
    RoundUpTo,
    SaleStatus,
)
from repanier.models.preparation import (
    PermanencePreparationAccess,
    PreparationSyncEvent,
)
from repanier.models.permanence import Permanence
from repanier.models.purchase import Purchase


PREPARATION_TOKEN_SALT = "repanier.permanent.preparation"
DEFAULT_TOKEN_MAX_AGE = 60 * 60 * 24 * 7

PARCEL_NOT_IN_BL = "not_in_bl"
PARCEL_LOST_IN_TRANSIT = "lost_in_transit"


def parse_preparation_quantity(value):
    try:
        quantity = Decimal(str(value))
    except (decimal.InvalidOperation, KeyError, TypeError, ValueError):
        return None
    if not quantity.is_finite() or quantity < Decimal("0"):
        return None
    return quantity


def timestamps_in_older_order(candidate, latest):
    try:
        if timezone.is_naive(candidate):
            candidate = timezone.make_aware(
                candidate,
                timezone.get_current_timezone(),
            )
        if timezone.is_naive(latest):
            latest = timezone.make_aware(
                latest,
                timezone.get_current_timezone(),
            )
        return candidate < latest
    except (TypeError, ValueError, OverflowError):
        return False


def make_preparation_token(permanence_id):
    signer = signing.TimestampSigner(salt=PREPARATION_TOKEN_SALT)
    opaque = uuid.uuid4().hex
    signed = signer.sign(f"{permanence_id}:{opaque}")
    token_hash = hashlib.sha256(signed.encode("utf-8")).hexdigest()
    expires_at = timezone.now() + timedelta(seconds=DEFAULT_TOKEN_MAX_AGE)
    PermanencePreparationAccess.objects.update_or_create(
        permanence_id=permanence_id,
        defaults={
            "token_hash": token_hash,
            "expires_at": expires_at,
            "revoked_at": None,
        },
    )
    return signed


def revoke_preparation_access(permanence_id):
    PermanencePreparationAccess.objects.filter(
        permanence_id=permanence_id
    ).update(revoked_at=timezone.now())


def resolve_preparation_token(token, max_age=DEFAULT_TOKEN_MAX_AGE):
    signer = signing.TimestampSigner(salt=PREPARATION_TOKEN_SALT)
    try:
        raw = signer.unsign(token, max_age=max_age)
        permanence_str, _opaque = raw.split(":", 1)
        permanence_id = int(permanence_str)
    except (signing.BadSignature, signing.SignatureExpired, ValueError):
        return None

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    access = (
        PermanencePreparationAccess.objects.select_related("permanence")
        .filter(permanence_id=permanence_id, token_hash=token_hash)
        .first()
    )
    if access is None or not access.is_valid():
        return None
    if not access.permanence.preparation_enabled:
        return None
    if access.permanence.status not in (
        SaleStatus.SEND,
        SaleStatus.WAIT_FOR_INVOICED,
        SaleStatus.INVOICED,
    ):
        return None
    return access.permanence


SYNC_OPERATIONS = {
    "prepare",
    "receive",
    "hand_to_group",
    "validate",
    "substitute",
    "express_request",
    "deposit_return",
    "parcel_disposition",
}


def _result(event, **extra):
    return {"status": event.status, "uuid": str(event.uuid), **extra}


def _reject(event, reason, include_purchase=False):
    event.status = PreparationSyncEvent.STATUS_REJECTED
    event.conflict_reason = reason
    update_fields = ["purchase", "status", "conflict_reason"] if include_purchase else ["status", "conflict_reason"]
    event.save(update_fields=update_fields)
    return _result(event, reason=event.conflict_reason)


def _conflict(event, reason, include_purchase=False):
    event.status = PreparationSyncEvent.STATUS_CONFLICT
    event.conflict_reason = reason
    update_fields = ["purchase", "status", "conflict_reason"] if include_purchase else ["status", "conflict_reason"]
    event.save(update_fields=update_fields)
    return _result(event, reason=event.conflict_reason)


def _idempotent(existing):
    return {
        "status": existing.status,
        "reason": existing.conflict_reason,
        "uuid": str(existing.uuid),
        "idempotent": True,
    }


def _find_existing(permanence, event_uuid):
    return PreparationSyncEvent.objects.select_for_update().filter(
        permanence=permanence,
        uuid=event_uuid,
    ).first()


def _parse_event_uuid(event_payload):
    try:
        return uuid.UUID(str(event_payload["uuid"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _parse_client_timestamp(event_payload, permanence, event_uuid, operation):
    """Return the parsed timestamp, or an already-returned rejection dict."""
    try:
        client_timestamp = event_payload["client_timestamp"]
    except KeyError:
        return timezone.now()
    if isinstance(client_timestamp, str):
        parsed_timestamp = parse_datetime(client_timestamp)
        if parsed_timestamp is None:
            event = PreparationSyncEvent(
                permanence=permanence,
                uuid=event_uuid,
                client_timestamp=timezone.now(),
                operation=operation,
                payload=event_payload,
                status=PreparationSyncEvent.STATUS_REJECTED,
                conflict_reason="invalid_client_timestamp",
            )
            try:
                event.save()
            except IntegrityError:
                existing = _find_existing(permanence, event_uuid)
                if existing is not None:
                    return _idempotent(existing)
                raise
            return _result(event, reason=event.conflict_reason)
        return parsed_timestamp
    return client_timestamp


def _create_event(permanence, event_uuid, client_timestamp, operation, event_payload):
    """Create the CREATED event; on IntegrityError return the idempotent result."""
    try:
        return PreparationSyncEvent.objects.create(
            permanence=permanence,
            uuid=event_uuid,
            client_timestamp=client_timestamp,
            operation=operation,
            payload=event_payload,
            status=PreparationSyncEvent.STATUS_CREATED,
        ), None
    except IntegrityError:
        existing = _find_existing(permanence, event_uuid)
        if existing is not None:
            return None, _idempotent(existing)
        raise


def _apply_express_request(permanence, event, event_payload):
    from repanier.models.offeritem import OfferItem
    from repanier.models.customer import Customer
    from repanier.models.invoice import (
        CustomerInvoice,
        ProducerInvoice,
        CustomerProducerInvoice,
    )

    quantity = parse_preparation_quantity(event_payload.get("quantity"))
    if quantity is None:
        return _reject(event, "invalid_quantity")
    offer_item = OfferItem.objects.select_for_update().filter(
        id=event_payload.get("offer_item_id"),
        permanence_id=permanence.id,
    ).first()
    customer = Customer.objects.filter(id=event_payload.get("customer_id")).first()
    if offer_item is None or customer is None:
        return _reject(event, "express_target_not_found")

    existing = Purchase.objects.filter(
        permanence=permanence,
        offer_item=offer_item,
        customer=customer,
        is_box_content=False,
    ).first()
    if existing is not None:
        return _conflict(event, "express_purchase_already_exists")

    customer_invoice = CustomerInvoice.get_or_create_invoice(
        permanence_id=permanence.id,
        customer_id=customer.id,
        status=permanence.status,
    )
    producer_invoice = ProducerInvoice.get_or_create_invoice(
        permanence_id=permanence.id,
        producer_id=offer_item.producer_id,
        status=permanence.status,
    )
    customer_producer_invoice = CustomerProducerInvoice.get_or_create_invoice(
        permanence_id=permanence.id,
        customer_id=customer.id,
        producer_id=offer_item.producer_id,
    )
    purchase = Purchase.objects.create(
        permanence=permanence,
        offer_item=offer_item,
        producer=offer_item.producer,
        customer=customer,
        customer_invoice=customer_invoice,
        producer_invoice=producer_invoice,
        customer_producer_invoice=customer_producer_invoice,
        status=permanence.status,
        quantity_ordered=Decimal("0"),
        quantity_prepared=quantity,
        quantity_received=quantity,
        preparation_status=PreparationStatus.PREPARED,
        origin=PreparationOrigin.EXPRESS_REQUEST,
    )
    event.purchase = purchase
    event.status = PreparationSyncEvent.STATUS_APPLIED
    event.save(update_fields=["purchase", "status"])
    return _result(event, purchase_id=purchase.id)


def _apply_deposit_return(permanence, event, event_payload):
    from repanier.models.customer import Customer
    from repanier.models.invoice import (
        CustomerInvoice,
        CustomerProducerInvoice,
        ProducerInvoice,
    )
    from repanier.models.offeritem import OfferItem
    from repanier.models.product import Product
    from repanier.models.purchase import Purchase

    customer_id = event_payload.get("customer_id")
    product_id = event_payload.get("product_id")
    if not customer_id or not product_id:
        return _reject(event, "missing_reference")

    quantity = parse_preparation_quantity(event_payload.get("quantity"))
    if quantity is None:
        return _reject(event, "invalid_quantity")
    quantity = quantity.quantize(RoundUpTo.FOUR_DECIMALS)

    customer = (
        Customer.objects.filter(id=customer_id, is_active=True, may_order=True)
        .only("id")
        .first()
    )
    if customer is None:
        return _reject(event, "unknown_customer")

    product = (
        Product.objects.select_for_update()
        .filter(
            id=product_id,
            is_active=True,
            order_unit=OrderUnit.DEPOSIT,
            producer__is_active=True,
        )
        .select_related("producer")
        .first()
    )
    if product is None:
        return _reject(event, "unknown_deposit_product")

    if not permanence.producers.filter(pk=product.producer_id).exists():
        permanence.producers.add(product.producer_id)

    offer_item = OfferItem.objects.filter(
        permanence_id=permanence.id, product_id=product.id
    ).first()
    if offer_item is None:
        offer_item = product.get_or_create_offer_item(permanence)

    customer_invoice = CustomerInvoice.get_or_create_invoice(
        permanence_id=permanence.id,
        customer_id=customer.id,
        status=permanence.status,
    )
    producer_invoice = ProducerInvoice.get_or_create_invoice(
        permanence_id=permanence.id,
        producer_id=offer_item.producer_id,
        status=permanence.status,
    )
    customer_producer_invoice = CustomerProducerInvoice.get_or_create_invoice(
        permanence_id=permanence.id,
        customer_id=customer.id,
        producer_id=offer_item.producer_id,
    )

    purchase = Purchase.objects.select_for_update().filter(
        permanence_id=permanence.id,
        offer_item_id=offer_item.id,
        customer_id=customer.id,
        is_box_content=False,
    ).first()
    if purchase is None:
        purchase = Purchase.objects.create(
            permanence_id=permanence.id,
            offer_item_id=offer_item.id,
            producer_id=offer_item.producer_id,
            customer_id=customer.id,
            customer_invoice_id=customer_invoice.id,
            producer_invoice_id=producer_invoice.id,
            customer_producer_invoice_id=customer_producer_invoice.id,
            status=permanence.status,
            quantity_ordered=DECIMAL_ZERO,
            quantity_invoiced=quantity,
            quantity_prepared=quantity,
            quantity_received=quantity,
        )
    else:
        purchase.customer_invoice = customer_invoice
        purchase.producer_invoice = producer_invoice
        purchase.customer_producer_invoice = customer_producer_invoice
        purchase.quantity_invoiced = quantity
        purchase.quantity_prepared = quantity
        purchase.quantity_received = quantity
        purchase.save()

    permanence.calculate_order_amount()
    event.purchase = purchase
    event.status = PreparationSyncEvent.STATUS_APPLIED
    event.save(update_fields=["purchase", "status"])
    return _result(event, purchase_id=purchase.id)


def _apply_parcel_disposition(permanence, event, event_payload):
    disposition = event_payload.get("disposition")
    if disposition not in {PARCEL_NOT_IN_BL, PARCEL_LOST_IN_TRANSIT}:
        return _reject(event, "invalid_parcel_disposition")
    purchase = (
        Purchase.objects.select_for_update()
        .filter(id=event_payload.get("purchase_id"), permanence_id=permanence.id)
        .first()
    )
    if purchase is None:
        return _reject(event, "purchase_not_in_permanence")
    event.purchase = purchase
    event.status = PreparationSyncEvent.STATUS_APPLIED
    event.save(update_fields=["purchase", "status"])
    return _result(event, purchase_id=purchase.id, disposition=disposition)


def _apply_substitute(permanence, event, purchase, event_payload):
    from repanier.models.offeritem import OfferItem

    target_offer_item = OfferItem.objects.select_for_update().filter(
        id=event_payload.get("target_offer_item_id"),
        permanence_id=permanence.id,
    ).first()
    if target_offer_item is None:
        return _reject(event, "substitution_target_not_found", include_purchase=True)

    target_purchase = Purchase.objects.select_for_update().filter(
        permanence=permanence,
        customer=purchase.customer,
        offer_item=target_offer_item,
        is_box_content=False,
    ).first()

    quantity = parse_preparation_quantity(event_payload.get("quantity"))
    if quantity is None:
        return _reject(event, "invalid_quantity", include_purchase=True)

    purchase.quantity_prepared = Decimal("0")
    purchase.quantity_received = Decimal("0")
    purchase.preparation_status = PreparationStatus.VALIDATED
    purchase.save(
        update_fields=[
            "quantity_prepared",
            "quantity_received",
            "preparation_status",
        ]
    )

    if target_purchase is None:
        target_purchase = Purchase.objects.create(
            permanence=permanence,
            offer_item=target_offer_item,
            producer=target_offer_item.producer,
            customer=purchase.customer,
            customer_invoice=purchase.customer_invoice,
            producer_invoice=purchase.producer_invoice,
            customer_producer_invoice=purchase.customer_producer_invoice,
            status=permanence.status,
            quantity_ordered=purchase.quantity_ordered,
            quantity_prepared=quantity,
            quantity_received=quantity,
            preparation_status=PreparationStatus.PREPARED,
            origin=PreparationOrigin.SUBSTITUTION,
            substitution_source=purchase,
        )
    else:
        target_purchase.quantity_prepared = target_purchase.quantity_prepared + quantity
        target_purchase.quantity_received = target_purchase.quantity_received + quantity
        target_purchase.preparation_status = PreparationStatus.PREPARED
        target_purchase.origin = PreparationOrigin.SUBSTITUTION
        target_purchase.substitution_source = purchase
        target_purchase.save(
            update_fields=[
                "quantity_prepared",
                "quantity_received",
                "preparation_status",
                "origin",
                "substitution_source",
            ]
        )

    event.status = PreparationSyncEvent.STATUS_APPLIED
    event.save(update_fields=["purchase", "status"])
    return _result(event, source_purchase_id=purchase.id, target_purchase_id=target_purchase.id)


def _apply_purchase_operation(permanence, event, purchase, event_payload, client_timestamp, operation, validated_by):
    latest_applied = (
        PreparationSyncEvent.objects.filter(
            permanence=permanence,
            purchase=purchase,
            status=PreparationSyncEvent.STATUS_APPLIED,
        )
        .order_by("-client_timestamp", "-server_timestamp")
        .first()
    )
    if latest_applied is not None:
        try:
            if timestamps_in_older_order(client_timestamp, latest_applied.client_timestamp):
                return _conflict(event, "obsolete_event", include_purchase=True)
        except TypeError:
            pass

    try:
        if operation == "prepare":
            quantity = parse_preparation_quantity(event_payload.get("quantity"))
            if quantity is None:
                raise ValueError
            purchase.quantity_prepared = quantity
            purchase.preparation_status = PreparationStatus.PREPARED
        elif operation == "receive":
            quantity = parse_preparation_quantity(event_payload.get("quantity"))
            if quantity is None:
                raise ValueError
            purchase.quantity_received = quantity
        elif operation == "hand_to_group":
            purchase.preparation_status = PreparationStatus.HANDED_TO_GROUP
        elif operation == "validate":
            purchase.preparation_status = PreparationStatus.VALIDATED
            quantity = parse_preparation_quantity(
                event_payload.get("quantity", purchase.quantity_prepared)
            )
            if quantity is None:
                raise ValueError
            purchase.quantity_received = quantity
    except (KeyError, ValueError, decimal.InvalidOperation):
        return _reject(event, "invalid_quantity")

    purchase.save(
        update_fields=[
            "quantity_prepared",
            "quantity_received",
            "preparation_status",
        ]
    )
    event.status = PreparationSyncEvent.STATUS_APPLIED
    update_fields = ["purchase", "status"]
    if operation == "validate":
        event.validated_by = validated_by
        event.validated_at = timezone.now()
        update_fields.extend(["validated_by", "validated_at"])
    event.save(update_fields=update_fields)
    return _result(event, purchase_id=purchase.id)


@transaction.atomic
def apply_preparation_sync(permanence, event_payload, validated_by=None):
    permanence = (
        Permanence.objects.select_for_update()
        .filter(pk=permanence.pk)
        .first()
        or permanence
    )
    event_uuid = _parse_event_uuid(event_payload)
    if event_uuid is None:
        return {
            "status": PreparationSyncEvent.STATUS_REJECTED,
            "reason": "invalid_uuid",
        }

    existing = _find_existing(permanence, event_uuid)
    if existing is not None:
        return _idempotent(existing)

    operation = str(event_payload.get("operation", "")).strip()
    purchase_id = event_payload.get("purchase_id")
    client_timestamp = _parse_client_timestamp(event_payload, permanence, event_uuid, operation)
    if isinstance(client_timestamp, dict):
        # invalid timestamp: the rejection result was already returned
        return client_timestamp

    event, idempotent = _create_event(permanence, event_uuid, client_timestamp, operation, event_payload)
    if event is None:
        return idempotent

    if operation not in SYNC_OPERATIONS:
        return _reject(event, "unknown_operation")

    if permanence.status != SaleStatus.SEND:
        # Offline queues may sync late: once the permanence left the closing
        # state, nothing may be created or changed in the accounting books.
        return _reject(event, "permanence_closed")

    if operation == "express_request":
        return _apply_express_request(permanence, event, event_payload)

    if operation == "deposit_return":
        return _apply_deposit_return(permanence, event, event_payload)

    if operation == "parcel_disposition":
        return _apply_parcel_disposition(permanence, event, event_payload)

    purchase = (
        Purchase.objects.select_for_update()
        .filter(id=purchase_id, permanence_id=permanence.id)
        .first()
    )
    if purchase is None:
        return _reject(event, "purchase_not_in_permanence")

    event.purchase = purchase

    if operation == "substitute":
        return _apply_substitute(permanence, event, purchase, event_payload)

    return _apply_purchase_operation(
        permanence, event, purchase, event_payload, client_timestamp, operation, validated_by
    )
