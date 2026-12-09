import re
from io import BytesIO

from django.template import Template, Context as TemplateContext
from django.utils.translation import gettext_lazy as _
from django.utils import translation

from repanier.const import EMPTY_STRING
from repanier.const import EmailNature
from repanier.email.email import RepanierEmail, in_customer_language
from repanier.models import Producer
from repanier.models.customer import Customer
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.permanence import Permanence
from repanier.models.permanenceboard import PermanenceBoard
from repanier.models.staff import Staff
from django.conf import settings
from django.urls import reverse
from django.utils.safestring import mark_safe
import logging
from repanier.tools import payment_message
from repanier.xlsx.xlsx_order import generate_customer_xlsx, generate_producer_xlsx
from repanier.xlsx.export_tools import copy_worksheet

logger = logging.getLogger(__name__)


# @debug_parameters
def email_order(permanence_id, everything : bool=True, deliveries_id=()):
    from repanier.apps import (
        REPANIER_SETTINGS_SEND_ORDER_MAIL_TO_BOARD,
        REPANIER_SETTINGS_CONFIG,
    )

    permanence = Permanence.objects.get(id=permanence_id)
    config = REPANIER_SETTINGS_CONFIG
    filename = "{}-{}.xlsx".format(_("Order"), permanence)
    order_responsible = Staff.get_or_create_order_responsible()

    if len(deliveries_id) > 0:
        for delivery_id in deliveries_id:
            # Send a recap of the orders to the responsible
            export_order_2_1_group(
                config, delivery_id, filename, permanence, order_responsible
            )


    if not everything:
        abstract_ws = None
    else:
        # Orders send to the preparation team, to the order_responsible
        wb, abstract_ws = generate_customer_xlsx(
            permanence=permanence, deliveries_id=deliveries_id
        )
        if wb is not None:
            # At least one order: persist the xlsx once (shared server, no
            # attachment mailed) and send the exports page link instead.
            from repanier.xlsx.export_file import (
                exports_link_html,
                save_permanence_export,
            )

            try:
                save_permanence_export(permanence, wb, filename)
            except Exception as error_str:
                # A failing export file must not break the closing itself:
                # the staff mail is still sent; the exports page will show
                # that no list is available for this permanence.
                logger.error(
                    "save_permanence_export failed for permanence=%s: %s",
                    permanence_id,
                    error_str,
                )
            base_url = f"https://{settings.ALLOWED_HOSTS[0]}"
            exports_link = exports_link_html(
                permanence, base_url, _("Order lists (xlsx)")
            )
            # The amber button of the task block, same as in the opening mail.
            exports_task_button = exports_link_html(
                permanence,
                base_url,
                _("Access the preparation lists to do my task"),
                tone="amber",
            )
            # At least one order
            order_staff_mail = config.order_staff_mail_v2
            order_staff_mail_subject = "{} - {}".format(
                settings.REPANIER_SETTINGS_GROUP_NAME, permanence
            )

            board_composition = permanence.get_html_board_composition()

            template = Template(order_staff_mail)
            permanence_link = mark_safe(
                '<a href="https://{}{}">{}</a>'.format(
                    settings.ALLOWED_HOSTS[0],
                    permanence.get_order_url(),
                    permanence,
                )
            )
            base_context = {
                "permanence_link": permanence_link,
                "exports_link": exports_link,
                "board_composition": board_composition,
                "board_composition_and_description": board_composition,
                "signature": order_responsible["html_signature"],
            }
            context = TemplateContext(base_context)

            # Members enrolled to a task get their own closing mail, with the
            # same amber task block as the opening mail (their roles + the
            # preparation-lists button); at closing the "place your own
            # order" sentence is dropped from the block.
            if REPANIER_SETTINGS_SEND_ORDER_MAIL_TO_BOARD:
                from repanier.email.email_offer import (
                    _build_board_task_notice,
                    _get_roles_by_customer,
                )

                roles_by_customer = _get_roles_by_customer(permanence.id)
                # Any spacing inside {{ ... }} resolves the same variable in
                # Django templates: detect the placeholder with a regex.
                has_custom_board_placeholder = re.search(
                    r"\{\{\s*permanence_board_reminder\s*\}\}", order_staff_mail
                )
                # The template is rendered as configured: the block is only
                # prepended when the group did not place the placeholder
                # itself (otherwise it would appear twice).
                task_template = Template(order_staff_mail)
                seen_customer_ids = set()
                for permanence_board in PermanenceBoard.objects.filter(
                    permanence_id=permanence.id
                ).select_related("customer__user"):
                    customer = permanence_board.customer
                    if customer is None or customer.id in seen_customer_ids:
                        continue
                    seen_customer_ids.add(customer.id)
                    board_notice_html = _build_board_task_notice(
                        roles_by_customer.get(customer.id, []),
                        exports_button_html=exports_task_button,
                        at_closing=True,
                    )
                    task_context = TemplateContext(
                        {
                            **base_context,
                            "permanence_board_reminder": mark_safe(board_notice_html),
                        }
                    )
                    html_body = task_template.render(task_context)
                    if board_notice_html and not has_custom_board_placeholder:
                        html_body = f"{board_notice_html}{html_body}"
                    RepanierEmail(
                        email_nature=EmailNature.ORDER,
                        permanence=permanence,
                        subject=order_staff_mail_subject,
                        html_body=html_body,
                        to=[customer.user.email],
                    ).send_email()

            to_email = list(set(order_responsible["to_email"]))
            if to_email:
                html_body = template.render(context)
                email = RepanierEmail(
                    email_nature=EmailNature.ORDER,
                    permanence=permanence,
                    subject=order_staff_mail_subject,
                    html_body=html_body,
                    to=to_email,
                )
                email.send_email()

    # Orders send to our producers
    producer_set = Producer.objects.filter(
        permanence=permanence,
    ).prefetch_related(
        'producerinvoice_set'  # Prefetch producer invoices to avoid N+1 queries
    )
    for producer in producer_set:
        long_profile_name = (
            producer.long_profile_name
            if producer.long_profile_name is not None
            else producer.short_profile_name
        )
        wb = generate_producer_xlsx(permanence=permanence, producer=producer, wb=None)

        order_producer_mail = config.order_producer_mail_v2
        order_producer_mail_subject = "{} - {}".format(
            settings.REPANIER_SETTINGS_GROUP_NAME, permanence
        )

        template = Template(order_producer_mail)
        # The producer closing mail carries no xlsx attachment anymore:
        # the order sheet lives behind the signed, login-free download
        # link (30 days, regenerated on the fly). The button is built in
        # the producer's language, like the rest of the mail.
        context = TemplateContext(
            {
                "name": long_profile_name,
                "long_profile_name": long_profile_name,
                "order_empty": wb is None,
                "duplicate": wb is not None,
                "permanence_link": mark_safe(
                    '<a href="https://{}{}">{}</a>'.format(
                        settings.ALLOWED_HOSTS[0],
                        permanence.get_order_url(),
                        permanence,
                    )
                ),
                "signature": order_responsible["html_signature"],
            }
        )
        # The mail template held in the configuration may contain
        # {% translate %} segments: render it in the producer's language.
        # Groups still running the old "pièce jointe" wording have no
        # {{ order_download_link }} placeholder: the button is prepended
        # so the producer always sees it (same mechanism as the task
        # block of the staff mail).
        has_download_placeholder = re.search(
            r"\{\{\s*order_download_link\s*\}\}", order_producer_mail
        )
        with translation.override(producer.language):
            if wb is not None:
                from repanier.xlsx.export_file import producer_order_button_html

                context["order_download_link"] = producer_order_button_html(
                    permanence,
                    producer,
                    f"https://{settings.ALLOWED_HOSTS[0]}",
                    _("Download your order sheet (xlsx)"),
                )
            html_body = template.render(context)
            if wb is not None and not has_download_placeholder:
                download_paragraph = "<p>{}</p>".format(
                    context["order_download_link"]
                )
                html_body = "{}{}".format(download_paragraph, html_body)

        # Use prefetched invoices to avoid N+1 query
        producer_invoice = next(
            (inv for inv in producer.producerinvoice_set.all() 
             if inv.permanence_id == permanence.id),
            None
        )

        to_email = []
        send_email = False
        if (
            producer_invoice is not None
            and producer_invoice.get_total_price_with_tax()
            < producer.minimum_order_value
        ):
            html_body = "{}<br><br>{}".format(order_producer_mail_subject, html_body)
            order_producer_mail_subject = _(
                "⚠ Mail not sent to our producer {} because the minimum order value has not been reached."
            ).format(long_profile_name)
            send_email = True
        else:
            if producer.email:
                to_email.append(producer.email)
                send_email = True
            if producer.email2:
                to_email.append(producer.email2)
                send_email = True
            if producer.email3:
                to_email.append(producer.email3)
                send_email = True
        if send_email:
            goes_to_producer = bool(to_email)
            if not to_email:
                # No producer email (e.g. minimum order value not reached):
                # notify the order responsible only.
                to_email = order_responsible["to_email"]
            email = RepanierEmail(
                email_nature=EmailNature.ORDER,
                permanence=permanence,
                subject=order_producer_mail_subject,
                html_body=html_body,
                to=to_email,
                # Only mails actually addressed to the producer carry the
                # producer: the manual-resend link is meant for him.
                producer=producer if goes_to_producer else None,
            )
            if wb is not None:
                if producer.represent_this_buyinggroup and abstract_ws is not None:
                    copy_worksheet(wb, abstract_ws)

            email.send_email()


    if everything:
        # Orders send to our customers only if they don't have already received it
        customer_set = Customer.objects.filter(
            represent_this_buyinggroup=False,
            customerinvoice__is_order_confirm_send=False,
            customerinvoice__permanence_id=permanence.id,
        ).select_related(
            'user'  # Prefetch user to avoid N+1 when accessing customer.user
        ).prefetch_related(
            'customerinvoice_set',  # Prefetch invoices
            'customerinvoice_set__delivery',  # Prefetch delivery for invoices
            'customerinvoice_set__delivery__delivery_point',  # Prefetch delivery_point
            'customerinvoice_set__delivery__delivery_point__group',  # Prefetch group
            'customerinvoice_set__delivery__delivery_point__group__user',  # Prefetch group user
        )
        if len(deliveries_id) > 0:
            customer_set = customer_set.filter(
                customerinvoice__delivery_id__in=deliveries_id,
            )
        for customer in customer_set:
            export_order_2_1_customer(
                customer, filename, permanence, order_responsible
            )



def export_order_2_1_group(
    config, delivery_id, filename, permanence, order_responsible
):
    delivery_board = (
        DeliveryBoard.objects.filter(id=delivery_id)
        .exclude(delivery_point__group=None)
        .select_related(
            'delivery_point',
            'delivery_point__group',
            'delivery_point__group__user',
        )
        .first()
    )
    if delivery_board is None:
        return

    delivery_point = delivery_board.delivery_point
    group = delivery_point.group

    wb = generate_customer_xlsx(
        permanence=permanence, deliveries_id=[delivery_id], group=True
    )[0]
    if wb is not None:

        order_customer_mail = config.order_customer_mail_v2
        order_customer_mail_subject = "{} - {}".format(
            settings.REPANIER_SETTINGS_GROUP_NAME, permanence
        )

        long_basket_name = group.long_basket_name or str(group)

        template = Template(order_customer_mail)
        context = TemplateContext(
            {
                "name": long_basket_name,
                "long_basket_name": long_basket_name,  # deprecated
                "basket_name": str(group),
                "short_basket_name": str(group),  # deprecated
                "permanence_link": mark_safe(
                    '<a href="https://{}{}">{}</a>'.format(
                        settings.ALLOWED_HOSTS[0],
                        permanence.get_order_url(),
                        permanence,
                    )
                ),
                "last_balance_link": mark_safe(
                    '<a href="https://{}{}">{}</a>'.format(
                        settings.ALLOWED_HOSTS[0],
                        reverse("repanier:customer_history_view", args=(group.id,)),
                        _("History"),
                    )
                ),
                "last_balance": EMPTY_STRING,
                "order_amount": EMPTY_STRING,
                "on_hold_movement": EMPTY_STRING,
                "payment_needed": EMPTY_STRING,
                "delivery_point": delivery_point,
                "signature": order_responsible["html_signature"],
            }
        )
        html_body = template.render(context)

        to_email = [group.user.email]
        to_email = list(set(to_email + order_responsible["to_email"]))

        email = RepanierEmail(
            email_nature=EmailNature.ORDER,
            permanence=permanence,
            subject=order_customer_mail_subject,
            html_body=html_body,
            to=to_email,
        )
        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        email.attach(
            filename,
            buffer.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        email.send_email()


@in_customer_language
def export_order_2_1_customer(
    customer,
    filename,
    permanence,
    order_responsible=None,
    cancel_order=False,
):
    from repanier.apps import (
        REPANIER_SETTINGS_CONFIG,
    )

    config = REPANIER_SETTINGS_CONFIG
    # Use prefetched invoices from customer_set to avoid N+1 query
    customer_invoice = next(
        (inv for inv in customer.customerinvoice_set.all()
         if inv.permanence_id == permanence.id),
        None
    )
    if customer_invoice is not None:
        if order_responsible is None:
            order_responsible = Staff.get_or_create_order_responsible()
        # No attachment since phase 2 when the member confirmed: he
        # downloads his sealed confirmation himself (login required).
        # The closing summary sent to a NOT confirmed order (simple
        # orders mode, or unconfirmed at the closing) keeps the
        # transactional attachment: no seal, no self-download there.
        may_self_download = (
            not cancel_order and customer_invoice.is_order_confirm_send
        )
        if may_self_download:
            wb = None
        else:
            wb = generate_customer_xlsx(
                permanence=permanence, customer_invoice=customer_invoice
            )[0]
        if wb is not None or may_self_download:
            to_email = [customer.user.email]  # user is prefetched via select_related
            if customer_invoice.delivery is not None:
                delivery_point = customer_invoice.delivery  # delivery is prefetched
                if (
                    delivery_point.delivery_point.inform_customer_responsible
                    and delivery_point.delivery_point.group is not None
                ):
                    group = delivery_point.delivery_point.group  # group is prefetched
                    if group.id != customer.id:
                        to_email.append(group.user.email)  # group.user is prefetched
            else:
                delivery_point = EMPTY_STRING

            (
                customer_last_balance,
                customer_payment_needed,
                customer_order_amount,
            ) = payment_message(customer, permanence, customer_invoice)
            long_basket_name = (
                customer.long_basket_name
                if customer.long_basket_name is not None
                else customer.short_basket_name
            )
            if cancel_order:
                order_customer_mail = config.cancel_order_customer_mail_v2
                order_customer_mail_subject = "{} - {} - {}".format(
                    _("⚠ Order cancelled"),
                    settings.REPANIER_SETTINGS_GROUP_NAME,
                    permanence,
                )
            elif may_self_download:
                from repanier.models.configuration import (
                    ORDER_CONFIRMATION_MAIL_DEFAULT,
                )

                order_customer_mail = (
                    config.order_confirmation_mail_v2
                    or ORDER_CONFIRMATION_MAIL_DEFAULT
                )
                order_customer_mail_subject = "{} - {}".format(
                    settings.REPANIER_SETTINGS_GROUP_NAME, permanence
                )
            else:
                order_customer_mail = config.order_customer_mail_v2
                order_customer_mail_subject = "{} - {}".format(
                    settings.REPANIER_SETTINGS_GROUP_NAME, permanence
                )

            template = Template(order_customer_mail)
            context = TemplateContext(
                {
                    "name": long_basket_name,
                    "long_basket_name": long_basket_name,
                    "basket_name": customer.short_basket_name,
                    "short_basket_name": customer.short_basket_name,
                    "permanence_link": mark_safe(
                        '<a href="https://{}{}">{}</a>'.format(
                            settings.ALLOWED_HOSTS[0],
                            permanence.get_order_url(),
                            permanence,
                        )
                    ),
                    "confirmation_download_link": mark_safe(
                        '<a href="https://{}{}">{}</a>'.format(
                            settings.ALLOWED_HOSTS[0],
                            reverse(
                                "repanier:download_order_confirmation",
                                args=(customer_invoice.id,),
                            ),
                            _("Download my confirmation (Excel)"),
                        )
                    ),
                    "last_balance_link": mark_safe(
                        '<a href="https://{}{}">{}</a>'.format(
                            settings.ALLOWED_HOSTS[0],
                            reverse("repanier:customer_history_view", args=(customer.id,)),
                            customer_last_balance,
                        )
                    ),
                    "last_balance": mark_safe(customer_last_balance),
                    "order_amount": mark_safe(customer_order_amount),
                    "payment_needed": mark_safe(customer_payment_needed),
                    "delivery_point": delivery_point,
                    "signature": order_responsible["html_signature"],
                }
            )
            html_body = template.render(context)

            email = RepanierEmail(
                email_nature=EmailNature.ORDER_CONFIRM,
                permanence=permanence,
                subject=order_customer_mail_subject,
                html_body=html_body,
                to=to_email,
                show_customer_may_unsubscribe=False,
                send_even_if_unsubscribed=True,
            )
            if wb is not None:
                buffer = BytesIO()
                wb.save(buffer)
                buffer.seek(0)
                email.attach(
                    filename,
                    buffer.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )

            email.send_email()
