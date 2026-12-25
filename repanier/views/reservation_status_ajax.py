from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from repanier.const import EMPTY_STRING, order_confirmation_grace
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanence import Permanence
from repanier.tools import (
    get_html_basket_message,
    my_basket,
    permanence_ok_or_404,
    sboolean,
    sint,
)


def _get_invoice_or_404(request):
    permanence_id = sint(request.POST.get("pe", 0))
    permanence = Permanence.objects.filter(id=permanence_id).first()
    permanence_ok_or_404(permanence)
    user = request.user
    customer = Customer.can_place_an_order.filter(user_id=user.id).first()
    if customer is None:
        raise Http404
    customer_invoice = CustomerInvoice.objects.filter(
        permanence_id=permanence.id, customer_id=customer.id
    ).first()
    if customer_invoice is None:
        raise Http404
    return permanence, customer, customer_invoice


def _build_reservation_response(request, permanence, customer, customer_invoice):
    """The refreshed confirmation box and basket button: the shared
    body of the status (poll at zero) and extend responses."""
    customer_invoice.refresh_from_db()
    basket = sboolean(request.POST.get("ba", False))
    if customer_invoice.delivery is not None:
        status = customer_invoice.delivery.status
    else:
        status = customer_invoice.status

    delivery_message = customer_invoice.get_html_select_delivery_point(
        permanence, status, is_basket=basket
    )
    if basket:
        basket_message = get_html_basket_message(
            customer, permanence, status, customer_invoice
        )
    else:
        basket_message = EMPTY_STRING

    json_dict = customer_invoice.get_html_my_order_confirmation(
        permanence=permanence,
        is_basket=basket,
        delivery_message=delivery_message,
        basket_message=basket_message,
    )
    json_dict.update(
        my_basket(
            customer_invoice.is_order_confirm_send,
            customer_invoice.get_total_price_with_tax(),
        )
    )
    return json_dict


@never_cache
@require_POST
@login_required
def reservation_status_ajax(request):
    """Polled once by the reservation countdown when it reaches zero:
    the expired unconfirmed delta is reverted to the confirmed floor at
    that very moment, and the refreshed confirmation box is returned.
    """
    permanence, customer, customer_invoice = _get_invoice_or_404(request)
    result = customer_invoice.expire_reservation()
    json_dict = _build_reservation_response(
        request, permanence, customer, customer_invoice
    )
    if result in ("reverted", "restored"):
        # The quantities displayed in the product list no longer match:
        # the countdown JS reloads the screen once the refreshed box is
        # in place. Nothing to do: no reload, the member keeps his
        # scroll.
        json_dict["products_stale"] = True
    return JsonResponse(json_dict)


@never_cache
@require_POST
@login_required
def reservation_extend_ajax(request):
    """The one-shot extension: within the last ten minutes of the
    countdown, the member may push the deadline by one hour - once per
    order. The refreshed confirmation box is returned either way."""
    permanence, customer, customer_invoice = _get_invoice_or_404(request)
    if customer_invoice.may_extend_reservation:
        # The server rules: within the last ten minutes, never used
        # before. The extension restarts a full window from now - the
        # new delay equals the initial delay - it does not disarm the
        # expiry.
        customer_invoice.reservation_expires_at = (
            timezone.now() + order_confirmation_grace()
        )
        customer_invoice.reservation_extended_at = timezone.now()
        customer_invoice.save(
            update_fields=["reservation_expires_at", "reservation_extended_at"]
        )
    return JsonResponse(
        _build_reservation_response(request, permanence, customer, customer_invoice)
    )
