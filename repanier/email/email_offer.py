from collections import defaultdict
from datetime import timedelta
from email.mime.image import MIMEImage
import logging

from django.conf import settings
from django.template import Context as TemplateContext, Template
from django.urls import reverse
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from repanier import apps
from repanier.const import EmailDeliveryStatus, EmailNature, OrderUnit
from repanier.email.email import RepanierEmail
from repanier.models.customer import Customer
from repanier.models.emaillog import EmailLog
from repanier.models.offeritem import OfferItemReadOnly
from repanier.models.permanence import Permanence
from repanier.models.permanence_reminder import PermanenceReminder
from repanier.models.permanenceboard import PermanenceBoard
from repanier.models.purchase import Purchase
from repanier.models.staff import Staff

logger = logging.getLogger(__name__)


def _attach_permanence_picture(email, permanence):
    if permanence.picture:
        with open(settings.MEDIA_ROOT / permanence.picture.name, "rb") as fp:
            msg_image = MIMEImage(fp.read(), name="repanier.jpg")
            # One Content-ID per permanence so merged mails can reference
            # several pictures without collision.
            msg_image.add_header("Content-ID", "<id%d>" % permanence.id)
            email.attach(msg_image)


def _get_roles_by_customer(permanence_id):
    roles_by_customer = defaultdict(list)
    for board in (
        PermanenceBoard.objects.filter(
            permanence_id=permanence_id,
            customer__isnull=False,
        )
        .select_related("permanence_role")
        .order_by("permanence_role__tree_id", "permanence_role__lft")
    ):
        roles_by_customer[board.customer_id].append(str(board.permanence_role))
    return roles_by_customer


def _build_board_task_notice(roles, exports_button_html="", at_closing=False):
    if not roles:
        return ""
    roles_label = ", ".join(roles)
    button_html = ""
    if exports_button_html:
        button_html = format_html(
            '<p style="margin: 10px 0 0 0;">{}</p>',
            exports_button_html,
        )
    if at_closing:
        # At closing, ordering is over: no "place your own order" sentence.
        body = _("Registered task(s): %(roles)s.") % {"roles": roles_label}
    else:
        body = _(
            "Registered task(s): %(roles)s. Don't forget to place your own order before closing."
        ) % {"roles": roles_label}
    return format_html(
        '<div style="margin: 16px 0; padding: 12px 16px; '
        "background-color: #fff3cd; border-left: 4px solid #ffc107; "
        'border-radius: 4px; color: #664d03;">'
        '<p style="margin: 0 0 4px 0; font-size: 0.95em;">'
        "<strong>{title}</strong>"
        "</p>"
        '<p style="margin: 0; font-size: 0.92em;">'
        "{body}"
        "</p>"
        "{button}"
        "</div>",
        title=_("Reminder: you are registered for a task for this permanence!"),
        body=body,
        button=button_html,
    )


def _filter_reader_customers(customers, roles_by_customer, config, permanence_ids=()):
    """Keep only members likely to read the opening email.

    A member is kept if he opened an opening email within the reader window
    (fed by the Brevo webhook), or as a safeguard: recent web sign-in, new
    account, registered for a task on one of these permanences, or already
    purchased on one of them. An order proves engagement with the
    permanence: at a reopening these are exactly the members who may want
    to change their order (at the first opening they are excluded anyway
    by the purchase-after-opened_on rule).
    """
    window_days = config.opening_mail_reader_window_days or 180
    reader_since = timezone.now() - timedelta(days=window_days)
    reader_ids = set(
        EmailLog.objects.filter(
            status=EmailDeliveryStatus.OPENED,
            nature=EmailNature.OPENING,
            created_at__gte=reader_since,
        ).values_list("customer_id", flat=True)
    )
    purchaser_ids = set()
    if permanence_ids:
        purchaser_ids = set(
            Purchase.objects.filter(permanence_id__in=permanence_ids).values_list(
                "customer_id", flat=True
            )
        )
    active_since = timezone.now() - timedelta(days=60)
    new_since = timezone.now() - timedelta(days=90)
    kept = []
    for customer in customers:
        if (
            customer.id in reader_ids
            or roles_by_customer.get(customer.id)
            or customer.id in purchaser_ids
            or (customer.user.last_login and customer.user.last_login >= active_since)
            or customer.user.date_joined >= new_since
        ):
            kept.append(customer)
    return kept


def _ensure_placeholder(src, name):
    # Placeholders (tags) are optional: if a placeholder is missing from the
    # template, the corresponding block is placed by default before the
    # signature (or at the end of the template if there is no signature).
    # A group can move a block by putting its placeholder elsewhere.
    if ("{{ %s }}" % name) in src or ("{{%s}}" % name) in src:
        return src
    if "{{ signature }}" in src:
        return src.replace("{{ signature }}", "{{ %s }}\n{{ signature }}" % name)
    if "{{signature}}" in src:
        return src.replace("{{signature}}", "{{%s}}\n{{signature}}" % name)
    return src + "\n{{ %s }}" % name


def _permanence_offer_context(permanence, base_url):
    """Pre-compute the per-permanence values used to render one offer block."""
    from repanier.xlsx.export_file import exports_link_html

    offer_description = permanence.offer_description_v2
    offer_producer = ", ".join(
        [p.short_profile_name for p in permanence.producers.all()]
    )
    qs = OfferItemReadOnly.objects.filter(
        permanence_id=permanence.id,
        is_active=True,
        order_unit__lt=OrderUnit.DEPOSIT,
    ).order_by("preparation_sort_order_v2")
    offer_detail = "<ul>{}</ul>".format(
        "".join(
            "<li>{producer}, {product}</li>".format(
                producer=o.producer.short_profile_name,
                product=o.get_long_name_with_customer_price(),
            )
            for o in qs
        ),
    )
    if permanence.picture:
        offer_description = format_html(
            """
            <hr/>
            <img
                alt="{label}" title="{label}"
                style="float: left; margin: 5px;"
                src="cid:id{cid}"/>
            <hr/>
            {body}
            """,
            label=permanence.get_permanence_display(),
            cid=permanence.id,
            body=offer_description,
        )

    closing_dt = permanence.get_automatic_closing_datetime()
    closing_label = ""
    if closing_dt is not None:
        closing_label = formats.date_format(
            timezone.localtime(closing_dt), "DATETIME_FORMAT"
        )

    permanence_link = mark_safe(
        '<a href="{}{}">{}</a>'.format(
            base_url,
            permanence.get_order_url(),
            permanence,
        )
    )
    exports_task_button_html = exports_link_html(
        permanence,
        base_url,
        _("Access the preparation lists to do my task"),
        tone="amber",
    )
    order_button_html = format_html(
        '<p style="margin: 12px 0;">'
        '<a href="{}{}" style="display: inline-block; padding: 10px 18px; '
        "background-color: #0d6efd; color: #ffffff; text-decoration: none; "
        'border-radius: 4px; font-weight: bold;">{}</a>'
        "</p>",
        base_url,
        permanence.get_order_url(),
        _("Place my order now"),
    )
    return {
        "offer_description": offer_description,
        "offer_producer": offer_producer,
        "offer_detail": offer_detail,
        "closing_dt": closing_dt,
        "closing_label": closing_label,
        "permanence_link": permanence_link,
        "exports_task_button_html": exports_task_button_html,
        "order_button_html": order_button_html,
    }


def _render_permanence_block(
    permanence,
    offer,
    template,
    has_custom_board_placeholder,
    customer,
    roles,
    order_responsible,
    base_url,
    with_signature,
):
    """Render the configured mail template for one permanence, for one member."""
    closing_dt = offer["closing_dt"]
    has_reminder_feature = (
        closing_dt is not None
        and apps.REPANIER_SETTINGS_REMINDER_HOURS_BEFORE_CLOSING > 0
    )
    if has_reminder_feature:
        # The reminder link carries a per-customer token.
        token = PermanenceReminder.make_token(permanence.id, customer.id)
        reminder_path = reverse("repanier:reminder_view", kwargs={"token": token})
        reminder_url = f"{base_url}{reminder_path}"
        reminder_link_value = mark_safe(
            format_html(
                '<div style="margin: 16px 0; padding: 12px 16px; '
                "background-color: #f8f9fa; border-left: 4px solid #198754; "
                'border-radius: 4px;">'
                '<p style="margin: 0 0 6px 0; font-size: 0.95em;">'
                "<strong>{closing_title} :</strong> {closing}"
                "</p>"
                '<p style="margin: 0 0 10px 0; font-size: 0.92em; color: #495057;">'
                "{reassurance}"
                "</p>"
                '<p style="margin: 0 0 6px 0;">'
                '<a href="{url}" style="display: inline-block; padding: 9px 16px; '
                "background-color: #198754; color: #ffffff; text-decoration: none; "
                'border-radius: 4px; font-weight: bold;">'
                "{cta}"
                "</a>"
                "</p>"
                "</div>",
                closing_title=_("Order closing"),
                closing=offer["closing_label"],
                reassurance=_(
                    "Short on time today? "
                    "We will only remind you if you have not placed an order yet."
                ),
                url=reminder_url,
                cta=_("Remind me before orders close (if I have not ordered)"),
            )
        )
        # The order button takes the exports_link slot when the reminder
        # feature is on, so the order button always appears exactly once.
        exports_link_value = mark_safe(offer["order_button_html"])
    else:
        reminder_link_value = mark_safe(offer["order_button_html"])
        exports_link_value = ""

    board_notice_html = _build_board_task_notice(
        roles,
        exports_button_html=offer["exports_task_button_html"] if roles else "",
    )
    context = TemplateContext(
        {
            "permanence_link": offer["permanence_link"],
            "exports_link": exports_link_value,
            "offer_description": mark_safe(offer["offer_description"]),
            "offer_detail": mark_safe(offer["offer_detail"]),
            "offer_recent_detail": mark_safe(permanence.get_new_products),
            "offer_producer": offer["offer_producer"],
            "closing_datetime": offer["closing_label"],
            "reminder_link": reminder_link_value,
            "permanence_board_reminder": mark_safe(board_notice_html),
            "signature": order_responsible["html_signature"] if with_signature else "",
        }
    )
    html_body = template.render(context)
    if board_notice_html and not has_custom_board_placeholder:
        html_body = f"{board_notice_html}{html_body}"
    return html_body


def send_open_order(permanence_id):
    """Send the opening mail for a single permanence."""
    send_open_orders([permanence_id])


def send_open_orders(permanence_ids):
    """Send the opening mail for one or more permanences.

    Permanences sharing the same mail slot are merged into a single mail per
    member: each member receives one mail with one block per permanence he is
    eligible for.

    A member is eligible for a permanence when he is subscribed, may order,
    is not the buying group itself, passes the reader filter, and has no
    purchase on this permanence updated after the last opening of the
    permanence (opened_on): he already saw the current offer, the mail would
    be useless to him.
    """
    permanences = list(
        Permanence.objects.filter(id__in=permanence_ids).order_by(
            "permanence_date", "id"
        )
    )
    if not permanences:
        logger.warning("send_open_orders: no permanence for ids %s", permanence_ids)
        return
    config = apps.REPANIER_SETTINGS_CONFIG
    order_responsible = Staff.get_or_create_order_responsible()
    base_url = "https://{}".format(settings.ALLOWED_HOSTS[0])

    customers = list(
        Customer.objects.filter(
            represent_this_buyinggroup=False,
            may_order=True,
        ).select_related("user")
    )
    roles_by_permanence = {p.id: _get_roles_by_customer(p.id) for p in permanences}
    all_roles = defaultdict(list)
    for roles in roles_by_permanence.values():
        for customer_id, role_list in roles.items():
            all_roles[customer_id].extend(role_list)
    if config.opening_mail_only_to_readers:
        before = len(customers)
        customers = _filter_reader_customers(
            customers, all_roles, config, permanence_ids=[p.id for p in permanences]
        )
        logger.info(
            "send_open_orders %s: %s/%s recipients after reader filter",
            permanence_ids,
            len(customers),
            before,
        )

    # Members who ordered since the last opening already saw the current
    # offer: no mail for them on that permanence.
    excluded = set()
    for permanence in permanences:
        if permanence.opened_on is None:
            continue
        excluded.update(
            Purchase.objects.filter(
                permanence_id=permanence.id,
                is_updated_on__gt=permanence.opened_on,
            ).values_list("permanence_id", "customer_id")
        )
    if excluded:
        logger.info(
            "send_open_orders %s: %s member/permanence pairs excluded "
            "(purchase after the last opening)",
            permanence_ids,
            len(excluded),
        )

    offer_customer_mail = config.offer_customer_mail_v2
    # Default order: order button, then reminder block, then signature.
    offer_customer_mail = _ensure_placeholder(offer_customer_mail, "exports_link")
    offer_customer_mail = _ensure_placeholder(offer_customer_mail, "reminder_link")
    offer_customer_mail = _ensure_placeholder(offer_customer_mail, "signature")
    template = Template(offer_customer_mail)
    has_custom_board_placeholder = (
        "{{ permanence_board_reminder }}" in offer_customer_mail
        or "{{permanence_board_reminder}}" in offer_customer_mail
    )
    offers = {p.id: _permanence_offer_context(p, base_url) for p in permanences}

    for customer in customers:
        mailed = [p for p in permanences if (p.id, customer.id) not in excluded]
        if not mailed:
            continue
        if len(mailed) > 1:
            # A mail merging several permanences gets a plural subject.
            subject = "{} - {}".format(
                settings.REPANIER_SETTINGS_GROUP_NAME, _("Several orders are now open")
            )
        else:
            subject = "{} - {}".format(settings.REPANIER_SETTINGS_GROUP_NAME, mailed[0])
        blocks = []
        for index, permanence in enumerate(mailed):
            roles = roles_by_permanence[permanence.id].get(customer.id)
            blocks.append(
                _render_permanence_block(
                    permanence,
                    offers[permanence.id],
                    template,
                    has_custom_board_placeholder,
                    customer,
                    roles,
                    order_responsible,
                    base_url,
                    with_signature=(index == len(mailed) - 1),
                )
            )
        email = RepanierEmail(
            email_nature=EmailNature.OPENING,
            permanences=mailed,
            subject=subject,
            # "\n\n" between blocks: one blank line between two permanences
            # in the plain-text part (HTML collapses the whitespace anyway).
            html_body="\n\n".join(blocks),
            to=[customer.user.email],
            show_customer_may_unsubscribe=True,
        )
        for permanence in mailed:
            _attach_permanence_picture(email, permanence)
        email.send_email()
