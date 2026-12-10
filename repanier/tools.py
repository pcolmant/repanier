import codecs
import datetime
import json
import logging
import os
from decimal import ROUND_HALF_UP
from functools import wraps
from urllib.parse import urljoin
from urllib.request import urlopen

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import F, Sum, ExpressionWrapper, DecimalField
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _

from repanier import apps
from repanier import const

logger = logging.getLogger(__name__)
reader = codecs.getreader("utf-8")


def sboolean(str_val, default_val=False):
    try:
        return bool(str_val)
    except:
        return default_val


def sint(str_val, default_val=0):
    try:
        return int(str_val)
    except:
        return default_val


if settings.DEBUG:

    def debug_parameters(func):
        @wraps(func)
        def func_wrapper(*args, **kwargs):
            logger.debug("__module__ %s", func_wrapper.__module__)
            logger.debug("__name__ %s", func_wrapper.__name__)
            logger.debug("Must-have arguments are: %s", list(args))
            logger.debug("Optional arguments are: %s", kwargs)
            return func(*args, **kwargs)

        return func_wrapper

else:

    def debug_parameters(func):
        def func_wrapper(*args, **kwargs):
            return func(*args, **kwargs)

        return func_wrapper


def get_admin_template_name(template_name):
    return os.path.join("admin", settings.REPANIER_SETTINGS_VERSION, template_name)


def get_repanier_template_name(template_name):
    return os.path.join(settings.REPANIER_SETTINGS_VERSION, template_name)


def get_repanier_static_name(template_name):
    return os.path.join(settings.REPANIER_SETTINGS_VERSION, template_name)


def next_row(query_iterator):
    try:
        return next(query_iterator)
    except StopIteration:
        # No rows were found, so do nothing.
        return


def send_sms(sms_nr=None, sms_msg=None):
    try:
        if sms_nr is not None and sms_msg is not None:
            valid_nr = "0"
            i = 0
            while i < len(sms_nr) and not sms_nr[i] == "4":
                i += 1
            while i < len(sms_nr):
                if "0" <= sms_nr[i] <= "9":
                    valid_nr += sms_nr[i]
                i += 1
            if len(valid_nr) == 10:
                if settings.REPANIER_SETTINGS_SMS_GATEWAY_MAIL:
                    from repanier.email.email import RepanierEmail

                    # Send SMS with free gateway : Sms Gateway - Android.
                    email = RepanierEmail(
                        valid_nr,
                        html_body=sms_msg,
                        to=[settings.REPANIER_SETTINGS_SMS_GATEWAY_MAIL],
                    )
                    email.send_email()
    except:
        pass


def cap(s, l):
    if s is not None:
        if not isinstance(s, str):
            s = str(s)
        s = s if len(s) <= l else s[0 : l - 4] + "..."
        return s
    else:
        return


def permanence_ok_or_404(permanence):
    if permanence is None:
        raise Http404
    if permanence.status not in [
        const.SaleStatus.OPENED,
        const.SaleStatus.CLOSED,
        const.SaleStatus.SEND,
    ]:
        if permanence.status in [const.SaleStatus.INVOICED, const.SaleStatus.ARCHIVED]:
            if (
                permanence.permanence_date
                < (
                    timezone.now()
                    - datetime.timedelta(weeks=const.LIMIT_DISPLAYED_PERMANENCE)
                ).date()
            ):
                raise Http404
        else:
            raise Http404


def get_invoice_unit(order_unit, qty=0):
    if order_unit in [const.OrderUnit.KG, const.OrderUnit.PC_KG]:
        unit = _("/ kg")
    elif order_unit == const.OrderUnit.LT:
        unit = _("/ l")
    else:
        if qty < 2:
            unit = _("/ piece")
        else:
            unit = _("/ pieces")
    return unit


def get_invoice_unit_display(order_unit, qty):
    return "{}".format(get_invoice_unit(order_unit, qty))


def get_reverse_invoice_unit(unit):
    # reverse of tools get_invoice_unit
    if unit == _("/ kg"):
        order_unit = const.OrderUnit.KG
    elif unit == _("/ l"):
        order_unit = const.OrderUnit.LT
    else:
        order_unit = const.OrderUnit.PC
    return order_unit


def get_base_unit(order_unit, qty=0):
    if order_unit == const.OrderUnit.KG:
        if qty == const.DECIMAL_ZERO:
            base_unit = const.EMPTY_STRING
        else:
            base_unit = _("kg")
    elif order_unit == const.OrderUnit.LT:
        if qty == const.DECIMAL_ZERO:
            base_unit = const.EMPTY_STRING
        else:
            base_unit = _("l")
    else:
        if qty == const.DECIMAL_ZERO:
            base_unit = const.EMPTY_STRING
        elif qty < 2:
            base_unit = _("piece")
        else:
            base_unit = _("pieces")
    return base_unit


def payment_message(customer, permanence, customer_invoice):
    from repanier.accounting_policy import AccountingPolicy

    bank_account_number = apps.REPANIER_SETTINGS_BANK_ACCOUNT

    html_customer_last_balance = const.EMPTY_STRING
    html_customer_payment_needed = const.EMPTY_STRING

    # The balance and the prepayment request only make sense on a site
    # managing its own bank: internal bank mode.
    if AccountingPolicy.is_internal_bank():
        balance = customer.get_admin_balance()
        if balance.amount != const.DECIMAL_ZERO:
            if balance.amount < const.DECIMAL_ZERO:
                html_balance = f'<font color="#bd0926">{balance}</font>'
            else:
                html_balance = f"{balance}"
            html_customer_last_balance = _(
                "Including your basket, your account balance is {balance}."
            ).format(
                balance=html_balance,
            )

        if customer_invoice.customer_id != customer_invoice.customer_charged_id:
            html_customer_payment_needed = _("Invoices for this delivery point are sent to {name} who is responsible for collecting the payments.").format(
                name=customer_invoice.customer_charged.long_basket_name
            )
        elif balance.amount < const.DECIMAL_ZERO:
            customer_payment_needed = _("Please pay an adequate prepayment to the bank account {name} {number} with communication {communication}.").format(
                name=settings.REPANIER_SETTINGS_GROUP_NAME,
                number=bank_account_number,
                communication=customer.short_basket_name,
            )
            html_customer_payment_needed = f'<font color="#bd0926">{customer_payment_needed}</font>'
        elif balance.amount > const.DECIMAL_ZERO:
            customer_payment_needed = _("Your account balance is sufficient")
            html_customer_payment_needed = f'<font color="#51a351">{customer_payment_needed}.</font>'

    return html_customer_last_balance, html_customer_payment_needed


def get_html_selected_value(
    offer_item, quantity_ordered, unit_price_amount, is_open=True, expired_delta=None
):
    if offer_item is not None:
        product = offer_item.product
        if quantity_ordered <= const.DECIMAL_ZERO:
            if is_open:
                q_min = product.customer_minimum_order_quantity
                q_alert = offer_item.get_q_alert(expired_delta=expired_delta)
                if q_min <= q_alert:
                    label = "---"
                else:
                    label = _("Sold out")
            else:
                label = _("Closed")
            html = '<option value="0" selected>{}</option>'.format(label)

        else:
            # unit_price_amount = (
            #     product.customer_unit_price.amount + product.unit_deposit.amount
            # )
            display = product.get_display(
                qty=quantity_ordered,
                order_unit=offer_item.order_unit,
                unit_price_amount=unit_price_amount,
            )
            html = '<option value="{}" selected>{}</option>'.format(
                quantity_ordered, display
            )
    else:
        html = const.EMPTY_STRING
    return mark_safe(html)


def get_str_selected_value(
    offer_item, quantity_ordered, unit_price_amount, is_open=True, expired_delta=None
):
    if offer_item is not None:
        product = offer_item.product
        if quantity_ordered <= const.DECIMAL_ZERO:
            if is_open:
                q_min = product.customer_minimum_order_quantity
                q_alert = offer_item.get_q_alert(expired_delta=expired_delta)
                if q_min <= q_alert:
                    label = "---"
                else:
                    label = _("Sold out")
            else:
                label = _("Closed")
            str = '{}'.format(label)

        else:
            # unit_price_amount = (
            #     product.customer_unit_price.amount + product.unit_deposit.amount
            # )
            display = product.get_display(
                qty=quantity_ordered,
                order_unit=offer_item.order_unit,
                unit_price_amount=unit_price_amount,
            )
            str = '{}'.format(display)
    else:
        str = const.EMPTY_STRING
    return str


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

    from repanier.models.invoice import CustomerInvoice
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
    ).update(reservation_expires_at=timezone.now() + const.ORDER_CONFIRMATION_GRACE)


def create_or_update_one_purchase(
    customer_id,
    offer_item,
    status,
    q_order=None,
    batch_job=False,
    comment=None,
):
    from repanier.models.purchase import Purchase
    from repanier.models.invoice import CustomerInvoice

    # The batch_job flag is used because we need to forbid
    # customers to add purchases during the close_orders_async or other batch_job process
    # when the status is PERMANENCE_WAIT_FOR_SEND
    purchase = Purchase.objects.filter(
        customer_id=customer_id,
        offer_item_id=offer_item.id,
    ).first()
    if batch_job:
        if purchase is None:
            purchase = Purchase.objects.create(
                permanence_id=offer_item.permanence_id,
                offer_item_id=offer_item.id,
                producer_id=offer_item.producer_id,
                customer_id=customer_id,
                quantity_ordered=q_order
                if status < const.SaleStatus.SEND
                else const.DECIMAL_ZERO,
                quantity_invoiced=q_order
                if status >= const.SaleStatus.SEND
                else const.DECIMAL_ZERO,
                status=status,
                comment=comment,
            )
        else:
            purchase.set_comment(comment)
            purchase.status = status
            purchase.set_quantity(q_order)
            # if status < const.SaleStatus.SEND:
            #     purchase.quantity_ordered = q_order
            # else:
            #     purchase.quantity_invoiced = q_order
            purchase.save()
        return purchase, True
    else:
        permanence_is_opened = CustomerInvoice.objects.filter(
            permanence_id=offer_item.permanence_id,
            customer_id=customer_id,
            status=status,
        ).exists()
        if permanence_is_opened:
            customer_invoice_id = (
                CustomerInvoice.objects.filter(
                    permanence_id=offer_item.permanence_id, customer_id=customer_id
                )
                .values_list("id", flat=True)
                .first()
            )
            expired_delta = get_expired_reservations(
                offer_item.permanence_id,
                offer_item_id=offer_item.id,
                exclude_customer_invoice_id=customer_invoice_id,
            )
            if offer_item.stock > const.DECIMAL_ZERO:
                if purchase is not None:
                    q_previous_order = purchase.quantity_ordered
                else:
                    q_previous_order = const.DECIMAL_ZERO
                q_alert = offer_item.get_q_alert(
                    q_previous_order=q_previous_order, expired_delta=expired_delta
                )
                if q_previous_order > q_order:
                    # if the customer decreases the reserved quantity
                    # and the stock has been decreased in the management interface
                    # then adapt the quantity to accept the sale
                    if q_alert < q_order:
                        q_alert = q_order
            else:
                q_alert = offer_item.get_q_alert(expired_delta=expired_delta)
            if purchase is not None:
                purchase.set_comment(comment)
                if q_order <= q_alert:
                    if (
                        not settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
                        or purchase.quantity_confirmed <= q_order
                    ):
                        purchase.quantity_ordered = q_order
                        purchase.save()
                    else:
                        purchase.quantity_ordered = purchase.quantity_confirmed
                        purchase.save()
                else:
                    return purchase, False
            else:
                purchase = Purchase.objects.create(
                    permanence_id=offer_item.permanence_id,
                    offer_item_id=offer_item.id,
                    producer_id=offer_item.producer_id,
                    customer_id=customer_id,
                    quantity_ordered=q_order,
                    quantity_invoiced=const.DECIMAL_ZERO,
                    status=status,
                    comment=comment,
                )
            # Arm the countdown once, at the first purchase of the
            # basket; later modifications never push the deadline.
            start_reservation_deadline(customer_invoice_id)
            return purchase, True
        else:
            return purchase, False


@transaction.atomic
def create_or_update_one_cart_item(
    customer, offer_item_id, q_order=None, value_id=None, batch_job=False, comment=None
):
    from repanier.models.offeritem import OfferItem

    offer_item = (
        OfferItem.objects.select_for_update(nowait=False)
        .filter(id=offer_item_id, is_active=True, may_order=True)
        .select_related("producer", "product")
        .first()
    )
    if offer_item is None:
        return None, False
    if q_order is None:
        # Transform value_id into a q_order.
        # This is done here and not in the order_ajax to avoid to access twice to offer_item
        if value_id <= 0:
            q_order = const.DECIMAL_ZERO
        else:
            product = offer_item.product
            q_min = product.customer_minimum_order_quantity
            if value_id == 1:
                q_order = q_min
            else:
                q_step = product.customer_increment_order_quantity
                if q_min < q_step:
                    # 1; 2; 4; 6; 8 ... q_min = 1; q_step = 2
                    # 0,5; 1; 2; 3 ... q_min = 0,5; q_step = 1
                    if value_id == 2:
                        q_order = q_step
                    else:
                        q_order = q_step * (value_id - 1)
                else:
                    # 1; 2; 3; 4 ... q_min = 1; q_step = 1
                    # 0,125; 0,175; 0,225 ... q_min = 0,125; q_step = 0,50
                    q_order = q_min + q_step * (value_id - 1)
    if q_order < const.DECIMAL_ZERO:
        q_order = const.DECIMAL_ZERO

    return create_or_update_one_purchase(
        customer_id=customer.id,
        offer_item=offer_item,
        status=const.SaleStatus.OPENED,
        q_order=q_order,
        batch_job=batch_job,
        comment=comment,
    )


def my_basket(is_order_confirm_send, order_amount):
    """Render the basket button content (repanier/my_basket.html).

    The same fragment feeds the basket button (#my_basket) and its
    summary on the prepared order page (#prepared_amount_visible_xs).
    Callers may pass a plain Decimal (an empty basket has no invoice
    yet): normalize it for the template and the comparisons.
    """
    from repanier.fields.RepanierMoneyField import RepanierMoney

    if not isinstance(order_amount, RepanierMoney):
        order_amount = RepanierMoney(order_amount)
    msg_html = render_to_string(
        "repanier/my_basket.html",
        {
            "order_amount": order_amount,
            # With the confirmation step forced and not confirmed yet:
            # a pending confirmation state; otherwise a plain check.
            "show_confirm": bool(
                settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
                and not is_order_confirm_send
            ),
            "show_icon": order_amount.amount > const.DECIMAL_ZERO,
        },
    )
    dot_html = const.EMPTY_STRING
    if order_amount.amount > const.DECIMAL_ZERO:
        if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER and not is_order_confirm_send:
            dot_title = _("Basket to confirm")
            dot_class = " basket-status-pending"
        else:
            dot_title = _("Basket confirmed")
            dot_class = const.EMPTY_STRING
        dot_html = mark_safe(
            '<span class="basket-status-dot{}" title="{}"></span>'.format(
                dot_class, dot_title
            )
        )
    return {
        "#my_basket": msg_html,
        "#prepared_amount_visible_xs": msg_html,
        "#basket_view_dot": dot_html,
    }


def reorder_purchases(permanence_id):
    from repanier.models.purchase import Purchase

    # Order the purchases such that lower quantity are before larger quantity
    Purchase.objects.filter(permanence_id=permanence_id).update(
        quantity_for_preparation_sort_order=const.DECIMAL_ZERO
    )
    Purchase.objects.filter(
        permanence_id=permanence_id,
        offer_item__wrapped=False,
        offer_item__order_unit__in=[
            const.OrderUnit.KG,
            const.OrderUnit.PC_KG,
        ],
    ).update(quantity_for_preparation_sort_order=F("quantity_invoiced"))


def reorder_offer_items(permanence_id):
    from repanier.models.offeritem import OfferItemReadOnly

    # calculate the sort order of the order display screen
    offer_item_qs = OfferItemReadOnly.objects.filter(permanence_id=permanence_id)

    i = 0
    reorder_queryset = offer_item_qs.order_by(
        "department_for_customer",
        "long_name_v2",
        "order_average_weight",
        "producer__short_profile_name",
    )
    for offer_item in reorder_queryset:
        offer_item.producer_sort_order_v2 = (
            offer_item.order_sort_order_v2
        ) = offer_item.preparation_sort_order_v2 = i
        offer_item.save()
        if i < 9999:
            i += 1
    # producer lists sort order : sort by reference if needed, otherwise sort by order_sort_order
    i = 10000
    reorder_queryset = offer_item_qs.filter(
        producer__sort_products_by_reference=True,
    ).order_by("department_for_customer", "reference")
    for offer_item in reorder_queryset:
        offer_item.producer_sort_order_v2 = i
        offer_item.save()
        if i < 19999:
            i += 1


def update_offer_item(product=None, producer_id=None):
    from repanier.accounting_policy import AccountingPolicy
    from repanier.models.permanence import Permanence
    from repanier.models.offeritem import OfferItem

    producer_id = product.producer_id if product else producer_id
    # When a single product is updated - the offer toggle of the
    # products screen, or the save of one product - only the offer
    # items of that product change: its surgical recalculation keeps
    # the products screen fast on big groups. A producer level update
    # keeps the full recalculation of every permanence concerned.
    # The user can also modify the price of a product PERMANENCE_SEND via "rule_of_3_per_product"
    permanence_updated = False
    for permanence in Permanence.objects.filter(
        status=const.SaleStatus.OPENED,
        producers=producer_id,
    ):
        permanence_updated = True
        if product is not None:
            # Create the offer item if needed and clean it
            product.get_or_create_offer_item(permanence)
            permanence.calculate_product_order_amount(product)
        else:
            offer_item_qs = OfferItem.objects.filter(
                permanence_id=permanence.id,
                producer_id=producer_id
            )
            permanence.clean_offer_item(offer_item_qs=offer_item_qs)
            permanence.calculate_order_amount()

    if AccountingPolicy.manage_accounting():
        for permanence in Permanence.objects.filter(
            status=const.SaleStatus.SEND,
            producers=producer_id,
        ):
            if product is not None:
                if product.is_into_offer:
                    # Create the offer item if needed and clean it
                    permanence_updated = True
                    product.get_or_create_offer_item(permanence)
                    permanence.calculate_product_order_amount(product)
            else:
                offer_item_qs = OfferItem.objects.filter(
                    permanence_id=permanence.id,
                    producer_id=producer_id,
                    product__is_into_offer=True,
                )
                permanence_updated = True
                permanence.clean_offer_item(offer_item_qs=offer_item_qs)
                permanence.calculate_order_amount()
    # The file cache of the site is expensive to wipe: clear it only
    # when something was actually updated. Without any permanence
    # concerned - the products of the next round, before opening - the
    # toggle touches nothing visible outside the admin.
    if permanence_updated:
        cache.clear()

def web_services_activated(reference_site=None):
    activated = False
    version = None
    if reference_site:
        try:
            url = urljoin(reference_site, reverse("repanier:version_rest"))
            web_services = urlopen(url, timeout=0.5)
            rest_as_json = json.load(reader(web_services))
            if rest_as_json["version"] == "1":
                activated = True
                version = 1
        except:
            pass
    return activated, "Repanier", version


def get_html_basket_message(customer, permanence, status, customer_invoice):
    from repanier.accounting_policy import AccountingPolicy

    detail_msgs = []
    payment_msg = const.EMPTY_STRING
    (
        customer_last_balance,
        customer_payment_needed,
    ) = payment_message(customer, permanence, customer_invoice)
    if AccountingPolicy.manage_accounting() and customer_last_balance:
        detail_msgs.append(customer_last_balance)
    if apps.REPANIER_SETTINGS_BANK_ACCOUNT is not None and customer_payment_needed:
        detail_msgs.append(customer_payment_needed)

    if status != const.SaleStatus.OPENED:
        if permanence.with_delivery_point:
            detail_msgs.append(_("The orders are closed for your delivery point."))
        else:
            detail_msgs.append(_("The orders are closed."))
    elif customer_invoice.is_order_confirm_send:
        if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
            detail_msgs.append(
                _(
                    "While the orders are open, you can still increase your basket quantities."
                )
            )
        else:
            detail_msgs.append(
                _(
                    "You can change the order quantities as long as the orders are open."
                )
            )

    # The amount itself lives in the basket button of the navbar: the
    # box shows the balance and the ordering rules as secondary details
    # only. Empty details leave the header clean.
    basket_message = "<br>".join(
        '<small class="text-body-secondary">{}</small>'.format(detail)
        for detail in detail_msgs
    )
    return mark_safe(basket_message)


def rule_of_3_reload_purchase(
    customer, offer_item, purchase_form, purchase_form_instance
):
    from repanier.models.purchase import Purchase
    from repanier.models.invoice import (
        CustomerInvoice,
        ProducerInvoice,
        CustomerProducerInvoice,
    )

    purchase_form.repanier_is_valid = True
    # Reload purchase, because it has maybe be deleted
    purchase = Purchase.objects.filter(
        customer_id=customer.id, offer_item_id=offer_item.id
    ).first()
    if purchase is None:
        # Doesn't exists ? Create one
        customer_invoice = CustomerInvoice.get_or_create_invoice(
            permanence_id=offer_item.permanence_id,
            customer_id=customer.id,
            status=const.SaleStatus.SEND,
        )
        producer_invoice = ProducerInvoice.get_or_create_invoice(
            permanence_id=offer_item.permanence_id,
            producer_id=offer_item.producer_id,
            status=const.SaleStatus.SEND,
        )
        customer_producer_invoice = CustomerProducerInvoice.get_or_create_invoice(
            permanence_id=offer_item.permanence_id,
            customer_id=customer.id,
            producer_id=offer_item.producer_id,
        )
        purchase = Purchase.objects.create(
            permanence=offer_item.permanence,
            offer_item=offer_item,
            producer=offer_item.producer,
            customer=customer,
            customer_invoice=customer_invoice,
            producer_invoice=producer_invoice,
            customer_producer_invoice=customer_producer_invoice,
            quantity_ordered=const.DECIMAL_ZERO,
            quantity_invoiced=const.DECIMAL_ZERO,
            comment=purchase_form_instance.comment,
            status=const.SaleStatus.SEND,
        )
    # And set the form's values
    purchase.quantity_invoiced = purchase_form_instance.quantity_invoiced
    purchase.purchase_price = purchase_form_instance.purchase_price
    purchase.comment = purchase_form_instance.comment
    # Set it as new form instance
    purchase_form.instance = purchase
    return purchase


def distribute_rule_of_3(
    quantities, line_totals, unit_prices, target, ratio_rounding=None
):
    """Rule of 3, a signature of Repanier.

    Distribute a target invoiced amount over a set of purchases, at pro
    rata of their current invoiced amounts, so that the total actually
    invoiced to the customers matches what the producer billed to the
    group. The LAST element absorbs the rounding residue.

    quantities:      current invoiced quantity of each purchase.
    line_totals:     current invoiced amount of each line (2 decimals).
    unit_prices:     amount applied to one unit of quantity; used to
                     convert the residue into the last quantity and to
                     accumulate the adjusted amounts.
    target:          total amount to reach, or None.
    ratio_rounding:  optional quantization of the pro rata ratio.

    Returns the list of new quantities, or None when nothing has to
    change (empty set, no target, target already reached or a ratio of
    one that would leave the quantities unchanged).
    """
    purchase_counter = len(quantities)
    if purchase_counter == 0:
        return None
    rule_of_3_source = sum(line_totals, const.DECIMAL_ZERO)
    if target is None or target == rule_of_3_source:
        return None
    if rule_of_3_source == const.DECIMAL_ZERO:
        # The source is zero but the target is not: keep the quantities
        # untouched instead of dividing by zero.
        return None
    ratio = target / rule_of_3_source
    if ratio_rounding is not None:
        ratio = ratio.quantize(ratio_rounding)
    if ratio == const.DECIMAL_ONE:
        return None
    # Rule of 3
    new_quantities = []
    adjusted_invoice = const.DECIMAL_ZERO
    last_index = purchase_counter - 1
    for index in range(purchase_counter):
        if index == last_index:
            # The last purchase absorbs the rounding residue
            if unit_prices[index] == const.DECIMAL_ZERO:
                quantity_invoiced = const.DECIMAL_ZERO
            else:
                delta = target - adjusted_invoice
                quantity_invoiced = (delta / unit_prices[index]).quantize(
                    const.RoundUpTo.FOUR_DECIMALS
                )
        else:
            quantity_invoiced = (quantities[index] * ratio).quantize(
                const.RoundUpTo.FOUR_DECIMALS
            )
            adjusted_invoice += (quantity_invoiced * unit_prices[index]).quantize(
                const.RoundUpTo.TWO_DECIMALS
            )
        new_quantities.append(quantity_invoiced)
    return new_quantities


def get_recurrence_dates(first_date, recurrences):
    dates = []
    # d_start = first_date
    # dt_start = new_datetime(d_start)
    # dt_end = new_datetime(d_start + datetime.timedelta(days=const.ONE_YEAR))
    # occurrences = recurrences.between(dt_start, dt_end, dtstart=dt_start, inc=True)
    # occurrences = recurrences.occurrences()
    for occurrence in recurrences.occurrences():
        dates.append(occurrence.date())
    return dates


def round_gov_be(number):
    """Round according to Belgian market regulations
    http://economie.fgov.be/fr/entreprises/reglementation_de_marche/Pratiques_commerce/bienarrondir/
    If the total amount to be paid ends with 1 or 2 cents, it is rounded down to 0.00 euro.
    If the total amount to be paid ends with 3, 4, 6 or 7 cents, it is rounded to 0.05 euro.
    If the total amount to be paid ends with 8 or 9 cents, it is rounded up to 0.10 euro.
    """
    return (number / const.DECIMAL_0_05).quantize(
        const.DECIMAL_ONE, rounding=ROUND_HALF_UP
    ) * const.DECIMAL_0_05


def round_tva(number):
    return number.quantize(const.RoundUpTo.THREE_DECIMALS)
