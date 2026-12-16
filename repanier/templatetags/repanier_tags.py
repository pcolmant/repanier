from django import template
from django.conf import settings
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _

from repanier.const import (
    EMPTY_STRING,
    DECIMAL_ZERO,
    RoundUpTo,
    SaleStatus,
)
from repanier.models import Permanence
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice, ProducerInvoice
from repanier.models.permanenceboard import PermanenceBoard
from repanier.tools import (
    my_basket,
    sboolean,
    sint,
    get_str_selected_value,
    get_request_expired_reservations,
    get_request_liked_product_ids,
    get_request_open_producer_ids,
    get_request_purchase_map,
)
from repanier.fields.RepanierMoneyField import RepanierMoney

register = template.Library()


@register.simple_tag(takes_context=False)
def repanier_admins(*args, **kwargs):
    return mark_safe(
        ", ".join(
            [
                '{0} <a href="mailto:{1}">{1}</a>'.format(admin[0], admin[1])
                for admin in settings.ADMINS
            ]
        )
    )


def basket_toggle_url(request, permanence_id) -> str:
    """The basket shortcut href: on the plain order screen it leads to
    the basket screen, and on the basket screen it comes back to the
    plain order screen."""
    p_permanence_id = sint(permanence_id)
    if p_permanence_id <= 0:
        return EMPTY_STRING
    order_path = reverse("repanier:order_view", args=(p_permanence_id,))
    if request.path == order_path and sboolean(request.GET.get("is_basket", False)):
        return order_path
    return f"{order_path}?is_basket=yes"


@register.simple_tag(takes_context=True)
def repanier_basket_url(context, permanence_id=0):
    """Same toggle for the other basket shortcuts of the layout (the
    mobile amount button of the navbar)."""
    return basket_toggle_url(context["request"], permanence_id)


@register.simple_tag(takes_context=True)
def repanier_user(context, *args, **kwargs):
    from repanier.apps import REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO

    request = context["request"]
    user = request.user
    p_permanence_id = sint(kwargs.get("permanence_id", 0))
    # The basket shortcut toggles: on the plain order screen it leads to
    # the basket screen, and on the basket screen it comes back to the
    # plain order screen.
    basket_url = None
    basket_html = None
    history_url = None
    basket_permanence_id = p_permanence_id
    if user.is_authenticated and user.customer_id is not None:
        customer_invoice = None
        if p_permanence_id > 0:
            # The order screens pass their permanence, and the member
            # basket screens (invoice, history) receive it as a third
            # URL segment: the basket follows the permanence he came
            # from. Render the content server-side: the navbar shows
            # the real amount from the first paint, no empty-then-filled
            # flash waiting for the AJAX fragment.
            customer_invoice = CustomerInvoice.objects.filter(
                permanence_id=p_permanence_id, customer_id=user.customer_id
            ).first()
            if customer_invoice is not None and customer_invoice.status <= SaleStatus.SEND:
                basket_html = mark_safe(
                    my_basket(
                        customer_invoice.is_order_confirm_send,
                        customer_invoice.get_total_price_with_tax(),
                    )["#my_basket"]
                )
        # The history link carries the permanence along, so the member
        # keeps the basket of the order screen he came from while
        # browsing his baskets.
        if basket_permanence_id > 0:
            history_url = reverse(
                "repanier:customer_history_view",
                args=(user.customer_id, basket_permanence_id),
            )
        else:
            history_url = reverse(
                "repanier:customer_history_view", args=(user.customer_id,)
            )
    if basket_permanence_id > 0:
        basket_url = basket_toggle_url(request, basket_permanence_id)
    # A real amount computed server-side is shown at once; the neutral
    # placeholder stays hidden until the order screens reveal it (their
    # cart JS also fills the real amount).
    basket_visible = basket_html is not None
    if basket_html is None:
        # Neutral placeholder (cart and zero amount) with the same
        # markup as the AJAX fragment.
        basket_html = mark_safe(my_basket(False, RepanierMoney(DECIMAL_ZERO))["#my_basket"])
    return render_to_string(
        "repanier/user_menu.html",
        {
            "user": user,
            "user_label": user_display_name(user),
            "permanence_id": p_permanence_id,
            "basket_url": basket_url,
            "basket_html": basket_html,
            "basket_visible": basket_visible,
            "history_url": history_url,
            "display_who_is_who": REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO,
            # Same query as before: only customers see their balance in the menu
            "my_balance": (
                history_label(request)
                if user.is_authenticated and user.customer_id is not None
                else None
            ),
        },
        request=request,
    )


def user_display_name(user) -> str:
    """The label of the user menu toggle: the navbar stays short.

    The display identity of a member is his short name, but some
    members pick a "short" name longer than their e-mail address -
    the shorter label wins. A staff connected under one of his
    responsibilities always carries his name: the roles identify by
    name, whoever long it is. Without a customer account, the label
    falls back on the e-mail address, keeping only the part before
    the @: the domain buys nothing in a navbar.

    Attached by RepanierAuthBackend on every authenticated user,
    customer_id is None for a staff without customer account.
    """
    if not user.is_authenticated:
        return EMPTY_STRING
    username = user.username or EMPTY_STRING
    customer = None
    if user.customer_id:
        customer = user.customer
    if customer is not None:
        short_basket_name = customer.short_basket_name
        if short_basket_name and (
            user.is_staff or not username or len(short_basket_name) < len(username)
        ):
            return short_basket_name
    if not username:
        return EMPTY_STRING
    return username.split("@", 1)[0] or username


def history_label(request) -> str:
    """The menu entry leading to the member history: the balance itself
    is a detail of the history screen. Distinct from the task history
    entry which lives in the same menus."""
    return "{}".format(_("Basket history"))


@register.simple_tag(takes_context=True)
def repanier_display_task(context, *args, **kwargs):
    result = EMPTY_STRING
    p_task_id = sint(kwargs.get("task_id", 0))
    if p_task_id > 0:
        permanence_board = (
            PermanenceBoard.objects.filter(id=p_task_id)
            .select_related("permanence_role")
            .first()
        )
        if permanence_board is not None:
            # The request travels into the card context so that the
            # extension panels of the task_item slot (rendered by
            # display_task.html) can build their links.
            request = context.get("request")
            if permanence_board.permanence_role.customers_may_register:
                result = render_to_string(
                    "repanier/display_task.html",
                    {
                        "role_name": permanence_board.permanence_role,
                        "bold": False,
                        "request": request,
                    },
                )
            else:
                result = render_to_string(
                    "repanier/display_task.html",
                    {
                        "role_name": permanence_board.permanence_role,
                        "bold": True,
                        "request": request,
                    },
                )
    # The template emits HTML (<p><b>…) and the extension panels of the
    # task_item slot return markup: the whole fragment is safe.
    return mark_safe(result)


@register.simple_tag(takes_context=True)
def repanier_select_task(context, *args, **kwargs):
    request = context["request"]
    user = request.user
    result = EMPTY_STRING
    customer = Customer.can_place_an_order.filter(user_id=user.id).first()
    if customer is not None:
        p_task_id = sint(kwargs.get("task_id", 0))
        if p_task_id > 0:
            permanence_board = (
                PermanenceBoard.objects.filter(id=p_task_id)
                .select_related("customer", "permanence_role", "permanence")
                .first()
            )
            if permanence_board is not None:
                # Same display rules as the ajax view: one shared renderer.
                from repanier.views.task_form_ajax import _render_task_select

                result = _render_task_select(customer, permanence_board)
    return result


@register.simple_tag(takes_context=True)
def repanier_btn_like(context, *args, **kwargs):
    request = context["request"]
    user_id = request.user.id
    offer_item = kwargs.get("offer_item", None)
    return render_to_string(
        "repanier/btn_like.html",
        {
            "offer_item_id": offer_item.id,
            # One grouped query per screen, memoized on the request.
            "is_liked": offer_item.product_id
            in get_request_liked_product_ids(request, user_id),
        },
    )


def bootstrap_offer_item(offer_item, user, request=None):
    # One grouped query per screen, memoized on the request: the member's
    # purchases of this permanence, keyed by offer item.
    purchase = None
    if request is not None and user.customer_id is not None:
        purchase = get_request_purchase_map(
            request, offer_item.permanence_id, user.customer_id
        ).get(offer_item.id)
    expired_delta = DECIMAL_ZERO
    if request is not None and purchase is not None:
        # One grouped query per screen, memoized on the request: the
        # expired unconfirmed reservations of the other members no
        # longer block the stock.
        _, expired_reservations = get_request_expired_reservations(
            request, offer_item.permanence_id, user.customer_id
        )
        expired_delta = expired_reservations.get(offer_item.id, DECIMAL_ZERO)
    if purchase is not None:
        is_open = purchase.status == SaleStatus.OPENED
        price_list_multiplier = offer_item.get_price_list_multiplier(
            purchase.customer_invoice
        )
        customer_unit_price = offer_item.get_customer_unit_price(price_list_multiplier)
        unit_deposit = offer_item.get_unit_deposit()
        unit_price_amount = (customer_unit_price + unit_deposit).quantize(
            RoundUpTo.TWO_DECIMALS
        )
        str = get_str_selected_value(
            offer_item,
            purchase.quantity_ordered,
            unit_price_amount=unit_price_amount,
            is_open=is_open,
            expired_delta=expired_delta,
        )
    else:
        # One grouped query per screen, memoized on the request: the
        # producers whose invoice of this permanence is still open.
        if request is not None:
            is_open = (
                offer_item.producer_id
                in get_request_open_producer_ids(request, offer_item.permanence_id)
            )
        else:
            is_open = ProducerInvoice.objects.filter(
                permanence__offeritem=offer_item.id,
                producer__offeritem=offer_item.id,
                status=SaleStatus.OPENED,
            ).exists()
        str = get_str_selected_value(
            offer_item, DECIMAL_ZERO, DECIMAL_ZERO, is_open=is_open
        )
    return str, is_open



@register.inclusion_tag('repanier/bootstrap5_quantity_dropdown.html', takes_context=True)
def repanier_custom_quantity_dropdown(context, offer_item):
    """
    Bootstrap 5 custom dropdown for quantity selection.
    Replaces native select to fix iOS compatibility issues.
    Uses a dropdown menu with quantity options that triggers order_ajax on selection.
    """
    request = context["request"]
    user = request.user

    str_current_qty, is_open = bootstrap_offer_item(offer_item, user, request=request)

    return {
        'offer_item_id': str(offer_item.id),
        'current_qty': str_current_qty,
        'is_open': is_open,
        # Propagate the basket flag to the dropdown so that its order_ajax
        # calls return the basket-aware confirmation box on ?is_basket=yes pages.
        'is_basket': sboolean(request.GET.get("is_basket", False)),
        'request': context.get('request'),
    }


def _get_permanence_items(request):
    from repanier.apps import REPANIER_SETTINGS_PERMANENCES_NAME
    is_anonymous = request.user.is_anonymous
    items = []

    permanence_board_set = PermanenceBoard.objects.filter(
        permanence__status__lte=SaleStatus.WAIT_FOR_INVOICED
    ).only("id")

    if permanence_board_set.exists():
        items.append({
            'title': _("Registration for tasks"),
            'url': reverse("repanier:task_view"),
            'is_separator': False,
        })
        items.append({
            'title': _("History of tasks"),
            'url': reverse("repanier:task_history_view"),
            'is_separator': False,
        })

    qs = Permanence.objects.filter(
        status__in=[SaleStatus.OPENED, SaleStatus.CLOSED, SaleStatus.SEND],
        master_permanence__isnull=True,
    ).order_by("-permanence_date", "id")

    if qs.exists() and permanence_board_set.exists():
        items.append({'is_separator': True})

    for permanence in qs:
        path = permanence.get_order_url()
        if not is_anonymous and permanence.status > SaleStatus.OPENED:
            path = path + "?is_basket=yes"

        items.append({
            'title': permanence.get_html_permanence_display(),
            'url': path,
            'is_separator': False,
        })

    return items, REPANIER_SETTINGS_PERMANENCES_NAME


@register.inclusion_tag('menu/navbar_permanence_desktop.html', takes_context=True)
def show_navbar_permanence_menu_desktop(context):
    request = context['request']
    items, permanences_name = _get_permanence_items(request)
    return {
        'items': items,
        'request': request,
        'permanences_name': permanences_name,
    }


@register.inclusion_tag('menu/navbar_permanence_mobile.html', takes_context=True)
def show_navbar_permanence_menu_mobile(context):
    return show_navbar_permanence_menu_desktop(context)


@register.inclusion_tag('menu/permanence_sidebar.html', takes_context=True)
def show_permanence_menu(context, permanence_id=0):
    request = context['request']
    p_id = str(permanence_id)
    items, _ = _get_permanence_items(request)

    explicit_selection = False
    permanence_board_exists = any("task_view" in item['url'] for item in items if not item.get('is_separator'))

    # Marquer l'élément sélectionné
    for item in items:
        if item.get('is_separator'):
            continue

        is_selected = False
        if p_id != "0" and f"/order/{p_id}/" in item['url']:
            is_selected = True
            explicit_selection = True
        elif p_id == "0" and (item['url'] == request.get_full_path() or item['url'] == request.path):
            is_selected = True
            explicit_selection = True
        elif p_id == "0" and "task_view" in item['url'] and "task-view" in request.path:
            is_selected = True
            explicit_selection = True

        item['selected'] = is_selected

    # Sélection par défaut si rien n'est explicitement sélectionné
    if not explicit_selection and items:
        non_sep_items = [i for i in items if not i.get('is_separator')]
        if non_sep_items:
            if not permanence_board_exists:
                non_sep_items[0]['selected'] = True
            elif p_id != "0":
                for item in non_sep_items:
                    if f"/order/{p_id}/" in item['url']:
                        item['selected'] = True

    return {
        'items': items,
        'request': request,
        'my_balance': mark_safe(history_label(request)),
        # The history link carries the permanence being browsed, so the
        # navbar basket keeps following it on the member basket screens.
        'history_url': (
            reverse(
                "repanier:customer_history_view",
                args=(request.user.customer_id, permanence_id),
            )
            if request.user.is_authenticated
            and request.user.customer_id
            and permanence_id > 0
            else reverse(
                "repanier:customer_history_view", args=(request.user.customer_id,)
            )
            if request.user.is_authenticated and request.user.customer_id
            else None
        ),
    }