"""Merge a source permanence into a target permanence.

Used to reconcile several offers / deliveries into one preparation
permanence before effective preparation. The merge is a plain quantity
cumulation: for the same product the quantities are added, and for
products only present in the source the offer item is moved to the
target.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from django.utils.translation import gettext as _

from repanier.const import DECIMAL_ZERO, EMPTY_STRING, SaleStatus
from repanier.fields.RepanierMoneyField import RepanierMoney

ALLOWED_MERGE_TARGET_STATUSES = {
    SaleStatus.PLANNED,
    SaleStatus.CLOSED,
    SaleStatus.SEND,
}
ALLOWED_MERGE_SOURCE_STATUSES = {
    SaleStatus.PLANNED,
    SaleStatus.OPENED,
    SaleStatus.CLOSED,
    SaleStatus.SEND,
}
# Backward compatibility
ALLOWED_MERGE_STATUSES = ALLOWED_MERGE_SOURCE_STATUSES


class PermanenceMergeError(ValueError):
    pass


@dataclass
class PermanenceMergeResult:
    target_id: int
    source_id: int
    moved_offer_items: int = 0
    merged_offer_items: int = 0
    moved_purchases: int = 0
    merged_purchases: int = 0


def _money(value):
    if value is None:
        return DECIMAL_ZERO
    if isinstance(value, RepanierMoney):
        return value.amount
    return value


def _assert_merge_allowed(target, source):
    if target.id == source.id:
        raise PermanenceMergeError(_("The target and source permanences must be different."))
    if target.status not in ALLOWED_MERGE_TARGET_STATUSES:
        raise PermanenceMergeError(
            _("The target permanence must be scheduled, closed or sent to producers.")
        )
    if source.status not in ALLOWED_MERGE_SOURCE_STATUSES:
        raise PermanenceMergeError(
            _("The source permanence must be scheduled, open, closed or sent to producers.")
        )
    for permanence, label in ((target, _("target")), (source, _("source"))):
        if permanence.status in {SaleStatus.INVOICED, SaleStatus.ARCHIVED}:
            raise PermanenceMergeError(
                _("The %(label)s permanence is already invoiced or archived.")
                % {"label": label}
            )
        if permanence.master_permanence_id is not None:
            raise PermanenceMergeError(
                _("The %(label)s permanence is part of a split payment chain. Merge is blocked.")
                % {"label": label}
            )
        if permanence.child_permanence.exists():
            raise PermanenceMergeError(
                _("The %(label)s permanence has child permanences from a split. Merge is blocked.")
                % {"label": label}
            )
    if target.with_delivery_point != source.with_delivery_point:
        raise PermanenceMergeError(
            _("Both permanences must use the same delivery mode.")
        )
    if target.status != source.status:
        raise PermanenceMergeError(
            _("Both permanences must have the same status before merging.")
        )


def _map_delivery_boards(target, source):
    from repanier.models.deliveryboard import DeliveryBoard

    target_boards = {
        board.delivery_point_id: board
        for board in DeliveryBoard.objects.filter(permanence_id=target.id)
    }
    source_boards = list(DeliveryBoard.objects.filter(permanence_id=source.id))
    mapping = {}
    for source_board in source_boards:
        target_board = target_boards.get(source_board.delivery_point_id)
        if target_board is None:
            target_board = DeliveryBoard.objects.create(
                permanence_id=target.id,
                delivery_point_id=source_board.delivery_point_id,
                delivery_comment_v2=source_board.delivery_comment_v2,
                status=target.status,
            )
            target_boards[source_board.delivery_point_id] = target_board
        mapping[source_board.id] = target_board.id
    return mapping


def _check_customer_delivery_conflicts(target, source, delivery_mapping):
    from repanier.models.invoice import CustomerInvoice

    if not target.with_delivery_point:
        return
    target_deliveries = {
        inv.customer_id: inv.delivery_id
        for inv in CustomerInvoice.objects.filter(permanence_id=target.id)
        .exclude(delivery_id__isnull=True)
        .only("customer_id", "delivery_id")
    }
    for source_inv in CustomerInvoice.objects.filter(permanence_id=source.id).only(
        "customer_id", "delivery_id"
    ):
        if source_inv.delivery_id is None:
            continue
        mapped_delivery_id = delivery_mapping.get(source_inv.delivery_id)
        target_delivery_id = target_deliveries.get(source_inv.customer_id)
        if (
            target_delivery_id is not None
            and mapped_delivery_id is not None
            and target_delivery_id != mapped_delivery_id
        ):
            raise PermanenceMergeError(
                _(
                    "A customer has a different delivery point in the source and target permanences. Merge is blocked."
                )
            )


def _offer_item_compatible(target_oi, source_oi):
    checks = [
        target_oi.producer_id == source_oi.producer_id,
        target_oi.product_id == source_oi.product_id,
        target_oi.order_unit == source_oi.order_unit,
        _money(target_oi.producer_unit_price) == _money(source_oi.producer_unit_price),
        _money(target_oi.customer_unit_price) == _money(source_oi.customer_unit_price),
        _money(target_oi.unit_deposit) == _money(source_oi.unit_deposit),
        target_oi.vat_level == source_oi.vat_level,
        bool(getattr(target_oi, "is_resale_price_fixed", False))
        == bool(getattr(source_oi, "is_resale_price_fixed", False)),
    ]
    return all(checks)


def _get_or_create_target_customer_invoice(target, source_invoice, delivery_mapping):
    from repanier.models.invoice import CustomerInvoice

    target_invoice = CustomerInvoice.objects.filter(
        permanence_id=target.id, customer_id=source_invoice.customer_id
    ).first()
    mapped_delivery_id = None
    if source_invoice.delivery_id is not None:
        mapped_delivery_id = delivery_mapping.get(source_invoice.delivery_id)
    if target_invoice is not None and (
        target_invoice.customer_charged_id != source_invoice.customer_charged_id
    ):
        raise PermanenceMergeError(
            _("A customer is charged differently in the source and target permanences. Merge is blocked.")
        )
    if target_invoice is None:
        target_invoice = CustomerInvoice.objects.create(
            permanence_id=target.id,
            customer_id=source_invoice.customer_id,
            customer_charged_id=source_invoice.customer_charged_id,
            delivery_id=mapped_delivery_id,
            status=target.status,
            is_order_confirm_send=source_invoice.is_order_confirm_send,
            price_list_multiplier=source_invoice.price_list_multiplier,
            transport=source_invoice.transport,
            min_transport=getattr(source_invoice, "min_transport", DECIMAL_ZERO),
            is_group=getattr(source_invoice, "is_group", False),
        )
        return target_invoice

    updates = []
    if mapped_delivery_id is not None and target_invoice.delivery_id is None:
        target_invoice.delivery_id = mapped_delivery_id
        updates.append("delivery")
    if source_invoice.is_order_confirm_send and not target_invoice.is_order_confirm_send:
        target_invoice.is_order_confirm_send = True
        updates.append("is_order_confirm_send")
    # Keep target customer_charged/delivery consistency as-is when already set.
    if updates:
        target_invoice.save(update_fields=updates)
    return target_invoice


def _get_or_create_target_producer_invoice(target, source_invoice):
    from repanier.models.invoice import ProducerInvoice

    target_invoice = ProducerInvoice.objects.filter(
        permanence_id=target.id, producer_id=source_invoice.producer_id
    ).first()
    if target_invoice is None:
        target_invoice = ProducerInvoice.objects.create(
            permanence_id=target.id,
            producer_id=source_invoice.producer_id,
            status=target.status,
        )
    return target_invoice


def _get_or_create_target_customer_producer_invoice(target, source_invoice):
    from repanier.models.invoice import CustomerProducerInvoice

    target_invoice = CustomerProducerInvoice.objects.filter(
        permanence_id=target.id,
        customer_id=source_invoice.customer_id,
        producer_id=source_invoice.producer_id,
    ).first()
    if target_invoice is None:
        target_invoice = CustomerProducerInvoice.objects.create(
            permanence_id=target.id,
            customer_id=source_invoice.customer_id,
            producer_id=source_invoice.producer_id,
        )
    return target_invoice


def _merge_purchase_into_target(target_purchase, source_purchase):
    for field in (
        "quantity_ordered",
        "quantity_confirmed",
        "quantity_for_preparation_sort_order",
        "quantity_invoiced",
        "quantity_prepared",
        "quantity_received",
        "purchase_price",
        "selling_price",
        "producer_vat",
        "customer_vat",
        "deposit",
    ):
        target_value = getattr(target_purchase, field)
        source_value = getattr(source_purchase, field)
        if isinstance(target_value, RepanierMoney) or isinstance(source_value, RepanierMoney):
            amount = _money(target_value) + _money(source_value)
            setattr(target_purchase, field, RepanierMoney(amount))
        else:
            setattr(target_purchase, field, (target_value or DECIMAL_ZERO) + (source_value or DECIMAL_ZERO))
    if not target_purchase.comment and source_purchase.comment:
        target_purchase.comment = source_purchase.comment
    target_purchase.save()


def _get_or_create_mapped_invoice(map_, invoice_id, model, get_or_create, target, source_invoice_lookup=None):
    if not invoice_id:
        return None
    invoice = map_.get(invoice_id)
    if invoice is not None:
        return invoice
    source_invoice = model.objects.filter(id=invoice_id).first()
    if source_invoice is None:
        return None
    invoice = get_or_create(target, source_invoice)
    map_[invoice_id] = invoice
    return invoice


def _move_or_merge_purchase(purchase, target, target_offer_item, customer_invoice_map, producer_invoice_map, customer_producer_invoice_map, delivery_mapping, result):
    from repanier.models.invoice import CustomerInvoice, CustomerProducerInvoice, ProducerInvoice
    from repanier.models.purchase import Purchase

    target_customer_invoice = _get_or_create_mapped_invoice(
        customer_invoice_map,
        purchase.customer_invoice_id,
        CustomerInvoice,
        lambda t, src: _get_or_create_target_customer_invoice(t, src, delivery_mapping),
        target,
    )
    target_producer_invoice = _get_or_create_mapped_invoice(
        producer_invoice_map,
        purchase.producer_invoice_id,
        ProducerInvoice,
        _get_or_create_target_producer_invoice,
        target,
    )
    target_customer_producer_invoice = _get_or_create_mapped_invoice(
        customer_producer_invoice_map,
        purchase.customer_producer_invoice_id,
        CustomerProducerInvoice,
        _get_or_create_target_customer_producer_invoice,
        target,
    )

    if target_customer_invoice is None or target_producer_invoice is None:
        raise PermanenceMergeError(_("A purchase is missing its invoice link. Merge is blocked."))

    if target_customer_invoice.order_seal or target_customer_invoice.reservation_expires_at:
        # The merge changes the content of the target invoice (moved or
        # cumulated purchases): its reservation countdown stops, and a
        # kept seal becomes unverifiable against the merged content.
        # The confirmation boolean is kept.
        target_customer_invoice.order_confirmed_at = None
        target_customer_invoice.order_confirmed_by = EMPTY_STRING
        target_customer_invoice.order_seal = EMPTY_STRING
        target_customer_invoice.reservation_expires_at = None
        target_customer_invoice.save(
            update_fields=[
                "order_confirmed_at",
                "order_confirmed_by",
                "order_seal",
                "reservation_expires_at",
            ]
        )

    existing = Purchase.objects.filter(
        customer_id=purchase.customer_id,
        offer_item_id=target_offer_item.id,
        is_box_content=purchase.is_box_content,
    ).exclude(id=purchase.id).first()
    if existing is not None:
        existing.permanence_id = target.id
        existing.offer_item_id = target_offer_item.id
        existing.customer_invoice_id = target_customer_invoice.id
        existing.producer_invoice_id = target_producer_invoice.id
        existing.customer_producer_invoice_id = (
            target_customer_producer_invoice.id if target_customer_producer_invoice else None
        )
        existing.status = target.status
        _merge_purchase_into_target(existing, purchase)
        purchase.delete()
        result.merged_purchases += 1
        return

    purchase.permanence_id = target.id
    purchase.offer_item_id = target_offer_item.id
    purchase.customer_invoice_id = target_customer_invoice.id
    purchase.producer_invoice_id = target_producer_invoice.id
    purchase.customer_producer_invoice_id = (
        target_customer_producer_invoice.id if target_customer_producer_invoice else None
    )
    purchase.status = target.status
    purchase.save()
    result.moved_purchases += 1


@transaction.atomic
def merge_permanence(target, source):
    from repanier.models.invoice import CustomerInvoice, CustomerProducerInvoice, ProducerInvoice
    from repanier.models.offeritem import OfferItem
    from repanier.models.permanence import Permanence
    from repanier.models.purchase import Purchase

    target = Permanence.objects.select_for_update().get(id=target.id)
    source = Permanence.objects.select_for_update().get(id=source.id)
    _assert_merge_allowed(target, source)

    from repanier.models.bankaccount import BankAccount

    if BankAccount.objects.filter(
        customer_invoice__permanence_id=source.id
    ).exists() or BankAccount.objects.filter(
        producer_invoice__permanence_id=source.id
    ).exists():
        raise PermanenceMergeError(
            _("The source permanence has linked bank movements. Merge is blocked.")
        )

    delivery_mapping = _map_delivery_boards(target, source)
    _check_customer_delivery_conflicts(target, source, delivery_mapping)

    # Pre-check offer item compatibility before mutating.
    source_offer_items = list(OfferItem.objects.filter(permanence_id=source.id))
    target_offer_items_by_product = {
        oi.product_id: oi for oi in OfferItem.objects.filter(permanence_id=target.id)
    }
    for source_oi in source_offer_items:
        target_oi = target_offer_items_by_product.get(source_oi.product_id)
        if target_oi is not None and not _offer_item_compatible(target_oi, source_oi):
            raise PermanenceMergeError(
                _(
                    "Product '%(product)s' has incompatible accounting attributes between permanences. Merge is blocked."
                )
                % {"product": source_oi}
            )

    result = PermanenceMergeResult(target_id=target.id, source_id=source.id)

    # Build invoice maps.
    customer_invoice_map = {}
    for source_invoice in CustomerInvoice.objects.filter(permanence_id=source.id):
        target_invoice = _get_or_create_target_customer_invoice(
            target, source_invoice, delivery_mapping
        )
        customer_invoice_map[source_invoice.id] = target_invoice
    # Ensure group-charged invoices exist in target.
    for target_invoice in list(customer_invoice_map.values()):
        if target_invoice.customer_charged_id != target_invoice.customer_id:
            charged = CustomerInvoice.objects.filter(
                permanence_id=target.id, customer_id=target_invoice.customer_charged_id
            ).first()
            if charged is None:
                source_charged = CustomerInvoice.objects.filter(
                    permanence_id=source.id, customer_id=target_invoice.customer_charged_id
                ).first()
                if source_charged is not None:
                    charged = _get_or_create_target_customer_invoice(
                        target, source_charged, delivery_mapping
                    )
                    customer_invoice_map[source_charged.id] = charged

    producer_invoice_map = {}
    for source_invoice in ProducerInvoice.objects.filter(permanence_id=source.id):
        producer_invoice_map[source_invoice.id] = _get_or_create_target_producer_invoice(
            target, source_invoice
        )

    customer_producer_invoice_map = {}
    for source_invoice in CustomerProducerInvoice.objects.filter(permanence_id=source.id):
        customer_producer_invoice_map[source_invoice.id] = (
            _get_or_create_target_customer_producer_invoice(target, source_invoice)
        )

    # Ensure target has producers from source.
    for producer in source.producers.all():
        target.producers.add(producer)

    # Merge/move offer items and purchases.
    for source_oi in source_offer_items:
        target_oi = OfferItem.objects.filter(
            permanence_id=target.id, product_id=source_oi.product_id
        ).first()
        source_purchases = list(
            Purchase.objects.filter(offer_item_id=source_oi.id).select_related(
                "customer_invoice", "producer_invoice"
            )
        )

        if target_oi is None:
            source_oi.permanence_id = target.id
            source_oi.save(update_fields=["permanence"])
            for purchase in source_purchases:
                _move_or_merge_purchase(
                    purchase,
                    target,
                    source_oi,
                    customer_invoice_map,
                    producer_invoice_map,
                    customer_producer_invoice_map,
                    delivery_mapping,
                    result,
                )
            result.moved_offer_items += 1
            # Update target map for subsequent duplicates (should not happen).
            target_offer_items_by_product[source_oi.product_id] = source_oi
            continue

        for purchase in source_purchases:
            _move_or_merge_purchase(
                purchase,
                target,
                target_oi,
                customer_invoice_map,
                producer_invoice_map,
                customer_producer_invoice_map,
                delivery_mapping,
                result,
            )
        # Source offer item should now have no purchases.
        if not Purchase.objects.filter(offer_item_id=source_oi.id).exists():
            source_oi.delete()
        else:
            # Safety: keep it but detach; should not occur.
            source_oi.permanence_id = target.id
            source_oi.save(update_fields=["permanence"])
        result.merged_offer_items += 1

    # Delete empty source invoices/boards, then delete source permanence if empty.
    CustomerProducerInvoice.objects.filter(permanence_id=source.id).delete()
    ProducerInvoice.objects.filter(permanence_id=source.id).delete()
    CustomerInvoice.objects.filter(permanence_id=source.id).delete()

    # If any purchases remain on source (should not), block deletion.
    if Purchase.objects.filter(permanence_id=source.id).exists():
        raise PermanenceMergeError(
            _("Source permanence still contains purchases after merge.")
        )

    # Recalculate target amounts.
    target.calculate_order_amount()
    target.save()

    # The merge changed the content of the confirmed orders (moved or
    # cumulated purchases): re-sign them on the basis of the merged
    # quantities. The seals cleared during the moves are replaced by a
    # fresh admin seal, recorded in the journal.
    CustomerInvoice.re_sign_all_confirmations(target.id)

    # Clean up source: if no purchases, delete shell like cancel_prepared.
    from repanier.models.deliveryboard import DeliveryBoard
    from repanier.models.permanenceboard import PermanenceBoard

    DeliveryBoard.objects.filter(permanence_id=source.id).delete()
    PermanenceBoard.objects.filter(permanence_id=source.id).delete()
    OfferItem.objects.filter(permanence_id=source.id).delete()
    source.delete()

    return result
