import logging
from datetime import timedelta, timezone as dt_timezone
from urllib.parse import quote

from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.checks import messages
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.template import Context as TemplateContext, Template
from django.urls import reverse_lazy, reverse, path
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from dal import autocomplete
from django.utils.translation import gettext_lazy as _

import repanier.apps
from repanier.accounting_policy import AccountingPolicy
from repanier.admin.admin_filter import AdminFilterPermanenceInPreparationStatus
from repanier.admin.background import start_background_task
from repanier.admin.forms import (
    OpenAndSendOfferForm,
    CloseAndSendOrderForm,
    GeneratePermanenceForm,
    MergePermanenceForm,
)
from repanier.admin.sale import (
    ProducerAutocomplete,
    SaleAdmin,
)
from repanier.admin.tools import (
    check_cancel_in_post,
    check_permanence,
)
from django.conf import settings
from repanier.const import EMPTY_STRING, OrderUnit, SaleStatus
from repanier.email.email import RepanierEmail
from repanier.fields.RepanierMoneyField import RepanierMoney
from repanier.middleware import add_filter
from repanier.models import Permanence, PermanenceInPreparation
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanenceboard import PermanenceBoard
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import Purchase
from repanier.models.staff import Staff
from repanier.opening_slots import (
    SLOT_HOURS,
    is_valid_slot,
    next_slot_occurrences,
    parse_slot,
)
from repanier.task import task_order
from repanier.task.task_order import open_order, close_order
from repanier.permanence_merge import PermanenceMergeError, merge_permanence
from repanier.tools import get_recurrence_dates, get_repanier_template_name, get_repanier_static_name


logger = logging.getLogger(__name__)

class PermanenceMergeAutocomplete(autocomplete.Select2QuerySetView):
    model = Permanence
    search_fields = ["short_name_v2"]

    def get_queryset(self):
        if not self.request.user.is_staff:
            return Permanence.objects.none()
        target_id = self.kwargs.get("target_id")
        target = Permanence.objects.filter(id=target_id).first()
        if target is None:
            return Permanence.objects.none()
        from django.db.models import Count

        qs = (
            Permanence.objects.filter(
                status=target.status,
                with_delivery_point=target.with_delivery_point,
                master_permanence__isnull=True,
            )
            .exclude(id=target.id)
            .annotate(child_count=Count("child_permanence"))
            .filter(child_count=0)
            .order_by("permanence_date", "id")
        )
        if self.q:
            qs = qs.filter(short_name_v2__icontains=self.q)
        return qs


@admin.register(PermanenceInPreparation)
class PermanenceInPreparationAdmin(SaleAdmin):
    list_display = (
        "get_permanence_admin_display",
        "get_row_actions",
        "get_producers_without_download",
        "get_customers_without_download",
        "get_board",
        "get_html_status_display",
    )
    change_list_url = reverse_lazy("admin:repanier_permanenceinpreparation_changelist")
    description = "offer_description_v2"
    list_filter = (AdminFilterPermanenceInPreparationStatus,)
    ordering = (
        "invoice_sort_order",
        "canceled_invoice_sort_order",
        "permanence_date",
        "id",
    )

    def has_delete_permission(self, request, obj=None):
        if obj is None:
            return False
        if request.user.is_order_manager:
            if obj.highest_status == SaleStatus.PLANNED.value:
                return True
        return False

    def has_add_permission(self, request):
        return request.user.is_order_manager

    def has_change_permission(self, request, permanence=None):
        if not request.user.is_order_manager:
            return False
        if permanence is None:
            return True
        return permanence.status == SaleStatus.PLANNED.value

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        if "automatic_closing_date" in form.base_fields:
            from datetime import datetime, timedelta

            closing_time = repanier.apps.REPANIER_SETTINGS_AUTOMATIC_CLOSING_TIME
            reminder_hours = repanier.apps.REPANIER_SETTINGS_REMINDER_HOURS_BEFORE_CLOSING
            if closing_time is not None:
                closing_str = closing_time.strftime("%H:%M")
                if reminder_hours > 0:
                    sample_dt = datetime.combine(datetime.today(), closing_time) - timedelta(
                        hours=reminder_hours
                    )
                    reminder_str = sample_dt.strftime("%H:%M")
                    form.base_fields["automatic_closing_date"].help_text = _(
                        "Orders will close automatically at %(closing)s on that day "
                        "(reminder sent %(hours)s h before, at %(reminder)s). Leave empty to close manually."
                    ) % {
                        "closing": closing_str,
                        "hours": reminder_hours,
                        "reminder": reminder_str,
                    }
                else:
                    form.base_fields["automatic_closing_date"].help_text = _(
                        "Orders will close automatically at %(closing)s on that day. Leave empty to close manually."
                    ) % {"closing": closing_str}
            else:
                form.base_fields["automatic_closing_date"].help_text = _(
                    "Configure the fixed closing time in Configuration before using automatic closing."
                )
        if obj is not None and obj.highest_status >= SaleStatus.CLOSED.value:
            base_clean = form.clean

            def clean(self_form):
                cleaned = base_clean(self_form)
                if cleaned.get("automatic_closing_date"):
                    self_form.add_error(
                        "automatic_closing_date",
                        _("Automatic closing cannot be reactivated because this permanence was already closed or sent."),
                    )
                return cleaned

            form.clean = clean
        return form

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "producer_autocomplete/",
                ProducerAutocomplete.as_view(),
                name="producer-autocomplete",
            ),
            path(
                "<int:permanence_id>/open-order/",
                self.admin_site.admin_view(self.open_order),
                name="permanence-open-order",
            ),
            path(
                "<int:permanence_id>/close-order/",
                self.admin_site.admin_view(self.close_order),
                name="permanence-close-order",
            ),
            path(
                "<int:permanence_id>/back-to-scheduled/",
                self.admin_site.admin_view(self.back_to_scheduled),
                name="permanence-back-to-scheduled",
            ),
            path(
                "<int:permanence_id>/reopen-to-scheduled/",
                self.admin_site.admin_view(self.reopen_to_scheduled),
                name="permanence-reopen-to-scheduled",
            ),
            path(
                "<int:permanence_id>/cancel-prepared/",
                self.admin_site.admin_view(self.cancel_prepared),
                name="permanence-cancel-prepared",
            ),
            path(
                "<int:permanence_id>/generate-permanence/",
                self.admin_site.admin_view(self.generate_permanence),
                name="generate-permanence",
            ),
            path(
                "<int:permanence_id>/merge-permanence/",
                self.admin_site.admin_view(self.merge_permanence),
                name="merge-permanence",
            ),
            path(
                "<int:target_id>/merge-autocomplete/",
                PermanenceMergeAutocomplete.as_view(),
                name="merge-permanence-autocomplete",
            ),
        ]
        return custom_urls + urls

    @check_cancel_in_post
    @check_permanence(SaleStatus.PLANNED)
    def open_order(self, request, permanence_id, permanence=None):
        if (
            "apply" in request.POST
            or "apply-wo-mail" in request.POST
            or "apply-slot" in request.POST
        ):
            # The confirmation screen posts "apply" plus a single radio
            # "mail_choice" ("wo-mail" or the ISO slot). The legacy button
            # names are still accepted.
            if "apply-slot" in request.POST:
                choice = request.POST.get("apply-slot")
            elif "mail_choice" in request.POST:
                choice = request.POST.get("mail_choice")
            elif "apply-wo-mail" in request.POST:
                choice = "wo-mail"
            else:
                choice = None  # legacy plain "apply": send the mail now
            send_mail = choice != "wo-mail"
            mail_slot = None
            if send_mail and choice is not None:
                mail_slot = parse_slot(choice)
                if not is_valid_slot(mail_slot):
                    user_message = _(
                        "Invalid mail slot. The order has not been opened."
                    )
                    self.message_user(request, user_message, messages.ERROR)
                    return HttpResponseRedirect(
                        self.get_redirect_to_change_list_url()
                    )
            # Set the "waiting" status synchronously, BEFORE starting the
            # background thread: the changelist rendered after the redirect
            # must already show the spinner/polling block (it is never cached).
            permanence.set_status(
                old_status=SaleStatus.PLANNED, new_status=SaleStatus.WAIT_FOR_OPEN
            )
            if mail_slot is not None:
                # Persist the slot synchronously as well: even if the server
                # crashes before/while the background thread runs, the batch
                # command will still send the opening mail at the chosen slot.
                Permanence.objects.filter(id=permanence.id).update(
                    opening_mail_slot=mail_slot,
                )
            # open_order(permanence.id, send_mail)
            start_background_task(
                f"open-order-{permanence.id}",
                open_order,
                permanence.id,
                send_mail,
                mail_slot,
            )
            user_message = _("The offers are being generated.")
            user_message_level = messages.INFO
            self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())

        template_offer_mail = []
        template_cancel_order_mail = []
        email_will_be_sent, email_will_be_sent_to = RepanierEmail.send_email_to_who()

        if email_will_be_sent:
            order_responsible = Staff.get_or_create_order_responsible()

            template = Template(
                repanier.apps.REPANIER_SETTINGS_CONFIG.offer_customer_mail_v2
            )
            offer_description = permanence.offer_description_v2
            offer_producer = ", ".join(
                [p.short_profile_name for p in permanence.producers.all()]
            )
            qs = Product.objects.filter(
                producer=permanence.producers.first(),
                is_into_offer=True,
                order_unit__lt=OrderUnit.DEPOSIT,  # Don't display technical products.
            ).order_by("long_name_v2")[:5]
            offer_detail = "<ul>{}</ul>".format(
                "".join(
                    "<li>{producer}, {product}</li>".format(
                        producer=p.producer.short_profile_name,
                        product=p.get_long_name_with_customer_price(),
                    )
                    for p in qs
                )
            )
            context = TemplateContext(
                {
                    "offer_description": mark_safe(offer_description),
                    "offer_detail": offer_detail,
                    "offer_recent_detail": offer_detail,
                    "offer_producer": offer_producer,
                    "permanence_link": mark_safe(
                        '<a href="#">{}</a>'.format(permanence)
                    ),
                    "signature": order_responsible["html_signature"],
                }
            )
            template_offer_mail.append(template.render(context))

            if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
                template = Template(
                    repanier.apps.REPANIER_SETTINGS_CONFIG.cancel_order_customer_mail_v2
                )

                context = TemplateContext(
                    {
                        "name": _("Long name"),
                        "long_basket_name": _("Long name"),
                        "basket_name": _("Short name"),
                        "short_basket_name": _("Short name"),
                        "permanence_link": mark_safe(
                            '<a href="#">{}</a>'.format(permanence)
                        ),
                        "signature": order_responsible["html_signature"],
                    }
                )
                template_cancel_order_mail.append(template.render(context))

        form = OpenAndSendOfferForm(
            initial={
                "template_offer_customer_mail": mark_safe(
                    "<br>==============<br>".join(template_offer_mail)
                ),
                "template_cancel_order_customer_mail": mark_safe(
                    "<br>==============<br>".join(template_cancel_order_mail)
                ),
            }
        )
        # The two next 8h/17h mail slots, in chronological order of their real
        # next occurrence (Europe/Brussels): at 10h -> 17h today, 8h tomorrow.
        slot_buttons = []
        if email_will_be_sent:
            now = timezone.localtime()
            for slot in next_slot_occurrences(now):
                if slot.date() == now.date():
                    day_word = _("today")
                elif slot.date() == now.date() + timedelta(days=1):
                    day_word = _("tomorrow")
                else:
                    day_word = formats.date_format(slot, "DATE_FORMAT")
                hint = (
                    _("with the first mails of the day")
                    if slot.hour == SLOT_HOURS[0]
                    else _("at a quieter moment so it is well read")
                )
                slot_buttons.append(
                    {
                        "value": slot.astimezone(dt_timezone.utc).isoformat(),
                        "label": _(
                            "Send the opening mail {day} at {time} ({hint})"
                        ).format(
                            day=day_word,
                            time=formats.time_format(slot, "TIME_FORMAT"),
                            hint=hint,
                        ),
                    }
                )
        template_name = get_repanier_template_name("admin/confirm_open_order.html")
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "action": "open_order",
                "permanence": permanence,
                "form": form,
                "email_will_be_sent": email_will_be_sent,
                "email_will_be_sent_to": email_will_be_sent_to,
                "slot_buttons": slot_buttons,
                # A reopening (highest_status beyond OPENED, back to
                # PLANNED): the note about members who already ordered
                # is only relevant then.
                "is_reopening": permanence.highest_status >= SaleStatus.OPENED,
            },
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.OPENED)
    def close_order(self, request, permanence_id, permanence=None):

        if "apply" in request.POST or "apply-wo-mail" in request.POST:
            # request.POST.get("all-deliveries") return None if not set and "on" if set
            everything = not permanence.with_delivery_point or (
                True if request.POST.get("all-deliveries") else False
            )
            deliveries_to_be_send = request.POST.getlist("deliveries", [])
            # logger.debug(
            #     "all_deliveries : {}".format(request.POST.get("all-deliveries"))
            # )
            # logger.debug("everything : {}".format(everything))
            # logger.debug("deliveries_to_be_send : {}".format(deliveries_to_be_send))
            if (
                permanence.with_delivery_point
                and not everything
                and len(deliveries_to_be_send) == 0
            ):
                user_message = _("You must select at least one delivery point.")
                user_message_level = messages.WARNING
                self.message_user(request, user_message, user_message_level)
                return HttpResponseRedirect(self.get_redirect_to_change_list_url())
            send_mail = not ("apply-wo-mail" in request.POST)
            # Set the "waiting" status synchronously, BEFORE starting the
            # background thread (see open_order above).
            permanence.set_status(
                old_status=SaleStatus.OPENED,
                new_status=SaleStatus.WAIT_FOR_CLOSED,
                everything=everything,
                deliveries_id=deliveries_to_be_send,
            )
            # close_order(permanence.id, everything, deliveries_to_be_send, send_mail)
            start_background_task(
                f"close-order-{permanence.id}",
                close_order,
                permanence.id,
                everything,
                deliveries_to_be_send,
                send_mail,
            )
            user_message = _("The orders are being sent.")
            user_message_level = messages.INFO
            self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())

        template_order_customer_mail = []
        template_order_producer_mail = []
        template_order_staff_mail = []
        email_will_be_sent, email_will_be_sent_to = RepanierEmail.send_email_to_who()
        (
            order_customer_email_will_be_sent,
            order_customer_email_will_be_sent_to,
        ) = RepanierEmail.send_email_to_who(is_email_send=True)
        (
            order_producer_email_will_be_sent,
            order_producer_email_will_be_sent_to,
        ) = RepanierEmail.send_email_to_who(is_email_send=True)
        (
            order_board_email_will_be_sent,
            order_board_email_will_be_sent_to,
        ) = RepanierEmail.send_email_to_who(
            is_email_send=repanier.apps.REPANIER_SETTINGS_SEND_ORDER_MAIL_TO_BOARD,
            board=True,
        )

        if email_will_be_sent:

            order_responsible = Staff.get_or_create_order_responsible()

            if order_customer_email_will_be_sent:
                template = Template(
                    repanier.apps.REPANIER_SETTINGS_CONFIG.order_customer_mail_v2
                )

                customer_last_balance = _(
                    "The balance of your account as of %(date)s is %(balance)s."
                ) % {
                    "date": timezone.now().strftime(settings.DJANGO_SETTINGS_DATE),
                    "balance": RepanierMoney(123.45),
                }
                customer_on_hold_movement = _(
                    "This balance does not take into account payments made after the last accounting entry (for an amount of %(bank)s), nor does it take into account orders not yet accounted (for an amount of %(other_order)s)"
                ) % {
                    "bank": RepanierMoney(123.45),
                    "other_order": RepanierMoney(123.45),
                }

                bank_account_number = repanier.apps.REPANIER_SETTINGS_BANK_ACCOUNT
                if bank_account_number is not None:
                    group_name = settings.REPANIER_SETTINGS_GROUP_NAME

                    if permanence.short_name_v2:
                        communication = "{} ({})".format(
                            _("Short name"), permanence.short_name_v2
                        )
                    else:
                        communication = _("Short name")
                    customer_payment_needed = '<font color="#bd0926">{}</font>'.format(
                        _(
                            "Please pay a prepayment of %(payment)s to the bank account %(name)s %(number)s with communication %(communication)s."
                        )
                        % {
                            "payment": RepanierMoney(123.45),
                            "name": group_name,
                            "number": bank_account_number,
                            "communication": communication,
                        }
                    )
                else:
                    customer_payment_needed = EMPTY_STRING
                context = TemplateContext(
                    {
                        "name": _("Long name"),
                        "long_basket_name": _("Long name"),
                        "basket_name": _("Short name"),
                        "short_basket_name": _("Short name"),
                        "permanence_link": mark_safe(
                            '<a href="#">{}</a>'.format(permanence)
                        ),
                        "last_balance": mark_safe(
                            '<a href="#">{}</a>'.format(customer_last_balance)
                        ),
                        "order_amount": RepanierMoney(123.45),
                        "on_hold_movement": mark_safe(customer_on_hold_movement),
                        "payment_needed": mark_safe(customer_payment_needed),
                        "delivery_point": _("Delivery point").upper(),
                        "signature": order_responsible["html_signature"],
                    }
                )

                template_order_customer_mail.append(template.render(context))

            if order_producer_email_will_be_sent:
                template = Template(
                    repanier.apps.REPANIER_SETTINGS_CONFIG.order_producer_mail_v2
                )
                context = TemplateContext(
                    {
                        "name": _("Long name"),
                        "long_profile_name": _("Long name"),
                        "order_empty": False,
                        "duplicate": True,
                        "permanence_link": format_html(
                            '<a href="#">{}</a>', permanence
                        ),
                        "signature": order_responsible["html_signature"],
                    }
                )

                template_order_producer_mail.append(template.render(context))

            if order_board_email_will_be_sent:
                board_composition = permanence.get_html_board_composition()
                template = Template(
                    repanier.apps.REPANIER_SETTINGS_CONFIG.order_staff_mail_v2
                )
                context = TemplateContext(
                    {
                        "permanence_link": format_html(
                            '<a href="#">{}</a>', permanence
                        ),
                        "board_composition": board_composition,
                        "board_composition_and_description": board_composition,
                        "signature": order_responsible["html_signature"],
                    }
                )

                template_order_staff_mail.append(template.render(context))

        form = CloseAndSendOrderForm(
            initial={
                "template_order_customer_mail": mark_safe(
                    "<br>==============<br>".join(template_order_customer_mail)
                ),
                "template_order_producer_mail": mark_safe(
                    "<br>==============<br>".join(template_order_producer_mail)
                ),
                "template_order_staff_mail": mark_safe(
                    "<br>==============<br>".join(template_order_staff_mail)
                ),
            }
        )
        if permanence.with_delivery_point:
            deliveries = DeliveryBoard.objects.filter(
                permanence_id=permanence.id,
                status__in=[SaleStatus.OPENED, SaleStatus.CLOSED],
            )
        else:
            deliveries = DeliveryBoard.objects.none()
        template_name = get_repanier_template_name("admin/confirm_close_order.html")
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "action": "close_order",
                "permanence": permanence,
                "deliveries": deliveries,
                "form": form,
                "email_will_be_sent": email_will_be_sent,
                "order_customer_email_will_be_sent_to": order_customer_email_will_be_sent_to,
                "order_producer_email_will_be_sent_to": order_producer_email_will_be_sent_to,
                "order_board_email_will_be_sent_to": order_board_email_will_be_sent_to,
            },
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.OPENED)
    def back_to_scheduled(self, request, permanence_id, permanence=None):
        if "apply" in request.POST:
            task_order.back_to_scheduled(permanence)
            user_message = _('The permanence is back to "Scheduled".')
            user_message_level = messages.INFO
            self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())
        template_name = get_repanier_template_name("admin/confirm_action.html")
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "model_verbose_name_plural": _("Offers in preparation"),
                "breadcrumb_url": self.change_list_url,
                "sub_title": _("Please confirm the action: back to scheduled"),
                "action": "back_to_scheduled",
                "permanence": permanence,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "confirmation_message": _(
                    "The confirmed orders keep their confirmation: they are re-signed on the basis of the current quantities. The members may modify their order again."
                ),
            },
        )

    @check_cancel_in_post
    @check_permanence((SaleStatus.CLOSED, SaleStatus.SEND))
    def reopen_to_scheduled(self, request, permanence_id, permanence=None):
        if "apply" in request.POST:
            old_status = permanence.status
            permanence.back_to_scheduled()
            permanence.set_status(
                old_status=old_status, new_status=SaleStatus.PLANNED, everything=True
            )
            # The confirmed orders keep their confirmation, re-signed
            # on the basis of the current quantities.
            CustomerInvoice.re_sign_all_confirmations(permanence.id)
            # A child permanence (order split at the invoicing)
            # reopened for ordering becomes an independent offer:
            # keeping the link with its booked parent would mix two
            # lifecycles and keep the reopened offer out of the member
            # menus.
            if permanence.master_permanence_id is not None:
                Permanence.objects.filter(id=permanence.id).update(
                    master_permanence=None
                )
                permanence.master_permanence = None
            DeliveryBoard.objects.filter(
                permanence_id=permanence.id
            ).update(status=SaleStatus.PLANNED, is_updated_on=timezone.now())
            Permanence.objects.filter(id=permanence.id).update(
                automatic_closing_date=None,
                reminder_sent_at=None,
            )
            user_message = _('The permanence is back to "Scheduled".')
            user_message_level = messages.INFO
            self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())
        template_name = get_repanier_template_name("admin/confirm_action.html")
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "model_verbose_name_plural": _("Offers in preparation"),
                "breadcrumb_url": self.change_list_url,
                "sub_title": _("Please confirm the action: back to scheduled"),
                "action": "reopen_to_scheduled",
                "permanence": permanence,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "warning_title": _("This operation is not usual."),
                "warning_message": _(
                    "The intention is to resume orders where they were for an offer that can be extended. "
                    "Automatic closing will be disabled for this offer. It must be closed manually."
                ),
                "confirmation_message": _(
                    "The confirmed orders keep their confirmation: they are re-signed on the basis of the current quantities. The members may modify their order again."
                )
                + (
                    " "
                    + _(
                        "This permanence is a child of a split payment chain: reopening it breaks the link with the parent permanence, it becomes an independent offer."
                    )
                    if permanence.master_permanence_id is not None
                    else ""
                ),
            },
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.PLANNED)
    def cancel_prepared(self, request, permanence_id, permanence=None):
        if "apply" in request.POST:
            permanence.cancel_prepared()
            if Permanence.objects.filter(id=permanence.id).exists():
                # Orders survive a return to scheduled: they got
                # cancelled, the way of the payment screen
                user_message = _("The permanence has been cancelled.")
            else:
                user_message = _("The permanence has been deleted.")
            user_message_level = messages.INFO
            self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())
        template_name = get_repanier_template_name(
            "admin/confirm_cancel_permanence.html"
        )
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "model_verbose_name_plural": _("Offers in preparation"),
                "action": "cancel_prepared",
                "permanence": permanence,
                # Orders placed while the permanence was opened survive
                # its return to scheduled: help the staff member spot a
                # real permanence before getting rid of a mistake.
                "orders_counter": Purchase.objects.filter(
                    permanence_id=permanence.id, quantity_ordered__gt=0
                )
                .values("customer_id")
                .distinct()
                .count(),
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            },
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.PLANNED)
    def generate_permanence(self, request, permanence_id, permanence=None):
        if "apply" in request.POST:
            form = GeneratePermanenceForm(request.POST)
            if form.is_valid():
                recurrences = form.cleaned_data["recurrences"]
                dates = get_recurrence_dates(permanence.permanence_date, recurrences)
                creation_counter = permanence.duplicate(dates)
                if creation_counter == 0:
                    user_message = _("Nothing to do.")
                elif creation_counter == 1:
                    user_message = _("{} duplicate created.").format(creation_counter)
                else:
                    user_message = _("{} duplicates created.").format(creation_counter)
                user_message_level = messages.INFO
                self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())
        else:
            form = GeneratePermanenceForm()
        template_name = get_repanier_template_name(
            "admin/confirm_generate_permanence.html"
        )
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "action": "generate_permanence",
                "permanence": permanence,
                "permanenceboard": PermanenceBoard.objects.filter(
                    permanence=permanence_id
                ).order_by("permanence_role"),
                "deliverypoint": DeliveryBoard.objects.filter(
                    permanence=permanence_id
                ).order_by("delivery_point"),
                "form": form,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            },
        )

    @check_cancel_in_post
    @check_permanence((SaleStatus.PLANNED, SaleStatus.CLOSED, SaleStatus.SEND))
    def merge_permanence(self, request, permanence_id, permanence=None):
        if "cancel" in request.POST:
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())
        if "apply" in request.POST:
            form = MergePermanenceForm(request.POST, target_permanence=permanence)
            if form.is_valid():
                source = form.cleaned_data["source_permanence"]
                try:
                    merge_permanence(permanence, source)
                except PermanenceMergeError as exc:
                    self.message_user(request, str(exc), messages.ERROR)
                    return HttpResponseRedirect(
                        add_filter(
                            reverse("admin:merge-permanence", args=[permanence.pk])
                        )
                    )
                self.message_user(
                    request,
                    _("Permanence '%(source)s' merged into '%(target)s'.")
                    % {"source": source, "target": permanence},
                    messages.INFO,
                )
                return HttpResponseRedirect(self.get_redirect_to_change_list_url())
        else:
            form = MergePermanenceForm(target_permanence=permanence)

        template_name = get_repanier_template_name(
            "admin/confirm_merge_permanence.html"
        )
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "action": "merge_permanence",
                "permanence": permanence,
                "form": form,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            },
        )

    def get_row_actions(self, permanence):
        merge_url = add_filter(
            reverse("admin:merge-permanence", args=[permanence.pk])
        )
        merge_button = format_html(
            '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-object-group"></i></a> ',
            merge_url,
            _("Merge"),
        )

        if permanence.status == SaleStatus.PLANNED.value:
            # The cancel button of a scheduled permanence carries a
            # crossed out shop: nothing has been delivered yet, the
            # action kills the event itself - unlike the cancel
            # delivery button of the closed rows, which keeps its
            # crossed out truck.
            return format_html(
                '<div class="repanier-button-row">'
                '{}'
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-retweet"></i></a> '
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-play" style="color: #32CD32;"></i></a> '
                '<a class="repanier-a-tooltip repanier-a-cancel repanier-a-cancel-prepared" href="{}" data-repanier-tooltip="{}"><span class="fa-stack fa-1x"><i class="fa-solid fa-shop fa-stack-1x" style="color:black;"></i><i style="color:Tomato" class="fas fa-ban fa-stack-2x"></i></span></a>'
                "</div>",
                merge_button,
                add_filter(reverse("admin:generate-permanence", args=[permanence.pk])),
                _("Duplicate"),
                add_filter(
                    reverse("admin:permanence-open-order", args=[permanence.pk])
                ),
                _("Open orders"),
                add_filter(
                    reverse("admin:permanence-cancel-prepared", args=[permanence.pk])
                ),
                _("Cancel this permanence"),
            )
        elif permanence.status == SaleStatus.OPENED.value:
            # Orders may already be placed: do not offer merge here to
            # avoid disturbing customers while they are ordering.
            return format_html(
                '<div class="repanier-button-row">'
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-pencil-alt"></i></a> '
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-stop" style="color: red;"></i></a> '
                "</div>",
                add_filter(
                    reverse("admin:permanence-back-to-scheduled", args=[permanence.pk])
                ),
                _("Modify the offer"),
                add_filter(
                    reverse("admin:permanence-close-order", args=[permanence.pk])
                ),
                _("Close orders"),
            )
        elif permanence.status == SaleStatus.CLOSED.value:
            reopen_url = add_filter(
                reverse("admin:permanence-reopen-to-scheduled", args=[permanence.pk])
            )
            # The archive button is offered here too (CLOSED), for every
            # accounting mode except INTERNAL_BANK; ?back= keeps the
            # user on this screen.
            archive_action = ""
            if not AccountingPolicy.is_internal_bank():
                back_url = add_filter(
                    reverse("admin:repanier_permanenceinpreparation_changelist")
                )
                archive_url = add_filter(
                    reverse("admin:permanence-archive", args=[permanence.pk])
                )
                archive_url += ("&" if "?" in archive_url else "?")
                archive_url += "back=" + quote(back_url, safe="")
                archive_action = format_html(
                    '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-archive" style="color: #32CD32;"></i></a>',
                    archive_url,
                    _("To archive"),
                )
            return format_html(
                '<div class="repanier-button-row">'
                "{}"
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-fast-backward"></i></a> '
                "{}"
                "</div>",
                merge_button,
                reopen_url,
                _("Resume orders"),
                archive_action,
            )
        elif permanence.status == SaleStatus.SEND.value:
            # Same action as the payment screen: cancel_delivery of
            # PermanenceDoneAdmin, reversible with restore_delivery. The
            # user lands back on this preparation screen, thanks to the
            # back parameter honored by the payment view.
            cancel_delivery_url = add_filter(
                reverse("admin:permanence-cancel-delivery", args=[permanence.pk])
            )
            back_url = add_filter(
                reverse("admin:repanier_permanenceinpreparation_changelist")
            )
            cancel_delivery_url += ("&" if "?" in cancel_delivery_url else "?")
            cancel_delivery_url += "back=" + quote(back_url, safe="")
            reopen_url = add_filter(
                reverse("admin:permanence-reopen-to-scheduled", args=[permanence.pk])
            )
            # The archive button of the payment screen comes here too
            # (SEND), for every accounting mode except INTERNAL_BANK, and
            # sends the user back to this screen as well.
            archive_action = ""
            if not AccountingPolicy.is_internal_bank():
                archive_url = add_filter(
                    reverse("admin:permanence-archive", args=[permanence.pk])
                )
                archive_url += ("&" if "?" in archive_url else "?")
                archive_url += "back=" + quote(back_url, safe="")
                archive_action = format_html(
                    '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-archive" style="color: #32CD32;"></i></a>',
                    archive_url,
                    _("To archive"),
                )
            return format_html(
                '<div class="repanier-button-row">'
                "{}"
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-fast-backward"></i></a> '
                '<a class="repanier-a-tooltip repanier-a-cancel repanier-a-cancel-prepared" href="{}" data-repanier-tooltip="{}"><span class="fa-stack fa-1x"><i class="fas fa-truck fa-stack-1x" style="color:black;"></i><i style="color:Tomato" class="fas fa-ban fa-stack-2x"></i></span></a>'
                "{}"
                "</div>",
                merge_button,
                reopen_url,
                _("Resume orders"),
                cancel_delivery_url,
                _("Cancel the delivery"),
                archive_action,
            )
        return EMPTY_STRING

    get_row_actions.short_description = EMPTY_STRING

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(status__lte=SaleStatus.SEND.value)

    class Media:
        js = (
            "admin/js/jquery.init.js",
        )