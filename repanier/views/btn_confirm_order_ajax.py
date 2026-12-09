from django.http import Http404, JsonResponse
from django.utils import translation
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_GET

from repanier.const import SaleStatus
from repanier.email.email_order import export_order_2_1_customer
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanence import Permanence
from repanier.tools import (
    sint,
    my_basket,
    get_html_basket_message,
    permanence_ok_or_404,
)


@require_GET
def btn_confirm_order_ajax(request):
    permanence_id = sint(request.GET.get("permanence", 0))
    permanence = Permanence.objects.filter(id=permanence_id).first()
    permanence_ok_or_404(permanence)
    if permanence.status != SaleStatus.OPENED:
        # The confirm step exists only while the orders are opened: the
        # server applies the same rule as the disabled button.
        raise Http404
    user_id = request.user.id
    customer = Customer.can_place_an_order.filter(user_id=user_id).first()
    if customer is None:
        raise Http404
    translation.activate(customer.language)
    customer_invoice = CustomerInvoice.objects.filter(
        permanence_id=permanence_id,
        customer_id=customer.id,
        is_order_confirm_send=False,
        is_group=False,
    ).first()
    if customer_invoice is None:
        raise Http404
    # Same rule as the UI: no confirmation without an order and, on a
    # permanence with delivery points, without a chosen delivery.
    if customer_invoice.is_confirm_disabled(permanence):
        raise Http404
    # customer_invoice.calculate_order_amount()
    customer_invoice.confirm_order()
    customer_invoice.save()

    filename = "{}-{}.xlsx".format(_("Order"), permanence)
    export_order_2_1_customer(customer, filename, permanence)

    json_dict = my_basket(
        customer_invoice.is_order_confirm_send,
        customer_invoice.get_total_price_with_tax(),
    )
    if customer_invoice.delivery is not None:
        status = customer_invoice.delivery.status
    else:
        status = customer_invoice.status
    delivery_message = customer_invoice.get_html_select_delivery_point(
        permanence, status, is_basket=True
    )
    basket_message = get_html_basket_message(
        customer, permanence, status, customer_invoice
    )
    json_dict.update(
        customer_invoice.get_html_my_order_confirmation(
            permanence=permanence,
            is_basket=True,
            delivery_message=delivery_message,
            basket_message=basket_message,
        )
    )
    return JsonResponse(json_dict)
