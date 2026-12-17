import datetime

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, JsonResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from repanier.const import (
    DECIMAL_ZERO,
    EMPTY_STRING,
    SaleStatus,
)
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice, ProducerInvoice
from repanier.models.permanence import Permanence
from repanier.services.tasks import get_task_service
from repanier.tools import (
    sboolean,
    sint,
    permanence_ok_or_404,
    my_basket,
    get_html_basket_message,
    get_repanier_template_name,
)


@never_cache
@require_GET
@login_required
def order_init_ajax(request):
    """
    Open an order for a customer when arriving at the order page (i.e. create the corresponding `CustomerInvoice`)
    """
    # print("####### order_init_ajax")
    permanence_id = sint(request.GET.get("pe", 0))
    permanence = Permanence.objects.filter(id=permanence_id).first()
    permanence_ok_or_404(permanence)
    user = request.user
    customer = (
        Customer.can_place_an_order.filter(user_id=user.id)
        # .only(
        #     "id",
        #     "vat_id",
        #     "short_basket_name",
        #     "balance",
        #     "date_balance",
        #     "may_order",
        # )
        .first()
    )
    if customer is None:
        raise Http404
    customer_invoice = CustomerInvoice.objects.filter(
        permanence_id=permanence.id, customer_id=customer.id
    ).first()
    if customer_invoice is None:
        customer_invoice = CustomerInvoice.objects.create(
            permanence_id=permanence.id,
            customer_id=customer.id,
            status=permanence.status,
            customer_charged_id=customer.id,
            # The invoicing stamps the books of the round with its bank
            # anchor.  When the round is already invoiced this book is
            # born after the stamping: carry the round stamp right away,
            # the closure of the round must not depend on who re-opens
            # the order page.  While the round sells, the stamp is
            # still null - the invoicing will set it.
            invoice_sort_order=permanence.invoice_sort_order,
        )
        customer_invoice.set_order_delivery(delivery=None)
        customer_invoice.calculate_order_amount()
        customer_invoice.save()
    elif (
        permanence.status == SaleStatus.OPENED
        and customer_invoice.status in (
            SaleStatus.PLANNED,
            SaleStatus.WAIT_FOR_OPEN,
            SaleStatus.WAIT_FOR_CLOSED,
            SaleStatus.CLOSED,
            SaleStatus.WAIT_FOR_SEND,
            SaleStatus.SEND,
            SaleStatus.CANCELLED,
        )
    ):
        # Reopen after close/back_to_scheduled: the permanence is OPENED again
        # but the previous cycle left this invoice in a stale status.
        customer_invoice.status = SaleStatus.OPENED
        customer_invoice.is_order_confirm_send = False
        customer_invoice.date_confirm_order = None
        customer_invoice.confirmation_signature = None
        customer_invoice.confirmation_signed_on = None
        customer_invoice.confirmation_content_hash = EMPTY_STRING
        customer_invoice.delivery = None
        customer_invoice.set_order_delivery(delivery=None)
        customer_invoice.calculate_order_amount()
        customer_invoice.save()

    if customer_invoice is None:
        raise Http404

    # The member is back: if his reservation countdown ran out during
    # his absence, the unconfirmed delta is reverted to his confirmed
    # floor right away (the stock was already free for the others).
    customer_invoice.expire_reservation()

    if (
        permanence.status == SaleStatus.OPENED
        and customer_invoice.status == SaleStatus.OPENED
        and customer_invoice.pickup_slot_id is None
    ):
        from repanier.models.distribution import PickupSlot

        slots = list(PickupSlot.objects.filter(
            distribution_event__permanence_id=permanence.id
        )[:2])
        if len(slots) == 1:
            with transaction.atomic():
                customer_invoice = CustomerInvoice.objects.select_for_update().get(
                    pk=customer_invoice.pk
                )
                if (
                    customer_invoice.status == SaleStatus.OPENED
                    and customer_invoice.pickup_slot_id is None
                    and Permanence.objects.filter(
                        pk=permanence.pk, status=SaleStatus.OPENED
                    ).exists()
                ):
                    customer_invoice.set_pickup_slot(slots[0])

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

    for producer_invoice in ProducerInvoice.objects.filter(
        permanence_id=permanence.id, producer__minimum_order_value__gt=DECIMAL_ZERO
    ).only("total_price_with_tax", "status"):
        json_dict.update(producer_invoice.get_order_json())

    communication = sboolean(request.GET.get("co", False))
    if communication:
        html_communication_message = get_html_communication_message(customer)
        if html_communication_message:
            json_dict["#communicationModal"] = html_communication_message

    json_dict.update(
        my_basket(
            customer_invoice.is_order_confirm_send,
            customer_invoice.get_total_price_with_tax(),
        )
    )
    return JsonResponse(json_dict)


def get_html_communication_message(customer):
    html_message = EMPTY_STRING
    now = timezone.now()
    task_service = get_task_service()
    permanence_boards = task_service.upcoming_boards(customer.id)
    from repanier.apps import REPANIER_SETTINGS_MAX_WEEK_WO_PARTICIPATION

    if (
        REPANIER_SETTINGS_MAX_WEEK_WO_PARTICIPATION > DECIMAL_ZERO
        or len(permanence_boards) > 0
    ):
        if len(permanence_boards) == 0:
            count_activity = task_service.activity_count(
                customer.id,
                now
                - datetime.timedelta(
                    days=float(REPANIER_SETTINGS_MAX_WEEK_WO_PARTICIPATION or 0) * 7
                ),
            )
        else:
            count_activity = None
        template_name = get_repanier_template_name(
            "communication_permanence_board.html"
        )
        html = render_to_string(
            template_name,
            {
                "permanence_boards": permanence_boards,
                "count_activity": count_activity,
            },
        )
        html_message = mark_safe(html)
    return html_message
