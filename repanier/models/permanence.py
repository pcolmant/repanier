from datetime import datetime, timedelta
import logging

from django.conf import settings
from django.db import models
from django.db import transaction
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

from repanier.const import (
    BankAccountBusinessReason, BankMovement, DECIMAL_ZERO, EMPTY_STRING, OrderUnit,
    REPANIER_MONEY_ZERO, RoundUpTo, SaleStatus
)
from repanier.fields.RepanierMoneyField import RepanierMoney
from repanier.models.bankaccount import BankAccount
from repanier.models.customer import Customer
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.invoice import (
    CustomerInvoice,
    CustomerProducerInvoice,
    ProducerInvoice,
)
from repanier.models.offeritem import OfferItemReadOnly
from repanier.models.producer import Producer
from repanier.picture.const import SIZE_L
from repanier.picture.fields import RepanierPictureField
from repanier.tools import (
    cap,
)
from repanier.models.permanence_lifecycle import PermanenceLifecycleMixin

logger = logging.getLogger(__name__)

refresh_status = [
    SaleStatus.WAIT_FOR_OPEN,
    SaleStatus.WAIT_FOR_CLOSED,
    SaleStatus.CLOSED,
    SaleStatus.WAIT_FOR_SEND,
    SaleStatus.WAIT_FOR_INVOICED,
]

class Permanence(PermanenceLifecycleMixin, models.Model):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._initial_automatic_closing_date = self.automatic_closing_date

    short_name_v2 = models.CharField(_("Offer name"), max_length=50, blank=True)
    offer_description_v2 = HTMLField(
        _("Offer description"),
        help_text=_(
            "This message is sent by mail to all customers when opening the order or on top."
        ),
        blank=True,
        default=EMPTY_STRING,
    )
    invoice_description_v2 = HTMLField(
        _("Accounting entry description"),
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
        from repanier.services.tasks import get_task_service

        return get_task_service().board_html(self)

    get_board.short_description = _("Tasks")

    @transaction.atomic
    # @debug_parameters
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
        if new_permanence.with_delivery_point:
            new_permanence.ensure_public_delivery_board()

    def ensure_public_delivery_board(self):
        """Guarantee at least one public (no-group) delivery point exists.

        Invariant: a permanence with delivery points must remain orderable by
        non-group customers. The fallback point is an explicit 'À confirmer'
        public delivery point.
        """
        if not self.with_delivery_point:
            return
        if DeliveryBoard.objects.filter(
            permanence_id=self.id, delivery_point__group__isnull=True
        ).exists():
            return
        from repanier.models.lut import LUT_DeliveryPoint
        fallback = LUT_DeliveryPoint.objects.filter(
            group__isnull=True, short_name_v2="À confirmer"
        ).first()
        if fallback is None:
            fallback = LUT_DeliveryPoint.objects.create(
                short_name_v2="À confirmer",
                is_active=True,
            )
        elif not fallback.is_active:
            fallback.is_active = True
            fallback.save(update_fields=["is_active"])
        DeliveryBoard.objects.get_or_create(
            permanence_id=self.id,
            delivery_point=fallback,
            defaults={"status": self.status, "highest_status": self.status},
        )

    def duplicate_permanence_board(self, new_permanence):
        from repanier.services.tasks import get_task_service

        get_task_service().duplicate_boards(self, new_permanence, with_registration=False)

    def duplicate_permanence_board_and_registration(self, new_permanence):
        from repanier.services.tasks import get_task_service

        get_task_service().duplicate_boards(self, new_permanence, with_registration=True)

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

            permanence_display = "{}{}".format(
                settings.REPANIER_SETTINGS_PERMANENCE_ON_NAME,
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
        from repanier.services.tasks import get_task_service

        return get_task_service().board_composition_html(self)

    def get_automatic_closing_datetime(self):
        closing_time = settings.REPANIER_SETTINGS_AUTOMATIC_CLOSING_TIME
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
