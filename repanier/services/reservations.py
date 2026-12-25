"""The unconfirmed-reservation countdown of the order confirmation.

Extracted verbatim from repanier.tools (pilot of the services
package): the rules of the reservation floor - what expires, when, and
what it means for the remaining stock. The public names stay
importable from repanier.tools for the existing callers.
"""
from django.conf import settings
from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.utils import timezone

from repanier import const


def get_expired_reservations(
    permanence_id, offer_item_id=None, exclude_customer_invoice_id=None
):
    """Unconfirmed deltas (above the confirmed floor) whose reservation
    countdown ran out: they no longer block the stock. When
    order confirmation is not forced, nothing ever expires.

    offer_item_id=None returns {offer_item_id: delta} for the whole
    permanence in one grouped query; otherwise the delta of the single
    offer item.
    """
    if not settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
        return {} if offer_item_id is None else const.DECIMAL_ZERO

    from repanier.models.purchase import PurchaseWoReceiver

    qs = PurchaseWoReceiver.objects.filter(
        permanence_id=permanence_id,
        status=const.SaleStatus.OPENED,
        customer_invoice__is_order_confirm_send=False,
        customer_invoice__is_group=False,
        customer_invoice__reservation_expires_at__isnull=False,
        customer_invoice__reservation_expires_at__lt=timezone.now(),
    )
    if exclude_customer_invoice_id is not None:
        qs = qs.exclude(customer_invoice_id=exclude_customer_invoice_id)
    delta = ExpressionWrapper(
        F("quantity_ordered") - F("quantity_confirmed"),
        output_field=DecimalField(max_digits=9, decimal_places=4),
    )
    if offer_item_id is not None:
        result = qs.filter(offer_item_id=offer_item_id).aggregate(
            delta=Sum(delta, output_field=DecimalField(max_digits=9, decimal_places=4))
        )
        return result["delta"] or const.DECIMAL_ZERO
    return {
        row["offer_item_id"]: row["delta"] or const.DECIMAL_ZERO
        for row in qs.values("offer_item_id").annotate(
            delta=Sum(delta, output_field=DecimalField(max_digits=9, decimal_places=4))
        )
    }


def get_request_expired_reservations(request, permanence_id, customer_id):
    """Memoized on the request for the order screen: one grouped query
    however many offer items it displays, excluding the member's own
    reservation (order_init reverts it on arrival)."""
    cache_map = getattr(request, "_repanier_expired_reservations", None)
    if cache_map is not None and permanence_id in cache_map:
        return cache_map[permanence_id]
    from repanier.models.invoice import CustomerInvoice

    invoice_id = (
        CustomerInvoice.objects.filter(
            permanence_id=permanence_id, customer_id=customer_id
        )
        .values_list("id", flat=True)
        .first()
    )
    entry = (
        invoice_id,
        get_expired_reservations(
            permanence_id, exclude_customer_invoice_id=invoice_id
        ),
    )
    if cache_map is None:
        cache_map = {}
    cache_map[permanence_id] = entry
    try:
        request._repanier_expired_reservations = cache_map
    except AttributeError:
        # A stub request without attribute setting (tests)
        pass
    return entry


def start_reservation_deadline(customer_invoice_id):
    """Arm the reservation countdown once: at the first purchase. Later
    modifications never push the deadline — the member owns a single
    window (the grace, plus its one-shot extension) from the first
    basket line to the confirmation."""
    from repanier.models.invoice import CustomerInvoice

    CustomerInvoice.objects.filter(
        id=customer_invoice_id,
        is_order_confirm_send=False,
        reservation_expires_at__isnull=True,
    ).update(reservation_expires_at=timezone.now() + const.order_confirmation_grace())
