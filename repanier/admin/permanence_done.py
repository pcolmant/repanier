import logging
from decimal import Decimal

from dal import autocomplete, forward
from django import forms
from django.contrib import admin
from django.db import transaction
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse, reverse_lazy, path
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from repanier.models import PermanenceDone
from repanier.models.permanence import Permanence
from repanier.admin.admin_filter import AdminFilterPermanenceDoneStatus
from repanier.admin.forms import (
    ProducerInvoicedFormSet,
    PermanenceInvoicedForm,
    ImportPurchasesForm,
    ImportInvoiceForm,
)
from repanier.admin.sale import SaleAdmin
from repanier.accounting_policy import AccountingPolicy
from repanier.accounting_closing import ClosingBalance
from repanier.admin.tools import (
    check_permanence,
    check_cancel_in_post,
    check_done_in_post,
    get_back_to_change_list_url,
)
from django.conf import settings
from repanier.const import BankMovement, DECIMAL_ZERO, EMPTY_STRING, OrderUnit, RoundUpTo, SaleStatus
from repanier.fields.RepanierMoneyField import RepanierMoney
from repanier.middleware import add_filter
from repanier.models.bankaccount import BankAccount
from repanier.models.invoice import ProducerInvoice
from repanier.tools import distribute_rule_of_3, get_repanier_template_name
from repanier.xlsx.views import import_xslx_view
from repanier.xlsx.xlsx_invoice import handle_uploaded_invoice
from repanier.xlsx.xlsx_purchase import handle_uploaded_purchase

logger = logging.getLogger(__name__)


NOT_DELIVERED_COMMENT_MARKERS = [
    "Non livré",
    "Not delivered",
    "Nicht geliefert",
    "Niet geleverd",
    "Non remise",
    "Not returned",
    "Nicht zurückgegeben",
    "Niet geretourneerd",
]


class UnforeseenPurchaseForm(forms.Form):
    customer = forms.ModelChoiceField(
        label=_("Customer"),
        queryset=None,
        required=True,
    )
    producer = forms.ModelChoiceField(
        label=_("Producer"),
        queryset=None,
        required=True,
    )
    offer_item = forms.ModelChoiceField(
        label=_("Product"),
        queryset=None,
        required=True,
    )
    quantity = forms.DecimalField(
        label=_("Qty invoiced"),
        min_value=DECIMAL_ZERO,
        max_digits=9,
        decimal_places=4,
        required=True,
    )
    comment = forms.CharField(
        label=_("Comment"),
        required=False,
        widget=forms.TextInput(attrs={"style": "width:100%;"}),
    )

    def __init__(self, *args, permanence=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.use_required_attribute = False
        from repanier.models.customer import Customer
        from repanier.models.offeritem import OfferItem
        from repanier.models.producer import Producer

        permanence_id = permanence.id if permanence is not None else None
        customer_field = self.fields["customer"]
        customer_field.queryset = Customer.objects.filter(
            may_order=True, is_active=True, is_anonymized=False
        ).order_by("short_basket_name")
        customer_field.widget = autocomplete.ModelSelect2(
            url="admin:repanier_purchase_form_customer",
            forward=(forward.Const(permanence_id, "permanence"),),
            attrs={"data-dropdown-auto-width": "true", "data-width": "100%"},
        )
        customer_field.widget.choices = customer_field.choices

        producer_field = self.fields["producer"]
        producer_field.queryset = Producer.objects.filter(
            producerinvoice__permanence_id=permanence_id
        )
        producer_field.widget = autocomplete.ModelSelect2(
            url="admin:repanier_purchase_form_producer",
            forward=(forward.Const(permanence_id, "permanence"),),
            attrs={"data-dropdown-auto-width": "true", "data-width": "100%"},
        )
        producer_field.widget.choices = producer_field.choices

        offer_item_field = self.fields["offer_item"]
        offer_item_field.queryset = OfferItem.objects.filter(
            permanence_id=permanence_id
        )
        offer_item_field.widget = autocomplete.ModelSelect2(
            url="admin:repanier_purchase_form_offeritem",
            forward=(
                forward.Const(permanence_id, "permanence"),
                forward.Field("producer"),
                forward.Field("customer"),
            ),
            attrs={"data-dropdown-auto-width": "true", "data-width": "100%", "data-html": True},
        )
        offer_item_field.widget.choices = offer_item_field.choices

def _parse_decimal_field(raw, quantum):
    if raw is None or raw == "":
        return None
    try:
        value = Decimal(raw.replace(",", ".")).quantize(quantum)
        if value < DECIMAL_ZERO:
            value = DECIMAL_ZERO
        return value
    except Exception:
        return None


def _parse_rule_of_3_target(post):
    raw = post.get("rule_of_3_target", "").strip()
    if not raw:
        return None
    try:
        return Decimal(raw.replace(",", ".")).quantize(RoundUpTo.TWO_DECIMALS)
    except Exception:
        return None


def _is_weight_offer(offer_item):
    return (not offer_item.wrapped) and offer_item.order_unit in [
        OrderUnit.KG, OrderUnit.PC_KG, OrderUnit.LT,
    ]


def _apply_purchase_line_edit(purchase, offer_item, post, is_weight):
    qty_raw = post.get(f"qty_{purchase.id}")
    price_raw = post.get(f"price_{purchase.id}")
    comment_raw = post.get(f"comment_{purchase.id}")
    if comment_raw is not None:
        purchase.comment = comment_raw

    original_qty = purchase.quantity_invoiced
    original_price = purchase.purchase_price.amount
    parsed_qty = _parse_decimal_field(qty_raw, RoundUpTo.FOUR_DECIMALS)
    parsed_price = _parse_decimal_field(price_raw, RoundUpTo.TWO_DECIMALS) if is_weight else None

    if is_weight and parsed_price is not None and parsed_price != original_price:
        purchase.purchase_price.amount = parsed_price
        if offer_item.producer_unit_price.amount != DECIMAL_ZERO:
            purchase.quantity_invoiced = (
                parsed_price / offer_item.producer_unit_price.amount
            ).quantize(RoundUpTo.FOUR_DECIMALS)
        else:
            purchase.quantity_invoiced = DECIMAL_ZERO
    elif parsed_qty is not None and parsed_qty != original_qty:
        purchase.quantity_invoiced = parsed_qty
        purchase.purchase_price.amount = (
            parsed_qty * offer_item.producer_unit_price.amount
        ).quantize(RoundUpTo.TWO_DECIMALS)
    elif parsed_qty is not None and not is_weight:
        purchase.quantity_invoiced = parsed_qty
        purchase.purchase_price.amount = (
            parsed_qty * offer_item.producer_unit_price.amount
        ).quantize(RoundUpTo.TWO_DECIMALS)


def _apply_rule_of_3(purchases, target, unit_price_of):
    new_quantities = distribute_rule_of_3(
        quantities=[p.quantity_invoiced for p in purchases],
        line_totals=[p.purchase_price.amount for p in purchases],
        unit_prices=[unit_price_of(p) for p in purchases],
        target=target,
    )
    if new_quantities is not None:
        for p, new_qty in zip(purchases, new_quantities):
            p.quantity_invoiced = new_qty
            p.purchase_price.amount = (new_qty * unit_price_of(p)).quantize(RoundUpTo.TWO_DECIMALS)
    return new_quantities


def _apply_offer_item_edits(offer_item, post):
    changed = False
    offer_long_name = post.get("offer_long_name")
    if offer_long_name is not None:
        offer_long_name = offer_long_name[:100]
        if offer_long_name != offer_item.long_name_v2:
            offer_item.long_name_v2 = offer_long_name
            changed = True
    unit_price_raw = post.get("offer_producer_unit_price", "").strip()
    if unit_price_raw:
        new_unit_price = _parse_decimal_field(unit_price_raw, RoundUpTo.TWO_DECIMALS)
        if new_unit_price is not None and new_unit_price != offer_item.producer_unit_price.amount:
            offer_item.producer_unit_price.amount = new_unit_price
            changed = True
    deposit_raw = post.get("offer_unit_deposit", "").strip()
    if deposit_raw:
        new_deposit = _parse_decimal_field(deposit_raw, RoundUpTo.TWO_DECIMALS)
        if new_deposit is not None and new_deposit != offer_item.unit_deposit.amount:
            offer_item.unit_deposit.amount = new_deposit
            changed = True
    if changed:
        offer_item.recalculate_prices()
    return changed


def _update_producer_invoice_calculated(permanence, producer):
    producer_invoice = ProducerInvoice.objects.filter(
        permanence_id=permanence.id, producer_id=producer.id, invoice_sort_order__isnull=True
    ).first()
    if producer_invoice is not None:
        if not producer.represent_this_buyinggroup:
            producer_invoice.calculated_invoiced_balance.amount = producer.get_calculated_purchases(permanence.id)
        else:
            producer_invoice.calculated_invoiced_balance.amount = producer_invoice.get_total_price_with_tax().amount
        producer_invoice.save(update_fields=["calculated_invoiced_balance"])
    return producer_invoice


def _preview_warning(apply_rule_of_3, new_quantities):
    if apply_rule_of_3 and new_quantities is None:
        from django.utils.translation import gettext as _gettext
        return _gettext("Rule of 3 cannot be applied when current invoiced total is zero.")
    return None



@admin.register(PermanenceDone)
class PermanenceDoneAdmin(SaleAdmin):
    list_display = (
        "get_permanence_admin_display",
        "get_row_actions",
        "get_producers_without_download",
        "get_customers_without_download",
        "get_board",
        "get_html_status_display",
    )
    change_list_url = reverse_lazy("admin:repanier_permanencedone_changelist")
    description = "invoice_description_v2"
    list_filter = (AdminFilterPermanenceDoneStatus,)
    ordering = (
        "-invoice_sort_order",
        "-canceled_invoice_sort_order",
        "-permanence_date",
        "-id",
    )

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, permanence=None):
        if not (request.user.is_invoice_manager or getattr(request.user, "is_order_manager", False) or request.user.is_superuser):
            return False
        if permanence is None:
            return True
        return permanence.status == SaleStatus.SEND.value

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "caisse/",
                self.admin_site.admin_view(self.caisse),
                name="permanence-caisse",
            ),
            path(
                "import-new-invoice/",
                self.admin_site.admin_view(self.import_new_invoice),
                name="permanence-import-new-invoice",
            ),
            path(
                "<int:permanence_id>/import-invoice/",
                self.admin_site.admin_view(self.import_updated_purchases),
                name="permanence-import-invoice",
            ),
            path(
                "<int:permanence_id>/invoice/",
                self.admin_site.admin_view(self.invoice),
                name="permanence-invoice",
            ),
            path(
                "<int:permanence_id>/closing-balance/",
                self.admin_site.admin_view(self.closing_balance),
                name="permanence-closing-balance",
            ),
            path(
                "<int:permanence_id>/closing-balance-adjustment/",
                self.admin_site.admin_view(self.closing_balance_adjustment),
                name="permanence-closing-balance-adjustment",
            ),
            path(
                "<int:permanence_id>/closing-products/",
                self.admin_site.admin_view(self.closing_products),
                name="permanence-closing-products",
            ),
            path(
                "<int:permanence_id>/closing-deposits/",
                self.admin_site.admin_view(self.closing_deposits),
                name="permanence-closing-deposits",
            ),
            path(
                "<int:permanence_id>/closing-adjust-deposit/<int:product_id>/",
                self.admin_site.admin_view(self.closing_adjust_deposit),
                name="permanence-closing-adjust-deposit",
            ),
            path(
                "<int:permanence_id>/closing-adjust-offer/<int:offer_item_id>/",
                self.admin_site.admin_view(self.closing_adjust_offer),
                name="permanence-closing-adjust-offer",
            ),
            path(
                "<int:permanence_id>/closing-adjust-basket/<int:producer_id>/<int:customer_id>/",
                self.admin_site.admin_view(self.closing_adjust_basket),
                name="permanence-closing-adjust-basket",
            ),
            path(
                "<int:permanence_id>/closing-zero-invoiced/<int:purchase_id>/",
                self.admin_site.admin_view(self.closing_zero_invoiced),
                name="permanence-closing-zero-invoiced",
            ),
            path(
                "<int:permanence_id>/closing-unforeseen/",
                self.admin_site.admin_view(self.closing_unforeseen),
                name="permanence-closing-unforeseen",
            ),
            path(
                "<int:permanence_id>/archive/",
                self.admin_site.admin_view(self.archive),
                name="permanence-archive",
            ),
            path(
                "<int:permanence_id>/cancel-delivery/",
                self.admin_site.admin_view(self.cancel_delivery),
                name="permanence-cancel-delivery",
            ),
            path(
                "<int:permanence_id>/cancel-invoicing/",
                self.admin_site.admin_view(self.cancel_invoicing),
                name="permanence-cancel-invoicing",
            ),
            path(
                "<int:permanence_id>/cancel-archiving/",
                self.admin_site.admin_view(self.cancel_archiving),
                name="permanence-cancel-archiving",
            ),
            path(
                "<int:permanence_id>/restore-delivery/",
                self.admin_site.admin_view(self.restore_delivery),
                name="permanence-restore-delivery",
            ),
            path(
                "<int:permanence_id>/preparation-link/",
                self.admin_site.admin_view(self.preparation_link),
                name="permanence-preparation-link",
            ),
        ]
        return custom_urls + urls

    @check_permanence(SaleStatus.SEND)
    def preparation_link(self, request, permanence_id, permanence=None):
        from repanier.accounting_policy import AccountingPolicy
        from repanier.preparation_sync import (
            make_preparation_token,
            revoke_preparation_access,
        )
        if not AccountingPolicy.use_mobile_preparation():
            raise PermissionDenied

        action = request.POST.get("action")
        if action == "generate":
            token = make_preparation_token(permanence.id)
        else:
            token = None
        if action == "revoke":
            revoke_preparation_access(permanence.id)

        access = getattr(permanence, "preparation_access", None)
        link = ""
        if token:
            from django.urls import reverse
            link = request.build_absolute_uri(
                reverse("repanier:preparation_page", args=[token])
            )
        elif access is not None and access.is_valid():
            link = ""
        return render(
            request,
            get_repanier_template_name("admin/preparation_link.html"),
            {
                "permanence": permanence,
                "link": link,
                "access": access,
                "can_generate": True,
            },
        )

    @check_cancel_in_post
    def import_new_invoice(self, request):
        return import_xslx_view(
            self,
            admin,
            request,
            None,
            _("Import an invoice"),
            handle_uploaded_invoice,
            action="import_new_invoice",
            form_klass=ImportInvoiceForm,
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.SEND)
    def import_updated_purchases(self, request, permanence_id, permanence=None):
        return import_xslx_view(
            self,
            admin,
            request,
            permanence,
            _("Import purchases"),
            handle_uploaded_purchase,
            action="import_updated_purchases",
            form_klass=ImportPurchasesForm,
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.SEND)
    def cancel_delivery(self, request, permanence_id, permanence=None):
        if "apply" in request.POST:
            permanence.cancel_delivery()
            user_message = _("Action performed.")
            user_message_level = messages.INFO
            self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(
                get_back_to_change_list_url(request, self)
            )
        template_name = get_repanier_template_name("admin/confirm_action.html")
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "model_verbose_name_plural": _("Offers in payment"),
                "breadcrumb_url": self.change_list_url,
                "sub_title": _("Please confirm the action: cancel delivery."),
                "action": "cancel_delivery",
                "permanence": permanence,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            },
        )

    @check_permanence(SaleStatus.SEND)
    def closing_balance_adjustment(self, request, permanence_id, permanence=None):
        if request.method != "POST":
            raise PermissionDenied
        if (
            not self.has_change_permission(request, permanence)
            or not AccountingPolicy.manage_permanence_accounting()
        ):
            raise PermissionDenied
        import decimal
        from django.core.exceptions import ValidationError
        from repanier.accounting_closing import (
            create_accounting_adjustment,
            create_catalogue_adjustment,
        )
        from repanier.models.customer import Customer
        from repanier.models.offeritem import OfferItem
        from repanier.models.product import Product

        try:
            customer = Customer.objects.filter(pk=request.POST.get("customer_id")).first()
            offer_id = request.POST.get("offer_item_id")
            product_id = request.POST.get("product_id")
            if customer is None or bool(offer_id) == bool(product_id):
                raise ValidationError("Select a member and exactly one delivery or catalogue product.")
            if offer_id:
                offer_item = OfferItem.objects.filter(pk=offer_id, permanence=permanence).first()
                if offer_item is None:
                    raise ValidationError("The product is not in this delivery.")
                create_accounting_adjustment(
                    permanence=permanence, customer=customer, offer_item=offer_item,
                    quantity=request.POST.get("quantity", "0"),
                )
            else:
                product = Product.objects.filter(pk=product_id).first()
                if product is None:
                    raise ValidationError("The catalogue product does not exist.")
                create_catalogue_adjustment(
                    permanence=permanence, customer=customer, product=product,
                    quantity=request.POST.get("quantity", "0"),
                )
            self.message_user(
                request,
                _("Accounting adjustment added and totals recalculated."),
                messages.INFO,
            )
        except (ValidationError, decimal.InvalidOperation, ValueError) as error:
            self.message_user(request, str(error), messages.ERROR)
        return HttpResponseRedirect(
            reverse(
                "admin:permanence-closing-balance",
                args=[permanence_id],
            )
        )

    @check_permanence(SaleStatus.SEND)
    def closing_products(self, request, permanence_id, permanence=None):
        if (
            request.method != "GET"
            or not self.has_change_permission(request, permanence)
            or not AccountingPolicy.manage_permanence_accounting()
        ):
            raise PermissionDenied
        from django.db.models import Sum
        from repanier.models.offeritem import OfferItem
        from repanier.models.producer import Producer
        from repanier.models.purchase import Purchase

        producer_id = request.GET.get("producer")
        producer = None
        if producer_id:
            producer = Producer.objects.filter(id=producer_id).first()

        offers = OfferItem.objects.filter(
            permanence=permanence,
        ).exclude(order_unit=OrderUnit.DEPOSIT).select_related(
            "product", "producer", "department_for_customer"
        ).order_by(
            "producer_sort_order_v2", "long_name_v2"
        )
        if producer is not None:
            offers = offers.filter(producer_id=producer.id)

        basket_rows = []
        product_rows = []
        if producer is not None and producer.invoice_by_basket:
            from repanier.models.invoice import CustomerProducerInvoice

            purchases = (
                Purchase.objects.filter(
                    permanence_id=permanence.id,
                    producer_id=producer.id,
                    is_box_content=False,
                )
                .exclude(offer_item__order_unit=OrderUnit.DEPOSIT)
                .exclude(quantity_invoiced=DECIMAL_ZERO)
                .select_related("customer")
                .order_by("customer__short_basket_name")
            )
            by_customer = {}
            for purchase in purchases:
                key = purchase.customer_id
                row = by_customer.get(key)
                if row is None:
                    row = {
                        "customer": purchase.customer,
                        "total": DECIMAL_ZERO,
                    }
                    by_customer[key] = row
                row["total"] += purchase.purchase_price.amount
            cpi_by_customer = {
                cpi.customer_id: cpi.id
                for cpi in CustomerProducerInvoice.objects.filter(
                    permanence_id=permanence.id,
                    producer_id=producer.id,
                )
            }
            for row in by_customer.values():
                row["cpi_id"] = cpi_by_customer.get(row["customer"].id)
            basket_rows = list(by_customer.values())
        else:
            offer_rows = offers
            for offer in offer_rows:
                agg = Purchase.objects.filter(
                    permanence_id=permanence.id,
                    offer_item_id=offer.id,
                    is_box_content=False,
                ).aggregate(total=Sum("purchase_price"), qty=Sum("quantity_invoiced"))
                total = agg["total"] or DECIMAL_ZERO
                qty = agg["qty"] or DECIMAL_ZERO
                if qty != DECIMAL_ZERO:
                    product_rows.append(
                        {
                            "offer": offer,
                            "total": total,
                        }
                    )

        total_invoiced = sum((row["total"] for row in (basket_rows or product_rows)), DECIMAL_ZERO)
        context = {
            **self.admin_site.each_context(request),
            "permanence": permanence,
            "offers": offers,
            "producer": producer,
            "invoice_by_basket": bool(producer and producer.invoice_by_basket),
            "basket_rows": basket_rows,
            "product_rows": product_rows,
            "total_invoiced": total_invoiced,
            "selected_offer_id": str(request.GET.get("selected_offer") or ""),
            "selected_customer_id": str(request.GET.get("selected_customer") or ""),
        }
        template = (
            "repanier/admin/closing_products_partial.html"
            if request.headers.get("HX-Request") == "true"
            else "repanier/admin/closing_products.html"
        )
        return render(request, template, context)

    @check_permanence(SaleStatus.SEND)
    def closing_deposits(self, request, permanence_id, permanence=None):
        if (
            request.method != "GET"
            or not self.has_change_permission(request, permanence)
            or not AccountingPolicy.manage_permanence_accounting()
        ):
            raise PermissionDenied
        from django.db.models import Sum
        from repanier.models.offeritem import OfferItem
        from repanier.models.producer import Producer
        from repanier.models.product import Product
        from repanier.models.purchase import Purchase

        producer_id = request.GET.get("producer")
        producer = Producer.objects.filter(id=producer_id).first() if producer_id else None
        if producer is None:
            raise PermissionDenied

        deposit_products = Product.objects.filter(
            producer_id=producer.id,
            is_active=True,
            order_unit=OrderUnit.DEPOSIT,
        ).order_by("long_name_v2")
        deposit_rows = []
        for product in deposit_products:
            offer_item = OfferItem.objects.filter(
                permanence_id=permanence.id, product_id=product.id
            ).first()
            total = DECIMAL_ZERO
            if offer_item is not None:
                total = (
                    Purchase.objects.filter(
                        permanence_id=permanence.id,
                        offer_item_id=offer_item.id,
                        is_box_content=False,
                    ).aggregate(total=Sum("purchase_price"))["total"]
                    or DECIMAL_ZERO
                )
            deposit_rows.append(
                {
                    "product": product,
                    "offer_item": offer_item,
                    "total": total,
                    "display_total": RepanierMoney(abs(total)),
                }
            )

        context = {
            **self.admin_site.each_context(request),
            "permanence": permanence,
            "producer": producer,
            "deposit_rows": deposit_rows,
            "selected_product_id": str(request.GET.get("selected_product") or ""),
        }
        template = (
            "repanier/admin/closing_deposits_partial.html"
            if request.headers.get("HX-Request") == "true"
            else "repanier/admin/closing_deposits.html"
        )
        return render(request, template, context)

    @check_permanence(SaleStatus.SEND)
    def closing_adjust_deposit(self, request, permanence_id, permanence=None, product_id=None):
        if not self.has_change_permission(request, permanence) or not AccountingPolicy.manage_permanence_accounting():
            raise PermissionDenied
        from django.db.models import Exists, OuterRef, Q
        from repanier.models.customer import Customer
        from repanier.models.offeritem import OfferItem
        from repanier.models.producer import Producer
        from repanier.models.product import Product
        from repanier.models.purchase import Purchase

        product = Product.objects.filter(
            id=product_id, is_active=True, order_unit=OrderUnit.DEPOSIT
        ).select_related("producer").first()
        if product is None:
            raise PermissionDenied
        producer = product.producer
        if producer is None:
            raise PermissionDenied

        # Ensure producer and offer item exist in permanence
        if not permanence.producers.filter(pk=producer.id).exists():
            permanence.producers.add(producer.id)
        offer_item = OfferItem.objects.filter(
            permanence_id=permanence.id, product_id=product.id
        ).first()
        if offer_item is None:
            offer_item = product.get_or_create_offer_item(permanence)

        # Customers who ordered from this producer in this permanence
        customer_ids = (
            Purchase.objects.filter(
                permanence_id=permanence.id,
                producer_id=producer.id,
                is_box_content=False,
            )
            .exclude(offer_item__order_unit=OrderUnit.DEPOSIT)
            .values_list("customer_id", flat=True)
            .distinct()
        )
        customers = list(
            Customer.objects.filter(id__in=customer_ids, is_active=True)
            .order_by("short_basket_name")
        )

        existing_purchases = {
            p.customer_id: p
            for p in Purchase.objects.filter(
                permanence_id=permanence.id,
                offer_item_id=offer_item.id,
                is_box_content=False,
            ).select_related("customer")
        }

        # Build rows for all eligible customers
        rows = []
        for customer in customers:
            purchase = existing_purchases.get(customer.id)
            rows.append({
                "customer": customer,
                "purchase": purchase,
                "quantity": purchase.quantity_invoiced if purchase else DECIMAL_ZERO,
            })

        if request.method == "POST":
            mark_not_returned = request.POST.get("mark_not_returned")
            with transaction.atomic():
                for row in rows:
                    customer = row["customer"]
                    purchase = row["purchase"]
                    if mark_not_returned:
                        parsed_qty = DECIMAL_ZERO
                    else:
                        qty_raw = request.POST.get(f"qty_{customer.id}")
                        parsed_qty = _parse_decimal_field(qty_raw, RoundUpTo.FOUR_DECIMALS)
                        if parsed_qty is None:
                            continue
                        if parsed_qty < DECIMAL_ZERO:
                            parsed_qty = DECIMAL_ZERO

                    if parsed_qty == DECIMAL_ZERO and purchase is None:
                        continue
                    from repanier.accounting_closing import _get_or_create_adjustment_invoices
                    customer_invoice, producer_invoice, cpi = _get_or_create_adjustment_invoices(
                        permanence=permanence, customer=customer, offer_item=offer_item
                    )
                    if purchase is None:
                        purchase = Purchase.objects.create(
                            permanence_id=permanence.id,
                            offer_item_id=offer_item.id,
                            producer_id=producer.id,
                            customer_id=customer.id,
                            customer_invoice_id=customer_invoice.id,
                            producer_invoice_id=producer_invoice.id,
                            customer_producer_invoice_id=cpi.id,
                            status=permanence.status,
                            quantity_ordered=DECIMAL_ZERO,
                            quantity_invoiced=parsed_qty,
                            quantity_prepared=parsed_qty,
                            quantity_received=parsed_qty,
                        )
                    else:
                        purchase.customer_invoice_id = customer_invoice.id
                        purchase.producer_invoice_id = producer_invoice.id
                        purchase.customer_producer_invoice_id = cpi.id
                        purchase.quantity_invoiced = parsed_qty
                        purchase.quantity_prepared = parsed_qty
                        purchase.quantity_received = parsed_qty
                        purchase.save()
                    if mark_not_returned and (not purchase.comment or not purchase.comment.strip()):
                        purchase.comment = str(_("Not returned"))
                        purchase.save(update_fields=["comment"])
                permanence.calculate_order_amount()

            producer_invoice = _update_producer_invoice_calculated(permanence, producer)
            request.GET = request.GET.copy()
            request.GET["selected_product"] = str(product.id)
            return self._closing_deposits_response(
                request, permanence_id, permanence, producer, producer_invoice, str(producer.id)
            )

        total = sum(
            (p.purchase_price.amount for p in existing_purchases.values()),
            DECIMAL_ZERO,
        )
        deposit_value = RepanierMoney(abs(product.producer_unit_price.amount))
        context = {
            **self.admin_site.each_context(request),
            **self._get_currency_context(),
            "permanence": permanence,
            "producer": producer,
            "product": product,
            "offer_item": offer_item,
            "rows": rows,
            "total": total,
            "deposit_value": deposit_value,
        }
        return render(request, "repanier/admin/closing_adjust_deposit_partial.html", context)

    def _get_currency_context(self):
        from repanier.apps import REPANIER_SETTINGS_AFTER_AMOUNT, REPANIER_SETTINGS_CURRENCY_DISPLAY
        return {
            "repanier_currency_after": REPANIER_SETTINGS_AFTER_AMOUNT,
            "repanier_currency_str": (
                '<i class="fas fa-euro-sign"></i>'
                if REPANIER_SETTINGS_CURRENCY_DISPLAY == "€"
                else REPANIER_SETTINGS_CURRENCY_DISPLAY
            ),
        }

    def _get_caisse_totals(self, permanence):
        from django.db.models import Sum
        from django.db.models.fields import DecimalField
        from repanier.models.invoice import ProducerInvoice

        result = ProducerInvoice.objects.filter(
            permanence_id=permanence.id, invoice_sort_order__isnull=True
        ).aggregate(
            total_calculated=Sum(
                "calculated_invoiced_balance",
                output_field=DecimalField(max_digits=10, decimal_places=2, default=DECIMAL_ZERO),
            ),
            total_to_be_invoiced=Sum(
                "to_be_invoiced_balance",
                output_field=DecimalField(max_digits=10, decimal_places=2, default=DECIMAL_ZERO),
            ),
        )
        return (
            RepanierMoney(result["total_calculated"] or DECIMAL_ZERO),
            RepanierMoney(result["total_to_be_invoiced"] or DECIMAL_ZERO),
        )

    def _get_producer_closing_counts(self, permanence, producer):
        from django.db.models import Count
        from repanier.models.purchase import Purchase

        deposit_count = Purchase.objects.filter(
            permanence_id=permanence.id,
            producer_id=producer.id,
            is_box_content=False,
            offer_item__order_unit=OrderUnit.DEPOSIT,
        ).exclude(quantity_invoiced=DECIMAL_ZERO).values("offer_item_id").distinct().count()
        if producer.invoice_by_basket:
            closing_count = Purchase.objects.filter(
                permanence_id=permanence.id,
                producer_id=producer.id,
                is_box_content=False,
            ).exclude(quantity_invoiced=DECIMAL_ZERO).exclude(
                offer_item__order_unit=OrderUnit.DEPOSIT
            ).values("customer_id").distinct().count()
        else:
            closing_count = Purchase.objects.filter(
                permanence_id=permanence.id,
                producer_id=producer.id,
                is_box_content=False,
            ).exclude(quantity_invoiced=DECIMAL_ZERO).exclude(
                offer_item__order_unit=OrderUnit.DEPOSIT
            ).values("offer_item_id").distinct().count()
        return {
            "invoice_by_basket": producer.invoice_by_basket,
            "closing_count": closing_count,
            "deposit_count": deposit_count,
        }

    @check_permanence(SaleStatus.SEND)
    def closing_adjust_offer(self, request, permanence_id, permanence=None, offer_item_id=None):
        if not self.has_change_permission(request, permanence) or not AccountingPolicy.manage_permanence_accounting():
            raise PermissionDenied
        from repanier.models.offeritem import OfferItem
        from repanier.models.purchase import Purchase

        offer_item = (
            OfferItem.objects.filter(id=offer_item_id, permanence_id=permanence.id)
            .select_related("producer", "department_for_customer")
            .first()
        )
        if offer_item is None:
            raise PermissionDenied

        producer = offer_item.producer
        is_weight = _is_weight_offer(offer_item)
        purchases = list(
            Purchase.objects.filter(
                permanence_id=permanence.id,
                offer_item_id=offer_item.id,
                is_box_content=False,
            ).select_related("customer").order_by("customer__short_basket_name")
        )

        if request.method == "POST":
            is_preview = request.POST.get("preview") == "1"
            rule_of_3_target = _parse_rule_of_3_target(request.POST)
            offer_item_changed = _apply_offer_item_edits(offer_item, request.POST)

            apply_rule_of_3 = is_preview and is_weight and rule_of_3_target is not None
            for purchase in purchases:
                if apply_rule_of_3:
                    comment_raw = request.POST.get(f"comment_{purchase.id}")
                    if comment_raw is not None:
                        purchase.comment = comment_raw
                    continue
                _apply_purchase_line_edit(purchase, offer_item, request.POST, is_weight)

            new_quantities = None
            if apply_rule_of_3:
                new_quantities = _apply_rule_of_3(
                    purchases,
                    rule_of_3_target,
                    lambda p: offer_item.producer_unit_price.amount + offer_item.unit_deposit.amount,
                )

            if offer_item_changed and not apply_rule_of_3:
                for p in purchases:
                    p.purchase_price.amount = (p.quantity_invoiced * offer_item.producer_unit_price.amount).quantize(RoundUpTo.TWO_DECIMALS)
                    p.deposit.amount = (p.quantity_invoiced * offer_item.unit_deposit.amount).quantize(RoundUpTo.TWO_DECIMALS)

            if is_preview:
                total_purchase = sum((p.purchase_price.amount for p in purchases), DECIMAL_ZERO)
                context = {
                    **self.admin_site.each_context(request),
                    **self._get_currency_context(),
                    "permanence": permanence,
                    "offer_item": offer_item,
                    "producer": producer,
                    "purchases": purchases,
                    "total_purchase": total_purchase,
                    "is_weight": is_weight,
                    "is_preview": True,
                    "preview_warning": _preview_warning(apply_rule_of_3, new_quantities),
                }
                response = render(request, "repanier/admin/closing_adjust_offer_partial.html", context)
                response["HX-Retarget"] = f"#adjust-offer-cell-{offer_item.pk}"
                response["HX-Reswap"] = "innerHTML"
                return response

            with transaction.atomic():
                if offer_item_changed:
                    offer_item.save()
                for p in purchases:
                    p.save()
                permanence.calculate_order_amount()

            producer_invoice = _update_producer_invoice_calculated(permanence, producer)
            request.GET = request.GET.copy()
            request.GET["selected_offer"] = str(offer_item.id)
            return self._closing_products_response(
                request, permanence_id, permanence, producer, producer_invoice, str(producer.id)
            )

        # GET: render inline form
        total_purchase = sum((p.purchase_price.amount for p in purchases), DECIMAL_ZERO)
        context = {
            **self.admin_site.each_context(request),
            **self._get_currency_context(),
            "permanence": permanence,
            "offer_item": offer_item,
            "producer": producer,
            "purchases": purchases,
            "total_purchase": total_purchase,
            "is_weight": is_weight,
        }
        return render(request, "repanier/admin/closing_adjust_offer_partial.html", context)

    @check_permanence(SaleStatus.SEND)
    def closing_adjust_basket(self, request, permanence_id, permanence=None, producer_id=None, customer_id=None):
        if not self.has_change_permission(request, permanence) or not AccountingPolicy.manage_permanence_accounting():
            raise PermissionDenied
        from repanier.models.customer import Customer
        from repanier.models.producer import Producer
        from repanier.models.purchase import Purchase

        producer = Producer.objects.filter(id=producer_id).first()
        customer = Customer.objects.filter(id=customer_id).first()
        if producer is None or customer is None:
            raise PermissionDenied

        purchases = list(
            Purchase.objects.filter(
                permanence_id=permanence.id,
                producer_id=producer.id,
                customer_id=customer.id,
                is_box_content=False,
            )
            .select_related("offer_item", "offer_item__department_for_customer")
            .order_by("offer_item__long_name_v2")
        )
        all_weight = bool(purchases) and all(_is_weight_offer(p.offer_item) for p in purchases)

        if request.method == "POST":
            is_preview = request.POST.get("preview") == "1"
            rule_of_3_target = _parse_rule_of_3_target(request.POST)
            apply_rule_of_3 = is_preview and rule_of_3_target is not None and len(purchases) > 0 and all_weight

            with transaction.atomic():
                for purchase in purchases:
                    if apply_rule_of_3:
                        comment_raw = request.POST.get(f"comment_{purchase.id}")
                        if comment_raw is not None:
                            purchase.comment = comment_raw
                        continue
                    _apply_purchase_line_edit(
                        purchase, purchase.offer_item, request.POST, _is_weight_offer(purchase.offer_item)
                    )

                new_quantities = None
                if apply_rule_of_3:
                    new_quantities = _apply_rule_of_3(
                        purchases,
                        rule_of_3_target,
                        lambda p: p.offer_item.producer_unit_price.amount + p.offer_item.unit_deposit.amount,
                    )

                if is_preview:
                    total_purchase = sum((p.purchase_price.amount for p in purchases), DECIMAL_ZERO)
                    context = {
                        **self.admin_site.each_context(request),
                        **self._get_currency_context(),
                        "permanence": permanence,
                        "producer": producer,
                        "customer": customer,
                        "purchases": purchases,
                        "total_purchase": total_purchase,
                        "is_preview": True,
                        "preview_warning": _preview_warning(apply_rule_of_3, new_quantities),
                        "all_weight": all_weight,
                    }
                    response = render(request, "repanier/admin/closing_adjust_basket_partial.html", context)
                    response["HX-Retarget"] = f"#adjust-basket-cell-{customer.id}"
                    response["HX-Reswap"] = "innerHTML"
                    return response

                for p in purchases:
                    p.save()

                permanence.calculate_order_amount()

                _update_producer_invoice_calculated(permanence, producer)

            producer_invoice = ProducerInvoice.objects.filter(
                permanence_id=permanence.id, producer_id=producer.id, invoice_sort_order__isnull=True
            ).first()
            request.GET = request.GET.copy()
            request.GET["selected_customer"] = str(customer.id)
            return self._closing_products_response(
                request, permanence_id, permanence, producer, producer_invoice, producer.id
            )

        total_purchase = sum((p.purchase_price.amount for p in purchases), DECIMAL_ZERO)
        context = {
            **self.admin_site.each_context(request),
            **self._get_currency_context(),
            "permanence": permanence,
            "producer": producer,
            "customer": customer,
            "purchases": purchases,
            "total_purchase": total_purchase,
            "all_weight": all_weight,
        }
        return render(request, "repanier/admin/closing_adjust_basket_partial.html", context)

    def _closing_products_response(self, request, permanence_id, permanence, producer, producer_invoice, oob_producer_id):
        from django.template.loader import render_to_string

        total_calculated, total_to_be_invoiced = self._get_caisse_totals(permanence)
        original_method = request.method
        original_get = request.GET
        request.method = "GET"
        request.GET = request.GET.copy()
        request.GET["producer"] = str(producer.id)
        for k in ("selected_offer", "selected_customer"):
            if original_get.get(k):
                request.GET[k] = original_get.get(k)
        response = self.closing_products(request, permanence_id=permanence_id)
        request.method = original_method
        request.GET = original_get
        if not request.headers.get("HX-Request"):
            return HttpResponseRedirect(reverse("admin:permanence-invoice", args=(permanence_id,)))

        counts = self._get_producer_closing_counts(permanence, producer)
        oob = render_to_string(
            "repanier/admin/closing_adjust_oob.html",
            {
                "total_calculated": total_calculated,
                "total_to_be_invoiced": total_to_be_invoiced,
                "producer_id": oob_producer_id,
                "producer_calculated": producer_invoice.calculated_invoiced_balance if producer_invoice else None,
                **counts,
            },
            request=request,
        )
        wrapped = (
            b'<div class="caisse-detail" id="closing-products-detail">'
            + response.content
            + b"</div>"
            + oob.encode("utf-8")
        )
        response.content = wrapped
        response["HX-Reswap"] = "innerHTML"
        response["HX-Retarget"] = ".caisse-right"
        return response

    def _closing_deposits_response(self, request, permanence_id, permanence, producer, producer_invoice, oob_producer_id):
        from django.template.loader import render_to_string

        total_calculated, total_to_be_invoiced = self._get_caisse_totals(permanence)
        original_method = request.method
        original_get = request.GET
        request.method = "GET"
        request.GET = request.GET.copy()
        request.GET["producer"] = str(producer.id)
        if original_get.get("selected_product"):
            request.GET["selected_product"] = original_get.get("selected_product")
        response = self.closing_deposits(request, permanence_id=permanence_id)
        request.method = original_method
        request.GET = original_get
        if not request.headers.get("HX-Request"):
            return HttpResponseRedirect(reverse("admin:permanence-invoice", args=(permanence_id,)))

        counts = self._get_producer_closing_counts(permanence, producer)
        oob = render_to_string(
            "repanier/admin/closing_adjust_oob.html",
            {
                "total_calculated": total_calculated,
                "total_to_be_invoiced": total_to_be_invoiced,
                "producer_id": oob_producer_id,
                "producer_calculated": producer_invoice.calculated_invoiced_balance if producer_invoice else None,
                **counts,
            },
            request=request,
        )
        wrapped = (
            b'<div class="caisse-detail" id="closing-products-detail">'
            + response.content
            + b"</div>"
            + oob.encode("utf-8")
        )
        response.content = wrapped
        response["HX-Reswap"] = "innerHTML"
        response["HX-Retarget"] = ".caisse-right"
        return response


    @check_permanence(SaleStatus.SEND)
    def closing_unforeseen(self, request, permanence_id, permanence=None):
        if not self.has_change_permission(request, permanence) or not AccountingPolicy.manage_permanence_accounting():
            raise PermissionDenied
        from django.db import transaction
        from django.template.loader import render_to_string
        from repanier.models.invoice import CustomerInvoice
        from repanier.tools import create_or_update_one_purchase

        success_message = None
        saved_producer = None
        if request.method == "POST":
            post_data = request.POST.copy()
            if post_data.get("mark_not_delivered"):
                post_data["quantity"] = "0"
                if not post_data.get("comment", "").strip():
                    post_data["comment"] = str(_("Not delivered"))
            form = UnforeseenPurchaseForm(post_data, permanence=permanence)
            if form.is_valid():
                customer = form.cleaned_data["customer"]
                offer_item = form.cleaned_data["offer_item"]
                quantity = form.cleaned_data.get("quantity", DECIMAL_ZERO)
                comment = form.cleaned_data.get("comment")
                saved_producer = offer_item.producer
                status = permanence.status
                delivery = None
                if permanence.with_delivery_point:
                    customer_invoice = CustomerInvoice.objects.filter(
                        customer_id=customer.id, permanence_id=permanence.id
                    ).first()
                    if customer_invoice is not None and customer_invoice.delivery_id:
                        delivery = customer_invoice.delivery
                        status = delivery.status

                with transaction.atomic():
                    purchase, _created = create_or_update_one_purchase(
                        customer.id,
                        offer_item,
                        status,
                        q_order=quantity,
                        batch_job=True,
                        comment=comment,
                    )
                    customer_invoice = CustomerInvoice.objects.filter(
                        customer_id=purchase.customer_id,
                        permanence_id=purchase.permanence_id,
                    ).first()
                    if customer_invoice is not None:
                        customer_invoice.status = status
                        if delivery is not None:
                            customer_invoice.set_order_delivery(delivery)
                        customer_invoice.calculate_order_amount()
                        customer_invoice.confirm_order()
                        customer_invoice.save()
                    permanence.calculate_order_amount()

                if saved_producer is not None:
                    producer_invoice = ProducerInvoice.objects.filter(
                        permanence_id=permanence.id, producer_id=saved_producer.id, invoice_sort_order__isnull=True
                    ).first()
                    if producer_invoice is not None:
                        if not saved_producer.represent_this_buyinggroup:
                            producer_invoice.calculated_invoiced_balance.amount = saved_producer.get_calculated_purchases(permanence.id)
                        else:
                            producer_invoice.calculated_invoiced_balance.amount = producer_invoice.get_total_price_with_tax().amount
                        producer_invoice.save(update_fields=["calculated_invoiced_balance"])

                form = UnforeseenPurchaseForm(permanence=permanence)
                success_message = _("Unforeseen purchase saved.")
        else:
            form = UnforeseenPurchaseForm(permanence=permanence)

        total_calculated, total_to_be_invoiced = self._get_caisse_totals(permanence)
        context = {
            **self.admin_site.each_context(request),
            "permanence": permanence,
            "unforeseen_form": form,
            "success_message": success_message,
        }
        response = render(request, "repanier/admin/closing_unforeseen_partial.html", context)
        if request.method == "POST" and success_message:
            producer_calculated = None
            if saved_producer is not None:
                producer_invoice = ProducerInvoice.objects.filter(
                    permanence_id=permanence.id, producer_id=saved_producer.id, invoice_sort_order__isnull=True
                ).first()
                if producer_invoice is not None:
                    producer_calculated = producer_invoice.calculated_invoiced_balance
            counts = (
                self._get_producer_closing_counts(permanence, saved_producer)
                if saved_producer is not None
                else {}
            )
            oob = render_to_string(
                "repanier/admin/closing_adjust_oob.html",
                {
                    "total_calculated": total_calculated,
                    "total_to_be_invoiced": total_to_be_invoiced,
                    "producer_id": str(saved_producer.id) if saved_producer is not None else None,
                    "producer_calculated": producer_calculated,
                    **counts,
                },
                request=request,
            )
            response.content = response.content + oob.encode("utf-8")
            if saved_producer is not None:
                import json
                response["HX-Trigger"] = json.dumps({"unforeseenSaved": {"producerId": str(saved_producer.id)}})
        return response

    @check_permanence(SaleStatus.SEND)
    def closing_zero_invoiced(self, request, permanence_id, permanence=None, purchase_id=None):
        if request.method != "POST":
            raise PermissionDenied
        if not self.has_change_permission(request, permanence) or not AccountingPolicy.manage_permanence_accounting():
            raise PermissionDenied
        from django.db import transaction
        from django.template.loader import render_to_string
        from repanier.models.invoice import ProducerInvoice
        from repanier.models.purchase import Purchase

        purchase = (
            Purchase.objects.filter(
                id=purchase_id,
                permanence_id=permanence.id,
                is_box_content=False,
            )
            .select_related("producer", "offer_item", "customer_invoice")
            .first()
        )
        if purchase is None:
            raise PermissionDenied

        decision = request.POST.get("decision")
        with transaction.atomic():
            if decision == "delivered":
                purchase.quantity_invoiced = purchase.quantity_ordered
            elif decision == "not_delivered":
                purchase.quantity_invoiced = DECIMAL_ZERO
                if not purchase.comment or not purchase.comment.strip():
                    purchase.comment = str(_("Not delivered"))
            else:
                raise PermissionDenied
            purchase.save()
            permanence.calculate_order_amount()

            producer = purchase.producer
            producer_invoice = ProducerInvoice.objects.filter(
                permanence_id=permanence.id, producer_id=producer.id, invoice_sort_order__isnull=True
            ).first()
            if producer_invoice is not None:
                if not producer.represent_this_buyinggroup:
                    producer_invoice.calculated_invoiced_balance.amount = producer.get_calculated_purchases(permanence.id)
                else:
                    producer_invoice.calculated_invoiced_balance.amount = producer_invoice.get_total_price_with_tax().amount
                producer_invoice.save(update_fields=["calculated_invoiced_balance"])

        total_calculated, total_to_be_invoiced = self._get_caisse_totals(permanence)
        zero_invoiced_purchases = list(
            Purchase.objects.filter(
                permanence_id=permanence.id,
                quantity_invoiced=DECIMAL_ZERO,
            )
            .exclude(quantity_ordered=DECIMAL_ZERO)
            .exclude(comment__in=NOT_DELIVERED_COMMENT_MARKERS)
            .select_related("customer", "offer_item", "producer")
            .order_by(
                "producer__short_profile_name",
                "offer_item__long_name_v2",
                "customer__short_basket_name",
            )
        )

        response = render(
            request,
            "repanier/admin/closing_zero_invoiced_block.html",
            {
                **self.admin_site.each_context(request),
                "permanence": permanence,
                "zero_invoiced_purchases": zero_invoiced_purchases,
            },
        )
        counts = self._get_producer_closing_counts(permanence, producer)
        oob = render_to_string(
            "repanier/admin/closing_adjust_oob.html",
            {
                "total_calculated": total_calculated,
                "total_to_be_invoiced": total_to_be_invoiced,
                "producer_id": producer.id,
                "producer_calculated": producer_invoice.calculated_invoiced_balance if producer_invoice else None,
                **counts,
            },
            request=request,
        )
        response.content = response.content + oob.encode("utf-8")
        if not zero_invoiced_purchases:
            response["HX-Refresh"] = "true"
        return response

    def _get_invoice_date_bounds(self):
        max_payment_date = timezone.now().date()
        bank_account = (
            BankAccount.objects.filter(operation_status=BankMovement.LATEST_TOTAL)
            .only("operation_date")
            .order_by("-id")
            .first()
        )
        if bank_account is not None:
            if bank_account.operation_date > max_payment_date:
                max_payment_date = bank_account.operation_date
            min_payment_date = bank_account.operation_date
        else:
            min_payment_date = timezone.now().date()
        if max_payment_date < min_payment_date:
            max_payment_date = min_payment_date
        return min_payment_date, max_payment_date

    def _get_producers_invoiced(self, permanence):
        from django.db.models import Count, Sum
        from repanier.models.product import Product
        from repanier.models.purchase import Purchase

        basket_producer_ids = set(
            Purchase.objects.filter(
                permanence_id=permanence.id,
                producer__invoice_by_basket=True,
                is_box_content=False,
            )
            .exclude(quantity_invoiced=DECIMAL_ZERO)
            .values_list("producer_id", flat=True)
            .distinct()
        )
        product_producer_totals = {
            row["producer_id"]: row["total"] or DECIMAL_ZERO
            for row in Purchase.objects.filter(
                permanence_id=permanence.id,
                producer__invoice_by_basket=False,
                is_box_content=False,
            )
            .values("producer_id")
            .annotate(total=Sum("purchase_price"))
        }
        basket_producer_customer_counts = {
            row["producer_id"]: row["count"]
            for row in Purchase.objects.filter(
                permanence_id=permanence.id,
                producer__invoice_by_basket=True,
                is_box_content=False,
            )
            .exclude(quantity_invoiced=DECIMAL_ZERO)
            .exclude(offer_item__order_unit=OrderUnit.DEPOSIT)
            .values("producer_id")
            .annotate(count=Count("customer_id", distinct=True))
        }
        product_producer_item_counts = {
            row["producer_id"]: row["count"]
            for row in Purchase.objects.filter(
                permanence_id=permanence.id,
                producer__invoice_by_basket=False,
                is_box_content=False,
            )
            .exclude(quantity_invoiced=DECIMAL_ZERO)
            .exclude(offer_item__order_unit=OrderUnit.DEPOSIT)
            .values("producer_id")
            .annotate(count=Count("offer_item_id", distinct=True))
        }
        deposit_return_counts = {
            row["producer_id"]: row["count"]
            for row in Purchase.objects.filter(
                permanence_id=permanence.id,
                is_box_content=False,
                offer_item__order_unit=OrderUnit.DEPOSIT,
            )
            .exclude(quantity_invoiced=DECIMAL_ZERO)
            .values("producer_id")
            .annotate(count=Count("offer_item_id", distinct=True))
        }
        producer_ids_with_deposit_products = set(
            Product.objects.filter(
                producer__producerinvoice__permanence_id=permanence.id,
                producer__producerinvoice__invoice_sort_order__isnull=True,
                is_active=True,
                order_unit=OrderUnit.DEPOSIT,
            ).values_list("producer_id", flat=True)
        )

        producers_invoiced = []
        for producer_invoice in (
            ProducerInvoice.objects.filter(
                permanence_id=permanence.id, invoice_sort_order__isnull=True
            )
            .order_by("producer")
            .select_related("producer")
        ):
            producer = producer_invoice.producer
            if not producer.represent_this_buyinggroup:
                producer_invoice.calculated_invoiced_balance.amount = (
                    producer.get_calculated_purchases(permanence.id)
                )
            else:
                producer_invoice.calculated_invoiced_balance.amount = (
                    producer_invoice.get_total_price_with_tax().amount
                )
            producer_invoice.to_be_invoiced_balance = (
                producer_invoice.calculated_invoiced_balance
            )
            producer_invoice.save(
                update_fields=[
                    "calculated_invoiced_balance",
                    "to_be_invoiced_balance",
                ]
            )
            if producer.invoice_by_basket:
                has_closing_products = producer.id in basket_producer_ids
                closing_count = basket_producer_customer_counts.get(producer.id, 0)
            else:
                closing_count = product_producer_item_counts.get(producer.id, 0)
                has_closing_products = closing_count > 0
            producers_invoiced.append(
                {
                    "id": producer_invoice.producer_id,
                    "selected": True,
                    "short_profile_name": producer_invoice.producer.short_profile_name,
                    "calculated_invoiced_balance": producer_invoice.calculated_invoiced_balance,
                    "to_be_invoiced_balance": producer_invoice.to_be_invoiced_balance,
                    "invoice_reference": producer_invoice.invoice_reference,
                    "producer_price_are_wo_vat": producer_invoice.producer.producer_price_are_wo_vat,
                    "represent_this_buyinggroup": producer.represent_this_buyinggroup,
                    "invoice_by_basket": producer.invoice_by_basket,
                    "closing_count": closing_count,
                    "deposit_count": deposit_return_counts.get(producer.id, 0),
                    "has_deposit_products": producer.id in producer_ids_with_deposit_products,
                    "has_closing_products": has_closing_products,
                }
            )
        return producers_invoiced

    def closing_balance(self, request, permanence_id, permanence=None):
        if (
            not self.has_change_permission(request, permanence)
            or not AccountingPolicy.manage_permanence_accounting()
        ):
            raise PermissionDenied
        return HttpResponseRedirect(
            reverse("admin:permanence-invoice", args=(permanence_id,))
        )

    def _apply_invoice(
        self, request, permanence, payment_date, producer_invoiced_formset
    ):
        """Run the whole closing sequence in one transaction: producer
        invoices, promotion of the preparation and the invoicing itself.
        Any refusal rolls everything back and returns ("rejected", errors)."""
        from repanier.preparation_closure import promote_preparation_to_accounting

        with transaction.atomic():
            at_least_one_selected = False
            for producer_invoiced_form in producer_invoiced_formset:
                if not producer_invoiced_form.is_valid():
                    continue
                producer_id = producer_invoiced_form.cleaned_data.get("id")
                selected = producer_invoiced_form.cleaned_data.get("selected")
                producer_invoice = ProducerInvoice.objects.filter(
                    permanence_id=permanence.id,
                    invoice_sort_order__isnull=True,
                    producer_id=producer_id,
                ).first()
                if producer_invoice is None:
                    continue
                if selected:
                    at_least_one_selected = True
                    producer_invoice.to_be_invoiced_balance = (
                        producer_invoiced_form.cleaned_data.get(
                            "to_be_invoiced_balance"
                        )
                    )
                    producer_invoice.invoice_reference = (
                        producer_invoiced_form.cleaned_data.get(
                            "invoice_reference", EMPTY_STRING
                        )
                    )
                    producer_invoice.to_be_paid = True
                else:
                    producer_invoice.to_be_invoiced_balance = DECIMAL_ZERO
                    producer_invoice.invoice_reference = EMPTY_STRING
                    producer_invoice.to_be_paid = False
                producer_invoice.delta_vat = DECIMAL_ZERO
                producer_invoice.delta_price_with_tax = DECIMAL_ZERO
                producer_invoice.save(
                    update_fields=[
                        "to_be_invoiced_balance",
                        "invoice_reference",
                        "delta_vat",
                        "delta_price_with_tax",
                        "to_be_paid",
                    ]
                )
            if not at_least_one_selected:
                transaction.set_rollback(True)
                return "none_selected", []

            promotion = promote_preparation_to_accounting(
                permanence,
                user=request.user,
                parcel_dispositions=request.POST.get("parcel_dispositions"),
            )
            if promotion["status"] != "applied":
                transaction.set_rollback(True)
                return "rejected", [
                    "{}: {}".format(key, value)
                    for key, value in promotion.items()
                    if key != "status"
                ]

            promotion_closing = ClosingBalance(permanence).check()
            if not promotion_closing.is_valid:
                transaction.set_rollback(True)
                return "rejected", [
                    "{}: {}".format(finding["code"], finding["message"])
                    for finding in promotion_closing.blocking
                ]

            permanence.invoice(payment_date=payment_date)
            invoiced = Permanence.objects.filter(
                id=permanence.id, status__in=[SaleStatus.INVOICED, SaleStatus.ARCHIVED]
            ).exists()
            if not invoiced:
                # Permanence.invoice() returns silently when it cannot invoice
                transaction.set_rollback(True)
                return "rejected", [
                    "INVOICE: the permanence could not be invoiced, nothing was changed."
                ]
        return "applied", []

    def caisse(self, request):
        user = request.user
        is_invoice = bool(getattr(user, "is_invoice_manager", False) or user.is_superuser)
        is_order = bool(getattr(user, "is_order_manager", False))
        if not (is_invoice or is_order):
            raise PermissionDenied

        qs = Permanence.objects.filter(status=SaleStatus.SEND)
        if is_invoice:
            permanence = qs.order_by("invoice_sort_order", "permanence_date", "id").first()
        else:
            permanence = qs.order_by("-invoice_sort_order", "-permanence_date", "-id").first()

        if permanence is None:
            from django.contrib import messages as user_messages
            user_messages.info(request, _("No permanence to process."))
            return HttpResponseRedirect(self.change_list_url)

        return HttpResponseRedirect(reverse("admin:permanence-invoice", args=(permanence.id,)))

    @check_done_in_post
    @check_cancel_in_post
    @check_permanence(SaleStatus.SEND)
    def invoice(self, request, permanence_id, permanence=None):
        if (
            not AccountingPolicy.manage_permanence_accounting()
            or not self.has_change_permission(request, permanence)
        ):
            raise PermissionDenied
        closing_balance = ClosingBalance(permanence).check()
        min_payment_date, max_payment_date = self._get_invoice_date_bounds()
        if "done" in request.POST:
            return HttpResponseRedirect(reverse("admin:permanence-caisse"))
        if "apply" in request.POST and ACTION_CHECKBOX_NAME in request.POST:
            if not (getattr(request.user, "is_invoice_manager", False) or request.user.is_superuser):
                raise PermissionDenied
            if not closing_balance.is_valid:
                for finding in closing_balance.blocking:
                    permanence_form_errors = finding["message"]
                    messages.error(
                        request,
                        "{}: {}".format(finding["code"], permanence_form_errors),
                    )
                return HttpResponseRedirect(
                    self.get_redirect_to_change_list_url()
                )
            permanence_form = PermanenceInvoicedForm(request.POST)
            producer_invoiced_formset = ProducerInvoicedFormSet(request.POST)
            if permanence_form.is_valid() and producer_invoiced_formset.is_valid():
                payment_date = permanence_form.cleaned_data.get("payment_date")
                if payment_date < min_payment_date or payment_date > max_payment_date:
                    permanence_form.add_error(
                        "payment_date",
                        _(
                            "The payment date must be between %(min_payment_date)s and %(max_payment_date)s."
                        )
                        % {
                            "min_payment_date": min_payment_date.strftime(
                                settings.DJANGO_SETTINGS_DATE
                            ),
                            "max_payment_date": max_payment_date.strftime(
                                settings.DJANGO_SETTINGS_DATE
                            ),
                        },
                    )
                else:
                    outcome, errors = self._apply_invoice(
                        request,
                        permanence,
                        payment_date,
                        producer_invoiced_formset,
                    )
                    if outcome == "applied":
                        template_name = get_repanier_template_name(
                            "admin/confirm_bank_movement.html"
                        )
                        calculated_invoices = BankAccount.objects.filter(permanence_id=permanence.id, producer__isnull=False,
                                                        producer__represent_this_buyinggroup=False,
                                                        customer__isnull=True,
                                                        operation_status=BankMovement.CALCULATED_INVOICE, ).order_by(
                            "producer", "-operation_date", "-id")
                        return render(
                            request,
                            template_name,
                            {
                                **self.admin_site.each_context(request),
                                "action": "invoice",
                                "permanence": permanence,
                                "bankaccounts": calculated_invoices,
                                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                            },
                        )
                    else:
                        if outcome == "none_selected":
                            self.message_user(
                                request,
                                _("You must select at least one producer."),
                                messages.WARNING,
                            )
                        for error in errors:
                            messages.error(request, error)
                        return HttpResponseRedirect(
                            self.get_redirect_to_change_list_url()
                        )
        else:
            if permanence.payment_date is not None:
                # In this case we the permanence has already been invoiced in the past
                # and the invoice has been cancelled
                payment_date = permanence.payment_date
                if payment_date < min_payment_date or payment_date > max_payment_date:
                    payment_date = min_payment_date
            else:
                payment_date = max_payment_date
            permanence_form = PermanenceInvoicedForm(payment_date=payment_date)

        producers_invoiced = self._get_producers_invoiced(permanence)

        if "apply" not in request.POST:
            producer_invoiced_formset = ProducerInvoicedFormSet(initial=producers_invoiced)

        from repanier.models.customer import Customer
        from repanier.models.offeritem import OfferItem
        from repanier.models.product import Product

        total_calculated = RepanierMoney(
            sum(
                (p["calculated_invoiced_balance"].amount for p in producers_invoiced),
                DECIMAL_ZERO,
            )
        )
        total_to_be_invoiced = RepanierMoney(
            sum(
                (p["to_be_invoiced_balance"].amount for p in producers_invoiced),
                DECIMAL_ZERO,
            )
        )
        initial_producer = next(
            (p for p in producers_invoiced if p.get("has_closing_products")),
            producers_invoiced[0] if producers_invoiced else None,
        )

        zero_invoiced_purchases = []
        if any(f.get("code") == "ZERO_INVOICED_QUANTITY" for f in closing_balance.warnings):
            from repanier.models.purchase import Purchase

            zero_invoiced_purchases = list(
                Purchase.objects.filter(
                    permanence_id=permanence.id,
                    quantity_invoiced=DECIMAL_ZERO,
                )
                .exclude(quantity_ordered=DECIMAL_ZERO)
                .exclude(comment__in=NOT_DELIVERED_COMMENT_MARKERS)
                .select_related("customer", "offer_item", "producer")
                .order_by(
                    "producer__short_profile_name",
                    "offer_item__long_name_v2",
                    "customer__short_basket_name",
                )
            )

        template_name = get_repanier_template_name("admin/confirm_invoice.html")
        caisse_permanences_qs = Permanence.objects.filter(status=SaleStatus.SEND).order_by("-invoice_sort_order", "-permanence_date", "-id")
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "action": "invoice",
                "permanence": permanence,
                "permanence_form": permanence_form,
                "producer_invoiced_formset": producer_invoiced_formset,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "min_payment_date": min_payment_date,
                "max_payment_date": max_payment_date,
                "closing_blocking": closing_balance.blocking,
                "closing_warnings": closing_balance.warnings,
                "zero_invoiced_purchases": zero_invoiced_purchases,
                "total_calculated": total_calculated,
                "total_to_be_invoiced": total_to_be_invoiced,
                "initial_producer_id": str(initial_producer["id"]) if initial_producer else "",
                "unforeseen_form": UnforeseenPurchaseForm(permanence=permanence),
                "caisse_permanences": caisse_permanences_qs,
                "is_invoice_manager": bool(getattr(request.user, "is_invoice_manager", False) or request.user.is_superuser),
                "adjustment_customers": Customer.objects.filter(
                    may_order=True,
                    is_active=True,
                    is_anonymized=False,
                ).order_by("short_basket_name"),
                "adjustment_offers": OfferItem.objects.filter(
                    permanence=permanence,
                ).select_related("product").order_by("long_name_v2"),
                "adjustment_products": Product.objects.filter(
                    producer__in=permanence.producers.all(),
                    is_active=True,
                    is_box=False,
                    order_unit__lt=OrderUnit.DEPOSIT,
                ).exclude(
                    offeritem__permanence=permanence,
                ).select_related("producer").order_by(
                    "producer__short_profile_name", "long_name_v2"
                ),
            },
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.SEND)
    def archive(self, request, permanence_id, permanence=None):
        if AccountingPolicy.manage_permanence_accounting():
            raise PermissionDenied
        if "apply" in request.POST:
            permanence.archive()
            user_message = _("Action performed.")
            user_message_level = messages.INFO
            self.message_user(request, user_message, user_message_level)
            # The archive button also lives on the preparation screen:
            # a ?back= there keeps the user on the list he started
            # from, exactly like the cancel delivery button.
            return HttpResponseRedirect(
                get_back_to_change_list_url(request, self)
            )
        template_name = get_repanier_template_name("admin/confirm_action.html")
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "model_verbose_name_plural": _("Offers in payment"),
                "breadcrumb_url": self.change_list_url,
                "sub_title": _("Please confirm the action: generate archive."),
                "action": "archive",
                "permanence": permanence,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            },
        )

    def cancel_invoice_or_archive_or_cancelled(
        self, request, permanence, action, sub_title
    ):
        if "apply" in request.POST:
            if permanence.status == SaleStatus.INVOICED:
                last_bank_account_total = (
                    BankAccount.objects.filter(
                        operation_status=BankMovement.LATEST_TOTAL
                    )
                    .only("permanence")
                    .first()
                )
                if last_bank_account_total is not None:
                    last_permanence_invoiced_id = last_bank_account_total.permanence_id
                    if last_permanence_invoiced_id is not None:
                        if last_permanence_invoiced_id == permanence.id:
                            # This is well the latest closed permanence. The invoices can be cancelled without damages.
                            permanence.cancel_invoice(last_bank_account_total)
                            user_message = _("The selected accounting entry has been cancelled")
                            user_message_level = messages.INFO
                        else:
                            user_message = _(
                                "You must first cancel the invoices of {} whose date is {}."
                            ).format(
                                last_bank_account_total.permanence,
                                last_bank_account_total.permanence.permanence_date.strftime(
                                    settings.DJANGO_SETTINGS_DATE
                                ),
                            )
                            user_message_level = messages.ERROR
                    else:
                        user_message = _(
                            "You have not selected the last accounting entry"
                        )
                        user_message_level = messages.ERROR
                else:
                    user_message = _("The selected accounting entry has been cancelled")
                    user_message_level = messages.INFO
                    permanence.set_status(
                        old_status=SaleStatus.INVOICED, new_status=SaleStatus.SEND
                    )
            else:
                if permanence.status == SaleStatus.ARCHIVED:
                    permanence.set_status(
                        old_status=SaleStatus.ARCHIVED, new_status=SaleStatus.SEND
                    )
                if permanence.status == SaleStatus.CANCELLED:
                    # Also re-applies the membership fee extensions
                    # of the members charged at close time
                    permanence.restore_delivery()
                user_message = _("Archiving has been cancelled")
                user_message_level = messages.INFO
            self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())
        template_name = get_repanier_template_name("admin/confirm_action.html")
        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "model_verbose_name_plural": _("Offers in payment"),
                "breadcrumb_url": self.change_list_url,
                "sub_title": sub_title,
                "action": action,
                "permanence": permanence,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            },
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.INVOICED)
    def cancel_invoicing(self, request, permanence_id, permanence=None):
        return self.cancel_invoice_or_archive_or_cancelled(
            request,
            permanence,
            "cancel_invoicing",
            _("Please confirm the action: cancel the invoices."),
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.ARCHIVED)
    def cancel_archiving(self, request, permanence_id, permanence=None):
        return self.cancel_invoice_or_archive_or_cancelled(
            request,
            permanence,
            "cancel_archiving",
            _("Please confirm the action: cancel the archiving."),
        )

    @check_cancel_in_post
    @check_permanence(SaleStatus.CANCELLED)
    def restore_delivery(self, request, permanence_id, permanence=None):
        return self.cancel_invoice_or_archive_or_cancelled(
            request,
            permanence,
            "restore_delivery",
            _("Please confirm the action: restore the delivery."),
        )

    def get_row_actions(self, permanence):

        if permanence.status == SaleStatus.SEND:
            if AccountingPolicy.manage_permanence_accounting():
                preparation_action = ""
                if AccountingPolicy.use_mobile_preparation():
                    preparation_action = format_html(
                        '<a class="btn btn-outline-success btn-sm" style="min-height:44px" '
                        'href="{}">{}</a> ',
                        add_filter(
                            reverse(
                                "admin:permanence-preparation-link",
                                args=[permanence.pk],
                            )
                        ),
                        _("GSM preparation"),
                    )
                return format_html(
                    '<div class="repanier-button-row">'
                    "{}"
                    '<a class="repanier-a-tooltip repanier-a-cancel" href="{}" data-repanier-tooltip="{}"><span class="fa-stack fa-1x"><i class="fas fa-truck fa-stack-1x" style="color:black;"></i><i style="color:Tomato" class="fas fa-ban fa-stack-2x"></i></span></a>'
                    "</div>",
                    preparation_action,
                    add_filter(
                        reverse(
                            "admin:permanence-cancel-delivery", args=[permanence.pk]
                        )
                    ),
                    _("Cancel the delivery"),
                )

            else:
                if AccountingPolicy.manage_permanence_accounting():
                    return format_html(
                        '<div class="repanier-button-row">'
                        '<a class="repanier-a-tooltip repanier-a-cancel" href="{}" data-repanier-tooltip="{}"><span class="fa-stack fa-1x"><i class="fas fa-truck fa-stack-1x" style="color:black;"></i><i style="color:Tomato" class="fas fa-ban fa-stack-2x"></i></span></a>'
                        "</div>",
                        add_filter(
                            reverse(
                                "admin:permanence-cancel-delivery", args=[permanence.pk]
                            )
                        ),
                        _("Cancel the delivery"),
                    )
                return format_html(
                    '<div class="repanier-button-row">'
                    '<a class="repanier-a-tooltip repanier-a-cancel" href="{}" data-repanier-tooltip="{}"><span class="fa-stack fa-1x"><i class="fas fa-truck fa-stack-1x" style="color:black;"></i><i style="color:Tomato" class="fas fa-ban fa-stack-2x"></i></span></a> '
                    '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-archive" style="color: #32CD32;"></i></a>'
                    "</div>",
                    add_filter(
                        reverse(
                            "admin:permanence-cancel-delivery", args=[permanence.pk]
                        )
                    ),
                    _("Cancel the delivery"),
                    add_filter(
                        reverse("admin:permanence-archive", args=[permanence.pk])
                    ),
                    _("To archive"),
                )

        elif permanence.status == SaleStatus.INVOICED:
            if BankAccount.objects.filter(
                operation_status=BankMovement.LATEST_TOTAL, permanence_id=permanence.id
            ).exists():
                # This is the latest invoiced permanence
                # Invoicing can be cancelled
                cancel_invoice = format_html(
                    '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-cash-register" style="color: #32CD32;"></i></a> ',
                    add_filter(
                        reverse(
                            "admin:permanence-cancel-invoicing", args=[permanence.pk]
                        )
                    ),
                    _("Put back in cash desk"),
                )
            else:
                cancel_invoice = EMPTY_STRING

            if cancel_invoice:
                return format_html(
                    '<div class="repanier-button-row">{}</div>',
                    cancel_invoice,
                )
            return EMPTY_STRING

        elif permanence.status == SaleStatus.ARCHIVED:
            return format_html(
                '<div class="repanier-button-row">'
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-trash-restore"></i></a>'
                "</div>",
                add_filter(
                    reverse("admin:permanence-cancel-archiving", args=[permanence.pk])
                ),
                _("Restore"),
            )

        elif permanence.status == SaleStatus.CANCELLED:
            return format_html(
                '<div class="repanier-button-row">'
                '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-trash-restore"></i></a>'
                "</div>",
                add_filter(
                    reverse("admin:permanence-restore-delivery", args=[permanence.pk])
                ),
                _("Restore"),
            )

        return EMPTY_STRING

    get_row_actions.short_description = EMPTY_STRING

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(status__gte=SaleStatus.SEND)
