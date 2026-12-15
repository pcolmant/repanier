import datetime as dt_module
from datetime import datetime, timedelta
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import models
from django.db import transaction, connection
from django.db.models import F, Sum, DecimalField
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import formats, timezone
from django.utils import translation
from django.utils.functional import cached_property
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _
from djangocms_text_ckeditor.fields import HTMLField
from menus.menu_pool import menu_pool

from repanier import apps
from repanier.accounting_policy import AccountingPolicy
from repanier.const import (
    BankAccountBusinessReason, BankMovement, DECIMAL_ZERO, EMPTY_STRING, OrderUnit,
    REPANIER_MONEY_ZERO, RoundUpTo, SaleStatus
)
from repanier.fields.RepanierMoneyField import RepanierMoney
from repanier.middleware import add_filter
from repanier.models.bankaccount import BankAccount
from repanier.models.customer import Customer
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.invoice import (
    CustomerInvoice,
    CustomerProducerInvoice,
    ProducerInvoice,
)
from repanier.models.offeritem import OfferItem, OfferItemReadOnly
from repanier.models.permanenceboard import PermanenceBoard
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.picture.const import SIZE_L
from repanier.picture.fields import RepanierPictureField
from repanier.tools import (
    cap,
    create_or_update_one_purchase,
    debug_parameters,
)

logger = logging.getLogger(__name__)

refresh_status = [
    SaleStatus.WAIT_FOR_OPEN,
    SaleStatus.WAIT_FOR_CLOSED,
    SaleStatus.CLOSED,
    SaleStatus.WAIT_FOR_SEND,
    SaleStatus.WAIT_FOR_INVOICED,
]


class Permanence(models.Model):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._initial_automatic_closing_date = self.automatic_closing_date

    short_name_v2 = models.CharField(_("Offer name"), max_length=50, blank=True)
    offer_description_v2 = HTMLField(
        _("Offer description"),
        configuration="CKEDITOR_SETTINGS_MODEL2",
        help_text=_(
            "This message is sent by mail to all customers when opening the order or on top."
        ),
        blank=True,
        default=EMPTY_STRING,
    )
    invoice_description_v2 = HTMLField(
        _("Accounting entry description"),
        configuration="CKEDITOR_SETTINGS_MODEL2",
        help_text=_(
            "When orders are closed, this e-mail is sent to customers who have placed an order"
        ),
        blank=True,
        default=EMPTY_STRING,
    )

    status = models.CharField(
        _("Status"),
        max_length=3,
        choices=SaleStatus.choices,
        default=SaleStatus.PLANNED,
    )
    permanence_date = models.DateField(_("Date"), db_index=True)
    preparation_enabled = models.BooleanField(
        _("Enable GSM preparation"),
        default=False,
    )
    payment_date = models.DateField(
        _("Payment date"), blank=True, null=True, db_index=True
    )
    producers = models.ManyToManyField(
        "Producer", verbose_name=_("Producers"), blank=True
    )

    with_delivery_point = models.BooleanField(_("With delivery point"), default=False)
    automatic_closing_date = models.DateField(
        _("Automatic closing date"),
        blank=True,
        null=True,
        db_index=True,
    )
    reminder_sent_at = models.DateTimeField(
        _("Reminder sent on"),
        blank=True,
        null=True,
        editable=False,
    )

    is_updated_on = models.DateTimeField(_("Updated on"), auto_now=True)
    highest_status = models.CharField(
        max_length=3,
        choices=SaleStatus.choices,
        default=SaleStatus.PLANNED,
        verbose_name=_("Highest status"),
    )
    master_permanence = models.ForeignKey(
        "Permanence",
        verbose_name=_("Master permanence"),
        related_name="child_permanence",
        blank=True,
        null=True,
        default=None,
        on_delete=models.PROTECT,
        db_index=True,
    )
    invoice_sort_order = models.IntegerField(
        "Accounting entry sort order", default=None, blank=True, null=True
    )
    # canceled_invoice_sort_order is used in admin.permanence_done to display the canceled permanence in correct order
    canceled_invoice_sort_order = models.IntegerField(
        "Cancelled accounting entry sort order", default=None, blank=True, null=True
    )
    picture = RepanierPictureField(
        verbose_name=_("Picture"),
        null=True,
        blank=True,
        upload_to="permanence",
        size=SIZE_L,
    )
    gauge = models.IntegerField(default=0, editable=False)
    export_xlsx = models.CharField(
        _("Order list export (xlsx)"),
        max_length=255,
        default=EMPTY_STRING,
        blank=True,
        editable=False,
        help_text=_("Path relative to MEDIA_ROOT, generated once at closing."),
    )
    export_generated_on = models.DateTimeField(
        _("Export generated on"), null=True, blank=True, default=None, editable=False
    )
    opened_on = models.DateTimeField(
        _("Opened on"),
        null=True,
        blank=True,
        default=None,
        editable=False,
        db_index=True,
        help_text=_(
            "Timestamp of the last transition to OPENED. The opening mail goes "
            "only to members without a purchase on this permanence updated after "
            "this timestamp (they already saw the current offer)."
        ),
    )
    opening_mail_slot = models.DateTimeField(
        _("Opening mail slot"),
        null=True,
        blank=True,
        default=None,
        editable=False,
        help_text=_(
            "When set, the opening mail is not sent immediately but by "
            "send_opening_mail_batch at this 8h/17h slot (Europe/Brussels)."
        ),
    )
    opening_mail_to_purchasers_only = models.BooleanField(
        _("Opening mail to purchasers only"),
        default=False,
        editable=False,
        help_text=_(
            "Deprecated, kept for history only: no longer used to filter the "
            "opening mail. Since opened_on exists, the opening mail goes to "
            "every eligible member without a purchase updated after the last "
            "opening of the permanence."
        ),
    )

    @cached_property
    def get_producers_without_download(self):
        return self.get_producers()

    get_producers_without_download.short_description = _("Offers from")

    def get_producers(self):
        button_download = EMPTY_STRING
        if self.status == SaleStatus.PLANNED:
            producers = []
            producers_html = []
            producers_qs = list(self.producers.all())
            if producers_qs:
                changelist_url = reverse("admin:repanier_product_changelist")
                for p in producers_qs:
                    producers.append(p.short_profile_name)
                    producers_html.append(
                        '<a href="{}?producer={}">&nbsp;{}</a>'.format(
                            changelist_url,
                            p.id,
                            p.short_profile_name.replace(" ", "&nbsp;"),
                        )
                    )
        elif self.status == SaleStatus.OPENED:
            changelist_url = reverse("admin:repanier_product_changelist")
            producers = []
            producers_html = []
            for p in list(self.producers.all()):
                producers.append(p.short_profile_name)
                producers_html.append(
                    '<a href="{}?permanences={}&producer={}">{}</a>'.format(
                        changelist_url,
                        self.id,
                        p.id,
                        p.get_filter_display(self.id).replace(" ", "&nbsp;"),
                    )
                )

        elif self.status in [SaleStatus.SEND, SaleStatus.INVOICED, SaleStatus.ARCHIVED]:
            send_offeritem_changelist_url = "{}?is_filled_exact=1&".format(
                reverse("admin:repanier_offeritemsend_changelist")
            )
            send_customer_changelist_url = "{}?".format(
                reverse("admin:repanier_customersend_changelist")
            )
            # The download dot of the order-sheet link: latest download
            # of each producer on this permanence, in the local timezone.
            from repanier.models.producer_download import ProducerDownloadEvent

            latest_downloads = {}
            for event in ProducerDownloadEvent.objects.filter(
                permanence_id=self.id
            ).order_by("downloaded_at"):
                latest_downloads[event.producer_id] = event.downloaded_at
            producers = []
            producers_html = []
            group_producer = None
            group_id = None
            for pi in (
                    ProducerInvoice.objects.filter(permanence_id=self.id)
                            .select_related("producer")
                            .order_by("producer")
            ):
                if pi.status == SaleStatus.SEND:
                    if pi.producer.invoice_by_basket:
                        changelist_url = send_customer_changelist_url
                    else:
                        changelist_url = send_offeritem_changelist_url
                    # Important : no target="_blank"
                    label = "{} ({})".format(
                        pi.producer.short_profile_name, pi.get_total_price_with_tax()
                    )
                    downloaded_at = latest_downloads.get(pi.producer_id)
                    dot = EMPTY_STRING
                    if downloaded_at is not None:
                        dot = '<span class="producer-download-dot" title="{}"></span> '.format(
                            _("Downloaded on {}").format(
                                timezone.localtime(downloaded_at).strftime(
                                    "%d/%m %H:%M"
                                )
                            )
                        )
                    producers.append(label)
                    producers_html.append(
                        '{}<a href="{}permanence={}&producer={}">&nbsp;{}</a>'.format(
                            dot,
                            changelist_url,
                            self.id,
                            pi.producer_id,
                            label.replace(" ", "&nbsp;"),
                        )
                    )
                else:
                    if group_id is None:
                        group_producer = Producer.get_or_create_group()
                        group_id = group_producer.id if group_producer is not None else None
                    if pi.invoice_reference:
                        if (
                                pi.to_be_invoiced_balance != DECIMAL_ZERO
                                or pi.total_price_with_tax != DECIMAL_ZERO
                        ):
                            label = "{} ({} - {})".format(
                                pi.producer.short_profile_name,
                                (
                                    pi.get_total_price_with_tax()
                                    if pi.producer_id == group_id
                                    else pi.to_be_invoiced_balance
                                ),
                                cap(pi.invoice_reference, 15),
                            )
                        else:
                            label = "{} ({})".format(
                                pi.producer.short_profile_name,
                                cap(pi.invoice_reference, 15),
                            )
                    else:
                        if (
                                pi.to_be_invoiced_balance != DECIMAL_ZERO
                                or pi.total_price_with_tax != DECIMAL_ZERO
                        ):
                            label = "{} ({})".format(
                                pi.producer.short_profile_name,
                                (
                                    pi.get_total_price_with_tax()
                                    if pi.producer_id == group_id
                                    else pi.to_be_invoiced_balance
                                ),
                            )
                        else:
                            continue
                    # Important : target="_blank" because the invoices must be displayed without the cms_toolbar
                    # Such that they can be accessed by the producer and by the staff
                    producers.append(label)
                    producers_html.append(
                        '<a href="{}" target="_blank">{}</a>'.format(
                            reverse(
                                "repanier:producer_invoice_view",
                                args=(
                                    0,
                                    pi.producer_id,
                                ),
                            ),
                            label.replace(" ", "&nbsp;"),
                        )
                    )
        else:
            button_download = EMPTY_STRING
            producers = [
                p.short_profile_name
                for p in Producer.objects.filter(
                    producerinvoice__permanence_id=self.id
                ).only("short_profile_name")
            ]
            producers_html = producers
        len_producer = len(producers)
        if len_producer == 0:
            button_download = EMPTY_STRING
        return render_to_string(
            "repanier/permanence_producers_block.html",
            {
                "permanence_id": self.id,
                "button_download": button_download,
                "producers_html": mark_safe(", ".join(producers_html)),
            },
        )

    @cached_property
    def get_customers_without_download(self):
        return self.get_customers()

    get_customers_without_download.short_description = _("Orders from")

    def get_customers(self):
        button_add = EMPTY_STRING
        button_download = EMPTY_STRING
        if self.status in [SaleStatus.OPENED, SaleStatus.SEND]:
            changelist_url = reverse("admin:repanier_purchase_changelist")
            add_url = "{}?permanence={}".format(
                reverse("admin:repanier_purchase_add"), self.id
            )
            button_add = format_html(
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas '
                'fa-edit"></i></a> ',
                add_url,
                _("Edit purchases"),
            )
            customers = []
            customers_html = []
            delivery_save = None
            for ci in (
                    CustomerInvoice.objects.filter(permanence_id=self.id, is_group=False)
                            .select_related("customer", "delivery")
                            .order_by("delivery", "customer")
            ):
                if delivery_save != ci.delivery:
                    delivery_save = ci.delivery
                    if ci.delivery is not None:
                        customers_html.append(
                            "<br><b>{}</b>".format(ci.delivery.get_delivery_display())
                        )
                    else:
                        customers_html.append("<br><br>--")
                total_price_with_tax = ci.get_total_price_with_tax(
                    customer_charged=True
                )
                # if ci.is_order_confirm_send:
                label = "{}{} ({}) {}{}".format(
                    "<b><i>" if ci.is_group else EMPTY_STRING,
                    ci.customer.short_basket_name,
                    (
                        "-"
                        if ci.is_group or total_price_with_tax == DECIMAL_ZERO
                        else total_price_with_tax
                    ),
                    ci.get_is_order_confirm_send_display(),
                    "</i></b>" if ci.is_group else EMPTY_STRING,
                )
                # Important : no target="_blank"
                customers_html.append(
                    '<a href="{}?permanence={}&customer={}">{}</a>'.format(
                        changelist_url,
                        self.id,
                        ci.customer_id,
                        label.replace(" ", "&nbsp;"),
                    )
                )
                customers.append(label)
        elif self.status in [SaleStatus.INVOICED, SaleStatus.ARCHIVED]:
            button_download = EMPTY_STRING
            customers = []
            customers_html = []
            delivery_save = None
            display_total = True
            total_price_with_tax_save = REPANIER_MONEY_ZERO
            for ci in (
                    CustomerInvoice.objects.filter(permanence_id=self.id)
                            .select_related("customer")
                            .order_by("delivery", "is_group", "customer")
            ):
                if delivery_save != ci.delivery:
                    if delivery_save is not None and display_total:
                        customers_html.append(
                            '<a href="\043"><br><b><i>= {} ({})</i></b></a><br/>'.format(
                                (
                                    "-"
                                    if total_price_with_tax_save == DECIMAL_ZERO
                                    else total_price_with_tax_save
                                ),
                                _("Total amount"),
                            )
                        )
                    display_total = True
                    total_price_with_tax_save = REPANIER_MONEY_ZERO
                    delivery_save = ci.delivery
                    if ci.delivery is not None:
                        customers_html.append(
                            "<br><b>{}</b>".format(ci.delivery.get_delivery_display())
                        )
                    else:
                        customers_html.append("<br><br>--")
                total_price_with_tax = ci.get_total_price_with_tax(
                    customer_charged=True
                )
                if type(total_price_with_tax) == RepanierMoney:
                    total_price_with_tax_save += total_price_with_tax
                if ci.is_group:
                    display_total = False
                    label = "<b><i>= {} ({})</i></b></br>".format(
                        (
                            "-"
                            if total_price_with_tax == DECIMAL_ZERO
                            else total_price_with_tax
                        ),
                        _("Total amount"),
                    )
                else:
                    label = "{} ({}) {}".format(
                        (
                            "-"
                            if total_price_with_tax == DECIMAL_ZERO
                            else total_price_with_tax
                        ),
                        ci.customer.short_basket_name,
                        ci.get_is_order_confirm_send_display(),
                    )
                # Important : target="_blank" because the invoices must be displayed without the cms_toolbar
                # Such that they can be accessed by the customer and by the staff
                customers_html.append(
                    '<a href="{}" target="_blank">{}</a>'.format(
                        reverse(
                            "repanier:customer_invoice_view",
                            args=(
                                ci.id,
                                ci.customer_id,
                            ),
                        ),
                        label.replace(" ", "&nbsp;"),
                    )
                )
                customers.append(label)
        else:
            button_download = EMPTY_STRING
            customers = [
                c.short_basket_name
                for c in Customer.objects.filter(
                    customerinvoice__permanence_id=self.id
                ).only("short_basket_name")
            ]
            customers_html = customers
        len_customers = len(customers)
        if len_customers == 0:
            button_download = EMPTY_STRING
        return render_to_string(
            "repanier/permanence_customers_block.html",
            {
                "permanence_id": self.id,
                "button_download": button_download,
                "button_add": button_add,
                "customers_html": mark_safe(", ".join(customers_html)),
                "len_customers": len_customers,
            },
        )

    get_customers.short_description = _("Purchases by")

    def get_purchases_changelist_link(self):
        link = "{url}?permanence={pk}".format(
            url=reverse("admin:repanier_purchase_changelist"), pk=self.pk
        )

        return mark_safe(
            '<a href="{link}">{msg}</a>'.format(link=link, msg=_("Manage purchases"))
        )

    get_purchases_changelist_link.short_description = _("Manage purchases")

    @cached_property
    def get_board(self):
        permanenceboard_set = PermanenceBoard.objects.filter(
            permanence=self, permanence_role__rght=F("permanence_role__lft") + 1
        ).order_by("permanence_role__tree_id", "permanence_role__lft")
        max_board_entry = 0
        board = []
        board_html = []
        if permanenceboard_set:
            for permanenceboard_row in permanenceboard_set:
                max_board_entry += 1
                r_link = EMPTY_STRING
                r = permanenceboard_row.permanence_role
                if r:
                    r_url = add_filter(
                        reverse(
                            "admin:repanier_lut_permanencerole_change", args=(r.id,)
                        )
                    )
                    r_link = (
                            '<a href="'
                            + r_url
                            + '" target="_blank">'
                            + r.short_name_v2.replace(" ", "&nbsp;")
                            + "</a>"
                    )
                c_link = EMPTY_STRING
                c = permanenceboard_row.customer
                if c:
                    c_url = add_filter(
                        reverse("admin:repanier_customer_change", args=(c.id,))
                    )
                    c_link = (
                            '&nbsp;->&nbsp;<a href="'
                            + c_url
                            + '" target="_blank">'
                            + c.short_basket_name.replace(" ", "&nbsp;")
                            + "</a>"
                    )
                    board.append(c.short_basket_name)
                board_html.append(r_link + c_link)
        len_board = len(board)
        # At least one role is defined in the permanence board
        has_entries = len_board > 0 or max_board_entry > 0
        if len_board == max_board_entry:
            msg_len = len_board
        else:
            msg_len = "{} / {}".format(len_board, max_board_entry)
        return render_to_string(
            "repanier/permanence_board_block.html",
            {
                "permanence_id": self.id,
                "has_entries": has_entries,
                "board_html": mark_safe("<br> ".join(board_html)),
                "msg_len": msg_len,
            },
        )

    get_board.short_description = _("Tasks")

    @transaction.atomic
    # @debug_parameters
    def set_status(
            self,
            old_status: SaleStatus,
            new_status: SaleStatus,
            everything=True,
            deliveries_id=(),
            update_payment_date=False,
            payment_date=None,
    ):
        if everything:
            permanence = (
                Permanence.objects.select_for_update()
                .filter(id=self.id, status=old_status)
                .exclude(status=new_status)
                .first()
            )
        else:
            permanence = (
                Permanence.objects.select_for_update()
                .filter(id=self.id)
                .exclude(status=new_status)
                .first()
            )
        if permanence is None:
            raise ValueError

        if not everything and new_status == SaleStatus.WAIT_FOR_CLOSED:
            delivery_ids = set(deliveries_id)
            selected_deliveries = list(
                DeliveryBoard.objects.select_for_update().filter(
                    permanence_id=self.id, id__in=delivery_ids
                )
            )
            if (
                not delivery_ids
                or len(selected_deliveries) != len(delivery_ids)
                or any(
                    delivery.status != old_status
                    for delivery in selected_deliveries
                )
            ):
                raise ValueError

        if self.with_delivery_point:
            qs = DeliveryBoard.objects.filter(permanence_id=self.id).exclude(
                status=new_status
            )
            if not everything:
                qs = qs.filter(id__in=deliveries_id)
            for delivery_point in qs:
                delivery_point.set_status(new_status)
            if everything:
                # Cancel also purchases without any delivery point
                for customer_invoice in CustomerInvoice.objects.filter(
                        permanence_id=self.id, delivery_id=None
                ):
                    customer_invoice.cancel()

        if everything:
            from repanier.models.purchase import PurchaseWoReceiver

            PurchaseWoReceiver.objects.filter(permanence_id=self.id).exclude(
                status=new_status
            ).update(status=new_status)
            CustomerInvoice.objects.filter(permanence_id=self.id).update(
                status=new_status
            )
            ProducerInvoice.objects.filter(permanence_id=self.id).update(
                status=new_status
            )

            now = timezone.now().date()
            permanence.is_updated_on = self.is_updated_on = now
            permanence.status = self.status = new_status
            if self.highest_status < new_status:
                permanence.highest_status = self.highest_status = new_status
            if update_payment_date:
                if payment_date is None:
                    permanence.payment_date = self.payment_date = now
                else:
                    permanence.payment_date = self.payment_date = payment_date
        # Unlock permanence
        permanence.save()
        menu_pool.clear(all=True)
        cache.clear()

    @transaction.atomic
    def back_to_scheduled(self):
        self.producers.clear()
        producer_ids = list(
            OfferItemReadOnly.objects.filter(permanence_id=self.id, may_order=True)
            .values_list("producer_id", flat=True)
            .distinct()
        )
        for producer_id in producer_ids:
            self.producers.add(producer_id)
        OfferItemReadOnly.objects.filter(permanence_id=self.id).update(may_order=False)
        # A permanence back to scheduled must not serve a stale order list:
        # the export is regenerated at the next closing.
        Permanence.objects.filter(id=self.id).update(
            export_xlsx="", export_generated_on=None
        )
        self.export_xlsx = ""
        self.export_generated_on = None

    @transaction.atomic
    def close_order(self, everything, deliveries_id=(), send_mail=True):
        from repanier.apps import (
            REPANIER_SETTINGS_MEMBERSHIP_FEE_DURATION,
            REPANIER_SETTINGS_MEMBERSHIP_FEE,
            REPANIER_SETTINGS_MEMBERSHIP_FEE_FORCED_ON,
        )

        if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
            # Cancel unconfirmed purchases whichever the producer is
            customer_invoice_qs = CustomerInvoice.objects.filter(
                permanence_id=self.id, is_order_confirm_send=False, status=self.status
            )
            if self.with_delivery_point:
                customer_invoice_qs = customer_invoice_qs.filter(
                    delivery_id__in=deliveries_id
                )
            for customer_invoice in customer_invoice_qs:
                customer_invoice.cancel_if_unconfirmed()
        if everything:
            # Add membership fee
            if (
                    REPANIER_SETTINGS_MEMBERSHIP_FEE_DURATION > 0
                    and REPANIER_SETTINGS_MEMBERSHIP_FEE > 0
            ):
                membership_fee_product = Product.objects.filter(
                    order_unit=OrderUnit.MEMBERSHIP_FEE, is_active=True
                ).first()
                membership_fee_product.producer_unit_price = (
                    REPANIER_SETTINGS_MEMBERSHIP_FEE
                )
                # Update the prices
                membership_fee_product.save()

                forced_on = REPANIER_SETTINGS_MEMBERSHIP_FEE_FORCED_ON
                forced_membership_fee = (
                    forced_on is not None and self.permanence_date >= forced_on
                )

                customer_invoice_qs = CustomerInvoice.objects.filter(
                    permanence_id=self.id, customer_charged_id=F("customer_id")
                ).select_related("customer")
                if self.with_delivery_point:
                    customer_invoice_qs = customer_invoice_qs.filter(
                        delivery_id__in=deliveries_id
                    )
                customers_by_id = {
                    ci.customer_id: ci.customer
                    for ci in customer_invoice_qs
                    if not ci.customer.represent_this_buyinggroup
                }
                if forced_membership_fee:
                    for customer in Customer.objects.filter(
                        may_order=True,
                        represent_this_buyinggroup=False,
                        membership_fee_valid_until__lt=forced_on,
                    ):
                        customers_by_id.setdefault(customer.id, customer)

                for customer in customers_by_id.values():
                    if customer.membership_fee_valid_until < self.permanence_date:
                        customer_invoice = CustomerInvoice.get_or_create_invoice(
                            permanence_id=self.id,
                            customer_id=customer.id,
                            status=self.status,
                        )
                        # Idempotence guard (no-schema crash recovery): if this
                        # permanence already snapshotted/extended membership for this
                        # customer, do not extend it again.
                        if customer_invoice.membership_fee_valid_until_save is not None:
                            continue
                        membership_fee_offer_item = (
                            membership_fee_product.get_or_create_offer_item(self)
                        )
                        self.producers.add(membership_fee_offer_item.producer_id)
                        create_or_update_one_purchase(
                            customer_id=customer.id,
                            offer_item=membership_fee_offer_item,
                            status=SaleStatus.OPENED,
                            q_order=1,
                            batch_job=True,
                            comment=EMPTY_STRING,
                        )
                        # Snapshot the renewal date before extending it:
                        # cancel_delivery / cancel_invoice restore it,
                        # restore_delivery / a re-invoicing re-apply it
                        CustomerInvoice.objects.filter(
                            id=customer_invoice.id
                        ).update(
                            membership_fee_valid_until_save=customer.membership_fee_valid_until
                        )
                        membership_fee_valid_until = (
                            Customer.compute_membership_fee_valid_until(
                                customer.membership_fee_valid_until
                            )
                        )
                        if forced_membership_fee and membership_fee_valid_until < forced_on:
                            membership_fee_valid_until = forced_on
                        # customer.save(update_fields=['membership_fee_valid_until', ])
                        # use vvvv because ^^^^^ will call "pre_save" function which reset valid_email to None
                        Customer.objects.filter(id=customer.id).update(
                            membership_fee_valid_until=membership_fee_valid_until
                        )
        if everything or self.with_delivery_point:
            # Add deposit products to be able to return them
            customer_qs = Customer.objects.filter(
                may_order=True,
                customerinvoice__permanence_id=self.id,
                represent_this_buyinggroup=False,
            )
            if self.with_delivery_point:
                customer_qs = customer_qs.filter(
                    customerinvoice__delivery_id__in=deliveries_id
                )
            for customer in customer_qs:
                offer_item_qs = OfferItem.objects.filter(
                    permanence_id=self.id, order_unit=OrderUnit.DEPOSIT
                )
                for offer_item in offer_item_qs:
                    create_or_update_one_purchase(
                        customer_id=customer.id,
                        offer_item=offer_item,
                        status=SaleStatus.OPENED,
                        q_order=1,
                        batch_job=True,
                        comment=EMPTY_STRING,
                    )
                    create_or_update_one_purchase(
                        customer_id=customer.id,
                        offer_item=offer_item,
                        status=SaleStatus.OPENED,
                        q_order=0,
                        batch_job=True,
                        comment=EMPTY_STRING,
                    )

    def bulk_copy_ordered_to_invoiced(self):
        """Bulk-copy ordered quantities to invoiced quantities for this permanence.

        Intentional raw SQL (perf): this runs on close/send and can touch many
        purchase rows. No business model-save signals are expected here; callers
        must recalculate aggregates afterwards (see send_order()/calculate_order_amount()).
        """
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE repanier_purchase AS a SET "
                " quantity_invoiced = quantity_ordered "
                " WHERE permanence_id = %s ",
                [self.id],
            )
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE repanier_purchase AS a SET "
                " quantity_invoiced = quantity_ordered * b.order_average_weight "
                " FROM repanier_offeritem AS b "
                " WHERE a.offer_item_id = b.id "
                " AND a.permanence_id = %s "
                " AND b.order_unit = %s ",
                [self.id, OrderUnit.PC_KG.value],
            )

    def send_to_producer(self):
        # Keep backward-compatible name; implementation is intentionally SQL.
        self.bulk_copy_ordered_to_invoiced()

    @transaction.atomic
    @debug_parameters
    def invoice(self, payment_date):
        if not AccountingPolicy.manage_accounting():
            return
        from repanier.models.purchase import PurchaseWoReceiver

        latest_totals = list(
            BankAccount.objects.select_for_update()
            .filter(operation_status=BankMovement.LATEST_TOTAL)
            .order_by("-id")
        )
        if len(latest_totals) > 1:
            raise ValueError("Multiple LATEST_TOTAL bank accounts detected")
        bank_account_latest_total = latest_totals[0] if latest_totals else None
        producer_buyinggroup = Producer.get_or_create_group()
        customer_buyinggroup = Customer.get_or_create_group()
        if (
                bank_account_latest_total is None
                or producer_buyinggroup is None
                or customer_buyinggroup is None
        ):
            return
        self.set_status(
            old_status=SaleStatus.SEND, new_status=SaleStatus.WAIT_FOR_INVOICED
        )

        customer_invoice_buyinggroup = CustomerInvoice.get_or_create_invoice(
            permanence_id=self.id,
            customer_id=customer_buyinggroup.id,
            status=self.status,
        )

        # Pay the producers one after the other: when the treasurer
        # selects only a subset of the producers to be paid, the other
        # ones are moved into a child permanence (still at SEND) that
        # will be invoiced later. The branch only splits a REAL subset:
        # invoicing with every producer selected does not split, and the
        # UI never calls this method without at least one selected.
        # The ProducerInvoice of the buying group itself (created by
        # calculate_order_amount, never selectable by the treasurer) is
        # excluded from the counters: it carries the group deltas and
        # must stay at this permanence.
        producers_to_invoiced = ProducerInvoice.objects.filter(
            permanence_id=self.id,
            invoice_sort_order__isnull=True,
            producer__represent_this_buyinggroup=False,
        ).count()
        producers_not_to_invoiced = ProducerInvoice.objects.filter(
            permanence_id=self.id,
            invoice_sort_order__isnull=True,
            to_be_paid=False,
            producer__represent_this_buyinggroup=False,
        ).count()
        # A real subset: at least one not selected and at least one selected
        permanence_partially_invoiced = (
                0 < producers_not_to_invoiced < producers_to_invoiced
        )
        if permanence_partially_invoiced:
            # Move the producers not invoiced into a new permanence
            producers_to_keep = list(
                ProducerInvoice.objects.filter(
                    permanence_id=self.id,
                    invoice_sort_order__isnull=True,
                    to_be_paid=True,
                ).values_list("producer_id", flat=True)
            )
            self.producers.clear()
            self.producers.add(*producers_to_keep)
            producers_to_move = list(
                ProducerInvoice.objects.filter(
                    permanence_id=self.id,
                    invoice_sort_order__isnull=True,
                    to_be_paid=False,
                    producer__represent_this_buyinggroup=False,
                ).values_list("producer_id", flat=True)
            )
            customers_to_move = list(
                CustomerProducerInvoice.objects.filter(
                    permanence_id=self.id, producer_id__in=producers_to_move
                ).values_list("customer_id", flat=True)
            )
            new_permanence = self.create_child(SaleStatus.SEND)
            new_permanence.producers.add(*producers_to_move)
            ProducerInvoice.objects.filter(
                permanence_id=self.id, producer_id__in=producers_to_move
            ).update(permanence_id=new_permanence.id, status=SaleStatus.SEND)
            CustomerProducerInvoice.objects.filter(
                permanence_id=self.id,
                producer_id__in=producers_to_move,
                # Redundant : customer_id__in=customers_to_move
            ).update(permanence_id=new_permanence.id)
            OfferItemReadOnly.objects.filter(
                permanence_id=self.id, producer_id__in=producers_to_move
            ).update(permanence_id=new_permanence.id)

            child_pairs = []
            for old_customer_invoice in CustomerInvoice.objects.filter(
                    permanence_id=self.id, customer_id__in=customers_to_move
            ):
                new_customer_invoice = old_customer_invoice.create_child(
                    new_permanence=new_permanence
                )
                child_pairs.append((old_customer_invoice, new_customer_invoice))
                PurchaseWoReceiver.objects.filter(
                    customer_invoice_id=old_customer_invoice.id,
                    producer_id__in=producers_to_move,
                ).update(
                    permanence_id=new_permanence.id,
                    customer_invoice_id=new_customer_invoice.id,
                    status=new_permanence.status,
                )

            new_permanence.calculate_order_amount()

            # A confirmed order keeps its confirmation in its child:
            # the child may be reopened on its own, so it carries its
            # own seal, computed from its actual content (the moved
            # purchases), with the timestamp and the author inherited
            # from the confirmation of the parent order.
            for old_customer_invoice, new_customer_invoice in child_pairs:
                if old_customer_invoice.order_seal:
                    new_customer_invoice.order_confirmed_at = (
                        old_customer_invoice.order_confirmed_at
                    )
                    new_customer_invoice.order_confirmed_by = (
                        old_customer_invoice.order_confirmed_by
                    )
                    new_customer_invoice.order_seal = (
                        new_customer_invoice._compute_order_seal()
                    )
                    new_customer_invoice._record_confirmation()
                    new_customer_invoice.save(
                        update_fields=[
                            "order_confirmed_at",
                            "order_confirmed_by",
                            "order_seal",
                        ]
                    )

        self.calculate_order_amount()

        for customer_invoice in CustomerInvoice.objects.filter(permanence_id=self.id):
            # customer_invoice.calculate_order_amount()
            customer_invoice.balance = customer_invoice.previous_balance = (
                customer_invoice.customer.balance
            )
            customer_invoice.date_previous_balance = (
                customer_invoice.customer.date_balance
            )
            customer_invoice.date_balance = payment_date

            if customer_invoice.customer_id == customer_invoice.customer_charged_id:
                # ajuster la balance de celui qui paye
                # celui qui paye a droit aux réductions
                total_price_with_tax = (
                    customer_invoice.get_total_price_with_tax().amount
                )
                customer_invoice.balance.amount -= total_price_with_tax
                Customer.objects.filter(id=customer_invoice.customer_id).update(
                    date_balance=payment_date,
                    balance=F("balance") - total_price_with_tax,
                )
            else:
                # ne pas modifier sa balance car il ne paye pas
                Customer.objects.filter(id=customer_invoice.customer_id).update(
                    date_balance=payment_date
                )
            customer_invoice.save()

        for producer_invoice in ProducerInvoice.objects.filter(permanence_id=self.id):
            # producer_invoice.calculate_order_amount()
            producer_invoice.balance = producer_invoice.previous_balance = (
                producer_invoice.producer.balance
            )
            producer_invoice.date_previous_balance = (
                producer_invoice.producer.date_balance
            )
            producer_invoice.date_balance = payment_date
            total_price_with_tax = producer_invoice.get_total_price_with_tax().amount
            producer_invoice.balance.amount += total_price_with_tax
            producer_invoice.save()
            Producer.objects.filter(id=producer_invoice.producer_id).update(
                date_balance=payment_date, balance=F("balance") + total_price_with_tax
            )
            producer_invoice.save()

        # generate bank account movements

        self.generate_bank_account_movement(payment_date=payment_date)
        new_bank_latest_total = (
                bank_account_latest_total.bank_amount_in.amount
                - bank_account_latest_total.bank_amount_out.amount
        )

        # Calculate new current balance : Bank
        for bank_account in BankAccount.objects.select_for_update().filter(
                customer_invoice__isnull=True,
                producer_invoice__isnull=True,
                operation_status__in=[BankMovement.PROFIT, BankMovement.TAX],
                customer_id=customer_buyinggroup.id,
                operation_date__lte=payment_date,
        ):
            # --> This bank movement is not a real entry
            # It will not be counted into the customer_buyinggroup bank movements twice
            Customer.objects.filter(id=bank_account.customer_id).update(
                date_balance=payment_date,
                balance=F("balance")
                        + bank_account.bank_amount_in.amount
                        - bank_account.bank_amount_out.amount,
            )
            CustomerInvoice.objects.filter(
                customer_id=bank_account.customer_id, permanence_id=self.id
            ).update(
                date_balance=payment_date,
                balance=F("balance")
                        + bank_account.bank_amount_in.amount
                        - bank_account.bank_amount_out.amount,
            )
            bank_account.customer_invoice_id = customer_invoice_buyinggroup.id
            bank_account.save(update_fields=["customer_invoice"])

        for bank_account in BankAccount.objects.select_for_update().filter(
                customer_invoice__isnull=True,
                producer_invoice__isnull=True,
                customer__isnull=False,
                operation_date__lte=payment_date,
        ):

            customer_invoice = CustomerInvoice.objects.filter(
                customer_id=bank_account.customer_id, permanence_id=self.id
            ).first()
            if customer_invoice is None:
                customer_invoice = CustomerInvoice.objects.create(
                    customer_id=bank_account.customer_id,
                    permanence_id=self.id,
                    date_previous_balance=bank_account.customer.date_balance,
                    previous_balance=bank_account.customer.balance,
                    date_balance=payment_date,
                    balance=bank_account.customer.balance,
                    customer_charged_id=bank_account.customer_id,
                    transport=DECIMAL_ZERO,
                    min_transport=DECIMAL_ZERO,
                )
            bank_amount_in = bank_account.bank_amount_in.amount
            new_bank_latest_total += bank_amount_in
            bank_amount_out = bank_account.bank_amount_out.amount
            new_bank_latest_total -= bank_amount_out
            customer_invoice.date_balance = payment_date
            customer_invoice.bank_amount_in.amount += bank_amount_in
            customer_invoice.bank_amount_out.amount += bank_amount_out
            customer_invoice.balance.amount += bank_amount_in - bank_amount_out

            customer_invoice.save()
            Customer.objects.filter(id=bank_account.customer_id).update(
                date_balance=payment_date,
                balance=F("balance") + bank_amount_in - bank_amount_out,
            )
            bank_account.customer_invoice_id = customer_invoice.id
            bank_account.permanence_id = self.id
            # Automatic attachment during invoicing: the explicit-movement
            # rules target manual entry and imports, not this flow (a zero
            # total invoice is legitimate here).
            bank_account.save(skip_explicit_validation=True)

        for bank_account in BankAccount.objects.select_for_update().filter(
                customer_invoice__isnull=True,
                producer_invoice__isnull=True,
                producer__isnull=False,
                operation_date__lte=payment_date,
        ):

            producer_invoice = ProducerInvoice.objects.filter(
                producer_id=bank_account.producer_id, permanence_id=self.id
            ).first()
            if producer_invoice is None:
                producer_invoice = ProducerInvoice.objects.create(
                    producer=bank_account.producer,
                    permanence_id=self.id,
                    # price_list_multiplier=bank_account.producer.price_list_multiplier,
                    date_previous_balance=bank_account.producer.date_balance,
                    previous_balance=bank_account.producer.balance,
                    date_balance=payment_date,
                    balance=bank_account.producer.balance,
                )
            bank_amount_in = bank_account.bank_amount_in.amount
            new_bank_latest_total += bank_amount_in
            bank_amount_out = bank_account.bank_amount_out.amount
            new_bank_latest_total -= bank_amount_out
            producer_invoice.date_balance = payment_date
            producer_invoice.bank_amount_in.amount += bank_amount_in
            producer_invoice.bank_amount_out.amount += bank_amount_out
            producer_invoice.balance.amount += bank_amount_in - bank_amount_out
            producer_invoice.save()
            Producer.objects.filter(id=bank_account.producer_id).update(
                date_balance=payment_date,
                balance=F("balance") + bank_amount_in - bank_amount_out,
            )
            bank_account.permanence_id = self.id
            bank_account.producer_invoice_id = producer_invoice.id
            bank_account.save(skip_explicit_validation=True)

        # Cleanup the inert zero-total shells eventually left at the parent
        # by the split above: a fully moved customer leaves a customer
        # invoice behind. The candidate shells carry no purchase of their
        # own, no payment and no delivery fee; their total - kept accurate
        # by calculate_order_amount above, including for group invoices
        # charged via their members - is zero. Such shells never carry
        # accounting: they only pollute the customer invoice list of the
        # permanence. Real invoices, e.g. a group invoice charged with the
        # purchases of its members, have a non-zero total and stay. The
        # same rule removes the book of the site consumer account when
        # nothing is billed to it: as soon as a PROFIT, a TAX or an
        # adjustment attaches a bank movement to it, it stays.
        for customer_invoice in CustomerInvoice.objects.filter(
                permanence_id=self.id,
                transport=DECIMAL_ZERO,
                min_transport=DECIMAL_ZERO,
        ).exclude(
            purchase__isnull=False
        ).exclude(
            bankaccount__isnull=False
        ):
            if customer_invoice.get_total_price_with_tax().amount == DECIMAL_ZERO:
                customer_invoice.delete()

        # The book of the site producer follows the same rule. Re-created
        # at every calculate_order_amount, it exists to carry the group
        # deltas and the products sold by the site itself (membership
        # fees, resale). The amounts the group pays out of its own pocket
        # to cover a producer's shortfall - the producer claims or is
        # paid more than the calculated amount - book on the site CONSUMER
        # account, a bank movement attached to its book. When nothing
        # attached to the site producer book and its total - purchases
        # plus deltas - is zero, it is inert and disappears from the
        # producer invoice list of the permanence.
        for producer_invoice in ProducerInvoice.objects.filter(
                permanence_id=self.id,
                producer__represent_this_buyinggroup=True,
        ).exclude(
            purchase__isnull=False
        ).exclude(
            bankaccount__isnull=False
        ):
            if producer_invoice.get_total_price_with_tax().amount == DECIMAL_ZERO:
                producer_invoice.delete()

        # Rotate the latest-total marker. Multiple LATEST_TOTAL rows are unsafe.
        previous_latest_totals = list(
            BankAccount.objects.select_for_update()
            .filter(operation_status=BankMovement.LATEST_TOTAL)
            .order_by("-id")
        )
        if len(previous_latest_totals) != 1:
            raise ValueError("Expected exactly one LATEST_TOTAL bank account")
        BankAccount.objects.filter(id=previous_latest_totals[0].id).update(
            operation_status=BankMovement.NOT_LATEST_TOTAL
        )
        # Important : Create a new bank total for this permanence even if there is no bank movement
        bank_account = BankAccount.objects.create(
            permanence_id=self.id,
            producer=None,
            customer=None,
            operation_date=payment_date,
            operation_status=BankMovement.LATEST_TOTAL,
            operation_comment=cap(str(self), 100),
            bank_amount_in=(
                new_bank_latest_total
                if new_bank_latest_total >= DECIMAL_ZERO
                else DECIMAL_ZERO
            ),
            bank_amount_out=(
                -new_bank_latest_total
                if new_bank_latest_total < DECIMAL_ZERO
                else DECIMAL_ZERO
            ),
            customer_invoice=None,
            producer_invoice=None,
        )

        ProducerInvoice.objects.filter(permanence_id=self.id).update(
            invoice_sort_order=bank_account.id
        )
        CustomerInvoice.objects.filter(permanence_id=self.id).update(
            invoice_sort_order=bank_account.id
        )
        Permanence.objects.filter(id=self.id).update(
            invoice_sort_order=bank_account.id, canceled_invoice_sort_order=None
        )

        self.set_status(
            old_status=SaleStatus.WAIT_FOR_INVOICED,
            new_status=SaleStatus.INVOICED,
            update_payment_date=True,
            payment_date=payment_date,
        )
        # The invoicing counts the forced membership fees: re-apply the
        # extension computed at close time. A no-op in the normal flow
        # (close_order already extended the dates); it restores the
        # extension after a cancel_invoice of a previous invoicing.
        for customer_invoice in CustomerInvoice.objects.filter(
                permanence_id=self.id, membership_fee_valid_until_save__isnull=False
        ):
            customer_invoice.restore_membership_fee_extension()

    # def get_or_create_group_invoice(self, customer_buyinggroup, payment_date, status):
    #     customer_invoice_buyinggroup = CustomerInvoice.objects.filter(
    #         customer_id=customer_buyinggroup.id, permanence_id=self.id
    #     ).first()
    #     if customer_invoice_buyinggroup is None:
    #         customer_invoice_buyinggroup = CustomerInvoice.objects.create(
    #             permanence_id=self.id,
    #             customer_id=customer_buyinggroup.id,
    #             status=status,
    #             date_previous_balance=customer_buyinggroup.date_balance,
    #             previous_balance=customer_buyinggroup.balance,
    #             date_balance=payment_date,
    #             balance=customer_buyinggroup.balance,
    #             customer_charged_id=customer_buyinggroup.id,
    #             transport=DECIMAL_ZERO,
    #             min_transport=DECIMAL_ZERO,
    #             price_list_multiplier=DECIMAL_ONE,
    #         )
    #     return customer_invoice_buyinggroup

    @transaction.atomic
    def cancel_invoice(self, last_bank_account_total=None):
        # Do not trust caller-provided total: resolve/lock the real latest total.
        locked_permanence = (
            Permanence.objects.select_for_update().filter(id=self.id).first()
        )
        if locked_permanence is None:
            raise ValueError("Missing permanence")
        if locked_permanence.status != SaleStatus.INVOICED:
            raise ValueError("Per permanence can only be invoiced once")
        latest_totals = list(
            BankAccount.objects.select_for_update()
            .filter(operation_status=BankMovement.LATEST_TOTAL)
            .order_by("-id")
        )
        if len(latest_totals) != 1:
            raise ValueError("Expected exactly one LATEST_TOTAL bank account")
        latest_total = latest_totals[0]
        if latest_total.permanence_id != self.id:
            raise ValueError("Latest bank total does not match this permanence")
        # Keep backward compat for callers passing the object.
        last_bank_account_total = latest_total
        self.set_status(
            old_status=SaleStatus.INVOICED,
            new_status=SaleStatus.WAIT_FOR_CANCEL_INVOICE,
        )
        CustomerInvoice.objects.filter(permanence_id=self.id).update(
            bank_amount_in=DECIMAL_ZERO,
            bank_amount_out=DECIMAL_ZERO,
            balance=F("previous_balance"),
            date_balance=F("date_previous_balance"),
            invoice_sort_order=None,
        )
        for customer_invoice in CustomerInvoice.objects.filter(permanence_id=self.id):
            # Restore the membership renewal date extended at close time
            customer_invoice.cancel_membership_fee_extension()
            # customer = customer_invoice.customer
            # customer.balance = customer_invoice.previous_balance
            # customer.date_balance = customer_invoice.date_previous_balance
            # customer.save(update_fields=['balance', 'date_balance'])
            # use vvvv because ^^^^^ will call "pre_save" function which reset valid_email to None
            Customer.objects.filter(id=customer_invoice.customer_id).update(
                balance=customer_invoice.previous_balance,
                date_balance=customer_invoice.date_previous_balance,
            )
            BankAccount.objects.filter(customer_invoice_id=customer_invoice.id).update(
                customer_invoice=None
            )
        ProducerInvoice.objects.filter(
            permanence_id=self.id, producer__represent_this_buyinggroup=False
        ).update(
            bank_amount_in=DECIMAL_ZERO,
            bank_amount_out=DECIMAL_ZERO,
            delta_price_with_tax=DECIMAL_ZERO,
            delta_vat=DECIMAL_ZERO,
            delta_transport=DECIMAL_ZERO,
            balance=F("previous_balance"),
            date_balance=F("date_previous_balance"),
            invoice_sort_order=None,
        )
        # Important : Restore delta from delivery points added into invoice.confirm_order()
        ProducerInvoice.objects.filter(
            permanence_id=self.id, producer__represent_this_buyinggroup=True
        ).update(
            bank_amount_in=DECIMAL_ZERO,
            bank_amount_out=DECIMAL_ZERO,
            balance=F("previous_balance"),
            date_balance=F("date_previous_balance"),
            invoice_sort_order=None,
        )

        for producer_invoice in ProducerInvoice.objects.filter(permanence_id=self.id):
            Producer.objects.filter(id=producer_invoice.producer_id).update(
                balance=producer_invoice.previous_balance,
                date_balance=producer_invoice.date_previous_balance,
            )
            BankAccount.objects.all().filter(
                producer_invoice_id=producer_invoice.id
            ).update(producer_invoice=None)
        # IMPORTANT : Do not update stock when canceling
        last_bank_account_total.delete()
        bank_account = (
            BankAccount.objects.select_for_update()
            .filter(customer=None, producer=None)
            .order_by("-operation_date", "-id")
            .first()
        )
        if bank_account is not None:
            BankAccount.objects.filter(operation_status=BankMovement.LATEST_TOTAL).exclude(
                id=bank_account.id
            ).update(operation_status=BankMovement.NOT_LATEST_TOTAL)
            bank_account.operation_status = BankMovement.LATEST_TOTAL
            bank_account.save(update_fields=["operation_status"])
        # Delete also all payments recorded to producers, bank profit, bank tax
        # Delete also all compensation recorded to producers
        BankAccount.invoice_cancel_movements(self.id).delete()
        Permanence.objects.filter(id=self.id).update(
            canceled_invoice_sort_order=F("invoice_sort_order"), invoice_sort_order=None
        )
        self.set_status(
            old_status=SaleStatus.WAIT_FOR_CANCEL_INVOICE, new_status=SaleStatus.SEND
        )

    @transaction.atomic
    def cancel_delivery(self):
        self.set_status(old_status=SaleStatus.SEND, new_status=SaleStatus.CANCELLED)
        # A cancelled delivery never pays the forced membership fee:
        # restore the renewal dates extended at close time
        for customer_invoice in CustomerInvoice.objects.filter(
                permanence_id=self.id, membership_fee_valid_until_save__isnull=False
        ):
            customer_invoice.cancel_membership_fee_extension()
        bank_account = BankAccount.get_closest_to(self.permanence_date)
        if bank_account is not None:
            self.invoice_sort_order = bank_account.id
            self.save(update_fields=["invoice_sort_order"])

    def restore_delivery(self):
        """Cancel the cancellation of a delivery: back to SEND and the
        membership fees forced at close time apply again."""
        self.set_status(old_status=SaleStatus.CANCELLED, new_status=SaleStatus.SEND)
        for customer_invoice in CustomerInvoice.objects.filter(
                permanence_id=self.id, membership_fee_valid_until_save__isnull=False
        ):
            customer_invoice.restore_membership_fee_extension()

    @transaction.atomic
    def cancel_prepared(self):
        """Get rid of a permanence still in preparation (scheduled) that
        the group created by mistake.

        A permanence that went back to scheduled may still carry orders
        placed while it was opened: purchases are never deleted to get
        rid of a mistake. When orders exist the action runs the exact
        chain a careful staff member would run by hand - open the orders
        without sending any email, close them without sending any email,
        cancel the delivery - so every transition passes through the
        well tested status machinery, the cancellation stays reversible
        (see restore_delivery) and the membership fees behave as on the
        payment screen. Without any order the permanence is an empty
        shell: it is deleted for good, together with its offer items
        and its empty invoices.
        """
        from repanier.models.offeritem import OfferItem
        from repanier.models.purchase import Purchase
        from repanier.task import task_order

        if not Purchase.objects.filter(
                permanence_id=self.id, quantity_ordered__gt=0
        ).exists():
            # Nothing was ever ordered: delete the shell, no trace to keep
            CustomerInvoice.objects.filter(permanence_id=self.id).delete()
            ProducerInvoice.objects.filter(permanence_id=self.id).delete()
            OfferItem.objects.filter(permanence_id=self.id).delete()
            self.delete()
            return
        task_order.open_order(self.id, send_mail=False)
        task_order.close_order(
            self.id, everything=True, deliveries_id=(), send_mail=False
        )
        self.refresh_from_db()
        self.cancel_delivery()
        self.refresh_from_db()

    @transaction.atomic
    def archive(self):
        # Archiving is offered from SEND (payment screen) and CLOSED
        # (preparation screen), except for INTERNAL_BANK groups: there
        # the bank flow owns the permanence lifecycle.
        if self.status not in (SaleStatus.SEND, SaleStatus.CLOSED):
            return
        if AccountingPolicy.is_internal_bank():
            return
        self.set_status(old_status=self.status, new_status=SaleStatus.ARCHIVED)
        bank_account = BankAccount.get_closest_to(self.permanence_date)
        if bank_account is not None:
            self.invoice_sort_order = bank_account.id
            self.save(update_fields=["invoice_sort_order"])
            # The books of a round archived without accounting carry the
            # anchor of their round too, exactly like the books of an
            # invoiced round. An invoice_sort_order left null ends the
            # book outside the bank anchor chain.
            CustomerInvoice.objects.filter(
                permanence_id=self.id, invoice_sort_order__isnull=True
            ).update(invoice_sort_order=bank_account.id)
            ProducerInvoice.objects.filter(
                permanence_id=self.id, invoice_sort_order__isnull=True
            ).update(invoice_sort_order=bank_account.id)

    def duplicate(self, dates):
        creation_counter = 0
        short_name = self.short_name_v2
        cur_language = translation.get_language()
        for date in dates[:56]:
            # Limit to 56 weeks
            same_exists = self.check_if_same_exists(date, short_name, cur_language)
            if not same_exists:
                creation_counter += 1
                new_permanence = Permanence.objects.create(permanence_date=date)
                self.duplicate_short_name(new_permanence, cur_language)
                self.duplicate_permanence_board(new_permanence)
                self.duplicate_delivery_board(new_permanence, cur_language)
                self.duplicate_producers(new_permanence)
        return creation_counter

    def create_child(self, status):
        new_child_permanence = Permanence.objects.create(
            permanence_date=self.permanence_date,
            master_permanence_id=self.id,
            status=status,
        )
        cur_language = translation.get_language()
        self.duplicate_short_name(new_child_permanence, cur_language)
        self.duplicate_permanence_board_and_registration(new_child_permanence)
        self.duplicate_delivery_board(new_child_permanence, cur_language)
        return new_child_permanence

    def check_if_same_exists(self, date, short_name, cur_language):
        if short_name != EMPTY_STRING:
            # Mandatory because of Parler
            same_exists = Permanence.objects.filter(
                permanence_date=date,
                short_name_v2=short_name,
            ).exists()
        else:
            same_exists = False
        return same_exists

    def duplicate_short_name(self, new_permanence, cur_language):
        new_permanence.short_name_v2 = self.short_name_v2
        new_permanence.save()

    def duplicate_producers(self, new_permanence):
        for a_producer in self.producers.all():
            new_permanence.producers.add(a_producer)

    def duplicate_delivery_board(self, new_permanence, cur_language):
        for delivery_board in DeliveryBoard.objects.filter(permanence=self):
            DeliveryBoard.objects.create(
                permanence=new_permanence,
                delivery_point=delivery_board.delivery_point,
                delivery_comment_v2=delivery_board.delivery_comment_v2,
            )

    def duplicate_permanence_board(self, new_permanence):
        for permanence_board in PermanenceBoard.objects.filter(permanence=self):
            PermanenceBoard.objects.create(
                permanence=new_permanence,
                permanence_date=new_permanence.permanence_date,
                permanence_role=permanence_board.permanence_role,
            )

    def duplicate_permanence_board_and_registration(self, new_permanence):
        for permanence_board in PermanenceBoard.objects.filter(permanence=self):
            PermanenceBoard.objects.create(
                permanence=new_permanence,
                permanence_date=new_permanence.permanence_date,
                permanence_role=permanence_board.permanence_role,
                customer=permanence_board.customer,
                is_registered_on=permanence_board.is_registered_on,
            )

    def generate_bank_account_movement(self, payment_date):

        for producer_invoice in ProducerInvoice.objects.filter(
                permanence_id=self.id, invoice_sort_order__isnull=True, to_be_paid=True
        ).select_related("producer"):
            # We have to pay something
            producer = producer_invoice.producer
            bank_not_invoiced = producer.get_bank_not_invoiced()
            if (
                    producer.balance.amount != DECIMAL_ZERO
                    or producer_invoice.to_be_invoiced_balance.amount != DECIMAL_ZERO
                    or bank_not_invoiced.amount != DECIMAL_ZERO
            ):
                delta = (
                        producer_invoice.to_be_invoiced_balance.amount
                        - bank_not_invoiced.amount
                ).quantize(RoundUpTo.TWO_DECIMALS)
                if delta > DECIMAL_ZERO:
                    if producer_invoice.invoice_reference:
                        operation_comment = producer_invoice.invoice_reference
                    else:
                        if producer.represent_this_buyinggroup:
                            operation_comment = self.get_permanence_display()
                        else:
                            if (
                                    producer_invoice.get_total_price_with_tax().amount
                                    == delta
                            ):
                                operation_comment = _(
                                    "Delivery %(current_site)s - %(permanence)s. Thanks!"
                                ) % {
                                                        "current_site": settings.REPANIER_SETTINGS_GROUP_NAME,
                                                        "permanence": self.get_permanence_display(),
                                                    }
                            else:
                                operation_comment = _(
                                    "Deliveries %(current_site)s - up to the %(permanence)s (included). Thanks!"
                                ) % {
                                                        "current_site": settings.REPANIER_SETTINGS_GROUP_NAME,
                                                        "permanence": self.get_permanence_display(),
                                                    }
                    BankAccount.objects.create(
                        permanence_id=None,
                        producer_id=producer.id,
                        customer=None,
                        operation_date=payment_date,
                        operation_status=BankMovement.CALCULATED_INVOICE,
                        business_reason=BankAccountBusinessReason.PRODUCER_PAYMENT,
                        operation_comment=cap(operation_comment, 100),
                        bank_amount_out=delta,
                        customer_invoice=None,
                        producer_invoice=None,
                    )
            delta = (
                    producer.balance.amount - producer_invoice.to_be_invoiced_balance.amount
            ).quantize(RoundUpTo.TWO_DECIMALS)
            if delta != DECIMAL_ZERO:
                # Profit or loss for the group
                customer_buyinggroup = Customer.get_or_create_group()
                operation_comment = _("Correction %(producer)s") % {
                    "producer": producer.short_profile_name
                }
                BankAccount.objects.create(
                    permanence_id=self.id,
                    producer=None,
                    customer_id=customer_buyinggroup.id,
                    operation_date=payment_date,
                    operation_status=BankMovement.PROFIT,
                    operation_comment=cap(operation_comment, 100),
                    bank_amount_in=delta if delta > DECIMAL_ZERO else DECIMAL_ZERO,
                    bank_amount_out=-delta if delta < DECIMAL_ZERO else DECIMAL_ZERO,
                    customer_invoice_id=None,
                    producer_invoice=None,
                )
            producer_invoice.balance.amount -= delta
            producer_invoice.save(update_fields=["balance"])
            # Do not invoke producer_post_save using producer.save(update_fields=["balance"])
            Producer.objects.order_by("?").filter(id=producer.id).update(
                balance=F("balance") - delta
            )
        return

    def clean_offer_item(self, offer_item_qs):
        if self.status > SaleStatus.SEND:
            # The purchases are already invoiced.
            # The offer item may not be modified any more
            raise ValueError(
                "Not offer item may be cleaned when permanence.status > SaleStatus.SEND"
            )
        permanence_offer_item_qs = offer_item_qs.filter(permanence_id=self.id)
        for offer_item in permanence_offer_item_qs.select_related(
                "producer", "product"
        ):
            product = offer_item.product
            producer = offer_item.producer

            offer_item.set_from(product)

            offer_item.manage_production = producer.represent_this_buyinggroup
            # Offer_items are not subjects to customer price modifications
            # if product.is_box or product.is_box_content or product.order_unit >= OrderUnit.DEPOSIT
            offer_item.is_resale_price_fixed = (
                    not (offer_item.manage_production)
                    or product.order_unit >= OrderUnit.DEPOSIT
            )

            offer_item.may_order = False
            if product.order_unit < OrderUnit.DEPOSIT:
                offer_item.may_order = product.is_into_offer

            # The group must pay the VAT, so it's easier to always have
            # offer_item with VAT included
            # if producer.producer_price_are_wo_vat:
            #     offer_item.producer_unit_price += offer_item.producer_vat
            # offer_item.producer_price_are_wo_vat = False

            offer_item.save()

        # Now got everything to calculate the sort order of the order display screen
        for offer_item in permanence_offer_item_qs.select_related("product"):
            offer_item.long_name_v2 = offer_item.product.long_name_v2
            offer_item.save()

    def calculate_product_order_amount(self, product):
        """Surgical version of calculate_order_amount(), for one single
        product of this permanence: the fast path of the offer toggle
        of the products screen.

        Switching a product in or out of offer touches its offer items
        only. The purchases do not move, so the aggregates of the
        customer invoices, of the producer invoices and of the
        customer-producer invoices are derived from unchanged
        purchases: recomputing the whole permanence on every toggle is
        what made the products screen slow on big groups. The offer
        item rows are the only ones carrying data that depends on the
        product record and its availability flag - recompute those."""
        offer_items = list(
            OfferItemReadOnly.objects.filter(permanence_id=self.id, product_id=product.id)
        )
        for offer_item in offer_items:
            offer_item.calculate_order_amount(status=self.status)
            offer_item.save(
                update_fields=[
                    "quantity_invoiced",
                    "total_purchase_with_tax",
                    "total_selling_with_tax",
                ]
            )

    def calculate_order_amount(self):
        # Recalculate in memory then persist only changed numeric fields.
        # Use update_fields to avoid full-row writes/signals side effects from bulk_update.
        customer_invoices = list(CustomerInvoice.objects.filter(permanence_id=self.id))
        for customer_invoice in customer_invoices:
            customer_invoice.calculate_order_amount()
            customer_invoice.save(
                update_fields=[
                    "total_price_with_tax",
                    "total_vat",
                    "total_deposit",
                    "delta_price_with_tax",
                    "delta_vat",
                    "delta_transport",
                ]
            )

        producer_invoices = list(ProducerInvoice.objects.filter(permanence_id=self.id))
        for producer_invoice in producer_invoices:
            producer_invoice.calculate_order_amount()
            producer_invoice.save(
                update_fields=[
                    "total_price_with_tax",
                    "total_vat",
                    "total_deposit",
                    "delta_price_with_tax",
                    "delta_vat",
                ]
            )

        customer_producer_invoices = list(
            CustomerProducerInvoice.objects.filter(permanence_id=self.id)
        )
        for customer_producer_invoice in customer_producer_invoices:
            customer_producer_invoice.calculate_order_amount()
            customer_producer_invoice.save(
                update_fields=["total_purchase_with_tax", "total_selling_with_tax"]
            )

        offer_items = list(OfferItemReadOnly.objects.filter(permanence_id=self.id))
        for offer_item in offer_items:
            offer_item.calculate_order_amount(status=self.status)
            offer_item.save(
                update_fields=[
                    "quantity_invoiced",
                    "total_purchase_with_tax",
                    "total_selling_with_tax",
                ]
            )

        result_set = CustomerInvoice.objects.filter(permanence_id=self.id).aggregate(
            delta_price_with_tax=Sum(
                "delta_price_with_tax",
                output_field=DecimalField(
                    max_digits=8, decimal_places=4, default=DECIMAL_ZERO
                ),
            ),
            delta_vat=Sum(
                "delta_vat",
                output_field=DecimalField(
                    max_digits=9, decimal_places=4, default=DECIMAL_ZERO
                ),
            ),
            delta_transport=Sum(
                "delta_transport",
                output_field=DecimalField(
                    max_digits=5, decimal_places=2, default=DECIMAL_ZERO
                ),
            ),
        )

        producer_buyinggroup = Producer.get_or_create_group()
        producer_invoice_buyinggroup = ProducerInvoice.get_or_create_invoice(
            permanence_id=self.id,
            producer_id=producer_buyinggroup.id,
            status=self.status,
        )
        producer_invoice_buyinggroup.delta_price_with_tax = (
            result_set["delta_price_with_tax"]
            if result_set["delta_price_with_tax"] is not None
            else DECIMAL_ZERO
        )
        producer_invoice_buyinggroup.delta_vat = (
            result_set["delta_vat"]
            if result_set["delta_vat"] is not None
            else DECIMAL_ZERO
        )
        producer_invoice_buyinggroup.delta_transport = (
            result_set["delta_transport"]
            if result_set["delta_transport"] is not None
            else DECIMAL_ZERO
        )
        producer_invoice_buyinggroup.save(update_fields=["delta_price_with_tax", "delta_vat", "delta_transport"])

    @cached_property
    def get_new_products(self):
        assert self.status < SaleStatus.SEND
        result = []
        six_months_ago = timezone.now().date() - timedelta(days=6 * 30)
        six_days_ago = timezone.now().date() - timedelta(days=6)
        for a_producer in self.producers.all():
            current_products = list(
                OfferItemReadOnly.objects.filter(
                    is_active=True,
                    may_order=True,
                    order_unit__lt=OrderUnit.DEPOSIT,  # Don't display technical products.
                    permanence_id=self.id,
                    producer=a_producer,
                ).values_list("product", flat=True)
            )
            previous_permanence = (
                Permanence.objects.filter(
                    status__gte=SaleStatus.SEND,
                    producers=a_producer,
                    permanence_date__gte=six_months_ago,
                )
                .order_by("-permanence_date", "status")
                .first()
            )
            if previous_permanence is not None:
                previous_products = list(
                    OfferItemReadOnly.objects.filter(
                        is_active=True,
                        may_order=True,
                        order_unit__lt=OrderUnit.DEPOSIT,  # Don't display technical products.
                        permanence_id=previous_permanence.id,
                        producer=a_producer,
                        product__is_updated_on__lt=six_days_ago,  # Not recently updated
                    ).values_list("product", flat=True)
                )
                new_products = [
                    item for item in current_products if item not in previous_products
                ]
            else:
                new_products = current_products

            qs = OfferItemReadOnly.objects.filter(
                permanence_id=self.id,
                product__in=new_products,
            ).order_by("preparation_sort_order_v2")
            department_for_customer_save = None
            for o in qs:
                if department_for_customer_save != o.department_for_customer:
                    if department_for_customer_save is not None:
                        result.append("</ul></li>")
                    department_for_customer_save = o.department_for_customer
                    result.append(
                        "<li>{department}<ul>".format(
                            department=department_for_customer_save
                        )
                    )
                result.append(
                    "<li>{producer}, {product}</li>".format(
                        producer=o.producer.short_profile_name,
                        product=o.get_long_name_with_customer_price(),
                    )
                )
            if department_for_customer_save is not None:
                result.append("</ul>")
        if result:
            return mark_safe("<ul>{}</ul>".format(EMPTY_STRING.join(result)))
        return EMPTY_STRING

    def get_html_status_display(self, force_refresh=False):
        need_to_refresh_status = force_refresh or self.status in refresh_status
        if self.with_delivery_point and self.status < SaleStatus.INVOICED:
            status_list = []
            status = None
            status_counter = 0
            for delivery in DeliveryBoard.objects.filter(
                    permanence_id=self.id
            ).order_by("status", "id"):
                need_to_refresh_status |= delivery.status in refresh_status
                if status != delivery.status:
                    status_counter += 1
                    status = delivery.status
                    if self.status <= delivery.status:
                        status_list.append(
                            "{}".format(
                                delivery.get_status_display().replace(" ", "&nbsp;")
                            )
                        )
                    else:
                        status_list.append(
                            "<b>{}</b>".format(_("Error, call helpdesk"))
                        )
                status_list.append(
                    "- {}".format(delivery.get_delivery_display(color=True))
                )
            message = "<br>".join(status_list)
        else:
            message = "{}".format(self.get_status_display())
        # "◴◷◶◵" "▛▜▟▙"
        if need_to_refresh_status:
            url = reverse("repanier:display_status", args=(self.id,))
            if force_refresh:
                self.gauge = 3
                progress = EMPTY_STRING
                delay = 1000
            else:
                # Petit spinner CSS (anneau qui tourne) à la place des
                # anciens caractères ◤◥◢◣
                progress = mark_safe(
                    '<span style="display:inline-block;width:13px;height:13px;'
                    "border:2px solid #dee2e6;border-top-color:#198754;"
                    'border-radius:50%;vertical-align:-2px;margin-right:6px;'
                    'animation:repanier-spin 0.8s linear infinite;"></span>'
                    "<style>@keyframes repanier-spin{to{transform:rotate(360deg)}}</style>"
                )
                self.gauge = (self.gauge + 1) % 4
                delay = 500
            self.save(update_fields=["gauge"])
        else:
            # Le statut est stable (tâche terminée) : on vérifie si l'utilisateur avait lancé l'action
            url = EMPTY_STRING
            progress = EMPTY_STRING
            delay = 0
        if self.opening_mail_slot is not None:
            message = "{}<br>{}".format(
                message,
                _("Opening mail scheduled for {datetime}").format(
                    datetime=formats.date_format(
                        timezone.localtime(self.opening_mail_slot), "DATETIME_FORMAT"
                    )
                ),
            )
        return render_to_string(
            "repanier/permanence_status_block.html",
            {
                "need_refresh": need_to_refresh_status,
                "permanence_id": self.id,
                "status_url": url,
                "progress": progress,
                "delay": delay,
                "message": mark_safe(message),
            },
        )

    get_html_status_display.short_description = _("Status")

    def get_permanence_display(self):
        short_name = self.short_name_v2
        if short_name:
            permanence_display = "{}".format(short_name)
        else:
            from repanier.apps import REPANIER_SETTINGS_PERMANENCE_ON_NAME

            permanence_display = "{}{}".format(
                REPANIER_SETTINGS_PERMANENCE_ON_NAME,
                self.permanence_date.strftime(settings.DJANGO_SETTINGS_DATE),
            )
        return permanence_display

    def get_permanence_admin_display(self):
        return self.get_permanence_display()

    get_permanence_admin_display.short_description = _("Sales")

    def get_html_permanence_display(self, align=EMPTY_STRING):
        if self.status == SaleStatus.OPENED:
            return mark_safe(
                '{}&nbsp;&nbsp;<i class="bi bi-shop" style="{}color:#51a351"></i>'.format(
                    self.get_permanence_display(), align
                )
            )
        else:
            return self.get_permanence_display()

    def get_html_board_composition(self):
        from repanier.models.permanenceboard import PermanenceBoard

        board_composition = []
        for permanence_board in PermanenceBoard.objects.filter(
                permanence_id=self.id
        ).order_by("permanence_role__tree_id", "permanence_role__lft"):
            member = permanence_board.get_html_board_member
            if member is not None:
                board_composition.append(member)

        return mark_safe("<br>".join(board_composition))

    def get_automatic_closing_datetime(self):
        closing_time = apps.REPANIER_SETTINGS_AUTOMATIC_CLOSING_TIME
        if self.automatic_closing_date is None or closing_time is None:
            return None
        naive_dt = datetime.combine(self.automatic_closing_date, closing_time)
        return timezone.make_aware(naive_dt, timezone.get_current_timezone())

    def __str__(self):
        return self.get_permanence_display()

    def get_order_filter_url(self):
        return reverse("repanier:order_filter_view", args=[self.id])

    def get_order_url(self):
        return reverse("repanier:order_view", args=[self.id])

    def save(self, *args, **kwargs):
        if self.pk is not None and self.automatic_closing_date != self._initial_automatic_closing_date:
            self.reminder_sent_at = None
        super().save(*args, **kwargs)
        self._initial_automatic_closing_date = self.automatic_closing_date


class PermanenceInPreparation(Permanence):
    class Meta:
        proxy = True
        verbose_name = _("Offer in preparation")
        verbose_name_plural = _("Offers in preparation")


class PermanenceDone(Permanence):
    class Meta:
        proxy = True
        verbose_name = _("Offer in payment")
        verbose_name_plural = _("Offers history")
