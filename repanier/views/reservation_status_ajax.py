from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from repanier.const import EMPTY_STRING, SaleStatus
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanence import Permanence
from repanier.tools import (
    get_html_basket_message,
    get_repanier_template_name,
    my_basket,
    permanence_ok_or_404,
    sboolean,
    sint,
)


@never_cache
@require_GET
@login_required
def reservation_status_ajax(request):
    """Polled once by the reservation countdown when it reaches zero:
    the expired unconfirmed delta is reverted to the confirmed floor at
    that very moment, and the refreshed confirmation box is returned.
    """
    permanence_id = sint(request.GET.get("pe", 0))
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

    customer_invoice.expire_reservation()
    customer_invoice.refresh_from_db()

    basket = sboolean(request.GET.get("ba", False))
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
    return JsonResponse(json_dict)
