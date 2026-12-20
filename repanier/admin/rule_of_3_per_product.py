from admin_auto_filters.filters import AutocompleteFilter
from admin_auto_filters.views import AutocompleteJsonView
from dal import autocomplete, forward
from django import forms
from django.contrib import admin
from django.db import transaction
from django.forms import BaseInlineFormSet
from django.http import HttpResponseRedirect
from django.urls import path, reverse
from django.utils.translation import gettext_lazy as _
from easy_select2 import Select2
from repanier.admin.admin_filter import (
    AdminFilterQuantityInvoiced,
)
from repanier.const import (
    DECIMAL_ZERO, EMPTY_STRING, OrderUnit, REPANIER_MONEY_ZERO, RoundUpTo, SaleStatus
)
from repanier.fields.RepanierMoneyField import FormRepanierMoneyField
from repanier.middleware import get_request_params
from repanier.models import OfferItemSend
from repanier.models import Producer
from repanier.models.customer import Customer
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence
from repanier.models.purchase import Purchase
from repanier.tools import distribute_rule_of_3, rule_of_3_reload_purchase


class CustomerAutocomplete(autocomplete.Select2QuerySetView):
    model = Customer

    search_fields = [
        "short_basket_name",
    ]

    def get_queryset(self):
        # Don't forget to filter out results depending on the visitor !
        if not self.request.user.is_staff:
            return Customer.objects.none()

        qs = super().get_queryset()
        qs = qs.filter(may_order=True)

        return qs

    def get_result_label(self, item):
        permanence_id = self.forwarded.get("permanence") or None
        return item.get_filter_display(permanence_id)


class CustomerAutocompleteCustomerChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, selected_item):
        query_params = get_request_params()
        permanence_id = query_params.get("permanence", "0")
        return selected_item.get_filter_display(permanence_id)


class AdminFilterProducerOfPermanenceSearchView(AutocompleteJsonView):
    model_admin = None

    @staticmethod
    def display_text(obj):
        query_params = get_request_params()
        permanence_id = query_params.get("permanence", "0")
        return obj.get_filter_display(permanence_id)

    def get_queryset(self):
        query_params = get_request_params()
        permanence_id = query_params.get("permanence", "0")
        queryset = Producer.objects.filter(producerinvoice__permanence_id=permanence_id)
        return queryset


class AdminFilterProducerOfPermanenceChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        query_params = get_request_params()
        permanence_id = query_params.get("permanence", "0")
        return obj.get_filter_display(permanence_id)


class AdminFilterProducerOfPermanence(AutocompleteFilter):
    title = _("Producers")
    field_name = "producer"  # name of the foreign key field
    parameter_name = "producer"
    form_field = AdminFilterProducerOfPermanenceChoiceField

    def get_autocomplete_url(self, request, model_admin):
        query_params = get_request_params()
        permanence_id = query_params.get("permanence", "0")
        return reverse(
            "admin:repanier_offeritemsend_list_producer",
            args=(permanence_id,),
        )


class OfferItemPurchaseSendInlineFormSet(BaseInlineFormSet):
    def clean(self):
        if any(self.errors):
            # Don't bother validating the formset unless each form is valid on its own
            return
        qty_invoiced = DECIMAL_ZERO
        values = set()
        for form in self.forms:
            if form.cleaned_data and not form.cleaned_data.get("DELETE"):
                # This is not an empty form or a "to be deleted" form
                value = form.cleaned_data.get("customer", None)
                if value is not None:
                    if value in values:
                        raise forms.ValidationError(
                            _("The same customer cannot be selected twice.")
                        )
                    else:
                        values.add(value)
                    qty_invoiced += form.cleaned_data.get(
                        "quantity_invoiced", DECIMAL_ZERO
                    ).quantize(RoundUpTo.THREE_DECIMALS)


class OfferItemPurchaseSendInlineForm(forms.ModelForm):
    previous_purchase_price = FormRepanierMoneyField(
        label=_("Purchase price"),
        max_digits=8,
        decimal_places=2,
        required=False,
        initial=REPANIER_MONEY_ZERO,
    )
    previous_customer = forms.ModelChoiceField(Customer.objects.none(), required=False)
    customer = CustomerAutocompleteCustomerChoiceField(
        label=_("Customer"),
        queryset=Customer.objects.all(),
        required=True,
        widget=autocomplete.ModelSelect2(
            url="admin:repanier_offeritemsend_form_customer",
            forward=(forward.Field("permanence"),),
            attrs={
                "data-dropdown-auto-width": "true",
                "data-width": "100%",
                "data-html": True,
            },
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.id is not None:
            self.fields[
                "previous_purchase_price"
            ].initial = self.instance.purchase_price
            self.fields["previous_customer"].initial = self.instance.customer
            self.fields["customer"].widget.can_add_related = False
            self.fields["customer"].widget.can_delete_related = False
            if self.instance.offer_item.order_unit not in [
                OrderUnit.KG,
                OrderUnit.PC_KG,
            ]:
                self.fields["purchase_price"].widget.attrs["readonly"] = True

    class Meta:
        widgets = {"customer": Select2(select2attrs={"width": "450px"})}


class OfferItemPurchaseSendInline(admin.TabularInline):
    form = OfferItemPurchaseSendInlineForm
    formset = OfferItemPurchaseSendInlineFormSet
    model = Purchase
    fields = ["customer", "quantity_invoiced", "purchase_price", "comment"]
    ordering = ("quantity_for_preparation_sort_order", "customer__short_basket_name")
    extra = 0
    fk_name = "offer_item"

    def has_delete_permission(self, request, obj=None):
        # To delete the purchase, set the quantity to zero
        return False

    def has_add_permission(self, request, obj):
        return True

    def has_change_permission(self, request, purchase=None):
        return True

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "customer":
            kwargs["queryset"] = Customer.objects.filter(may_order=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class OfferItemSendForm(forms.ModelForm):
    update_catalogue_prices = forms.BooleanField(
        label=_("Apply these prices to the catalogue product"),
        required=False,
        initial=False,
    )
    offer_purchase_price = FormRepanierMoneyField(
        label=_("Producer amount booked"),
        max_digits=8,
        decimal_places=2,
        required=False,
        initial=REPANIER_MONEY_ZERO,
    )
    rule_of_3 = forms.BooleanField(
        label=_("Apply the rule of 3"), required=False, initial=False
    )
    qty_delivered = forms.DecimalField(
        min_value=DECIMAL_ZERO,
        label=_("Stock delivered"),
        max_digits=9,
        decimal_places=4,
        required=False,
        initial=0,
    )
    qty_prepared = forms.DecimalField(
        label=_("Qty prepared"),
        max_digits=9,
        decimal_places=4,
        required=False,
        initial=0,
    )
    previous_producer_unit_price = FormRepanierMoneyField(
        max_digits=8, decimal_places=2, required=False, initial=REPANIER_MONEY_ZERO
    )
    previous_customer_unit_price = FormRepanierMoneyField(
        max_digits=8, decimal_places=2, required=False, initial=REPANIER_MONEY_ZERO
    )
    previous_unit_deposit = FormRepanierMoneyField(
        max_digits=8, decimal_places=2, required=False, initial=REPANIER_MONEY_ZERO
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        offer_item = self.instance
        product = offer_item.product
        producer = offer_item.producer
        self.fields[
            "previous_producer_unit_price"
        ].initial = product.producer_unit_price
        self.fields[
            "previous_customer_unit_price"
        ].initial = product.customer_unit_price
        self.fields["previous_unit_deposit"].initial = product.unit_deposit
        self.fields["offer_purchase_price"].initial = offer_item.total_purchase_with_tax
        if product.wrapped or product.order_unit not in [
            OrderUnit.KG,
            OrderUnit.PC_KG,
        ]:
            self.fields["offer_purchase_price"].widget.attrs["readonly"] = True
            self.fields["offer_purchase_price"].disabled = True
        if producer.producer_price_are_wo_vat:
            self.fields["offer_purchase_price"].label = _(
                "Producer amount booked excl. VAT"
            )

        permanence_field = self.fields["permanence"]
        permanence_field.widget.can_add_related = False
        permanence_field.widget.can_delete_related = False
        permanence_field.widget.can_change_related = False
        permanence_field.widget.can_view_related = False
        permanence_field.disabled = True
        permanence_field.empty_label = None
        permanence_field.queryset = Permanence.objects.filter(
            id=offer_item.permanence_id
        )
        permanence_field.widget = forms.HiddenInput()

    def get_readonly_fields(self, request, obj=None):
        if obj.product.order_unit in [OrderUnit.KG, OrderUnit.PC_KG]:
            return []
        return [
            "offer_purchase_price",
        ]

@admin.register(OfferItemSend)
class OfferItemSendAdmin(admin.ModelAdmin):
    form = OfferItemSendForm
    inlines = [OfferItemPurchaseSendInline]
    change_form_template = "repanier/admin/offer_item_send_change.html"
    search_fields = ("long_name_v2",)
    list_display = [
        "producer",
        "department_for_customer",
        "get_long_name_with_producer_price",
        "get_quantity_invoiced",
        "get_html_producer_price_purchased",
    ]
    list_display_links = ("get_long_name_with_producer_price",)
    list_filter = (
        AdminFilterProducerOfPermanence,
        AdminFilterQuantityInvoiced,
    )
    list_select_related = ("producer", "department_for_customer")
    list_per_page = 16
    list_max_show_all = 16
    ordering = (
        "department_for_customer",
        "long_name_v2",
    )
    readonly_fields = ("get_quantity_invoiced",)

    def get_fieldsets(self, request, product=None):
        prices = ("producer_unit_price", "unit_deposit")
        catalogue_choice = ("update_catalogue_prices",)

        if not product.wrapped and product.order_unit in [
            OrderUnit.KG,
            OrderUnit.PC_KG,
        ]:
            fields_basic = (
                ("permanence",),
                prices,
                catalogue_choice,
                (
                    "offer_purchase_price",
                    "rule_of_3",
                ),
            )
        else:
            fields_basic = (
                ("permanence",),
                prices,
                catalogue_choice,
                ("offer_purchase_price",),
            )
        fieldsets = ((None, {"fields": fields_basic}),)
        return fieldsets

    def has_module_permission(self, request):
        return False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, offer_item=None):
        user = request.user
        if not user.is_repanier_staff:
            return False
        return offer_item is None or (
            offer_item.permanence.status == SaleStatus.SEND
        )

    def save_model(self, request, obj, form, change):
        price_changed = bool({"producer_unit_price", "unit_deposit"} & set(form.changed_data))
        if price_changed:
            obj.recalculate_prices()
        super().save_model(request, obj, form, change)
        if form.cleaned_data.get("update_catalogue_prices"):
            product = obj.product
            product.producer_unit_price = obj.producer_unit_price
            product.unit_deposit = obj.unit_deposit
            product.save(update_fields=[
                "producer_unit_price", "customer_unit_price",
                "producer_vat", "customer_vat", "unit_deposit", "is_updated_on",
            ])

    def get_urls(self):
        urls = super().get_urls()

        custom_urls = [
            path(
                "producer_of_permanence/<int:permanence>/",
                self.admin_site.admin_view(
                    AdminFilterProducerOfPermanenceSearchView.as_view(model_admin=self)
                ),
                name="repanier_offeritemsend_list_producer",
            ),
            path(
                "offer_item_autocomplete/",
                CustomerAutocomplete.as_view(),
                name="repanier_offeritemsend_form_customer",
            ),
        ]
        return custom_urls + urls

    def changelist_view(self, request, extra_context=None):
        query_params = get_request_params()
        producer_id = query_params.get("producer", "0")
        if Producer.objects.filter(id=producer_id, invoice_by_basket=True).exists():
            # Goto rule_of_3_per_customer
            send_customer_changelist_url = "{}?".format(
                reverse("admin:repanier_customersend_changelist")
            )
            permanence_id = query_params.get("permanence", "0")
            changelist_url = "{}permanence={}&producer={}".format(
                send_customer_changelist_url,
                permanence_id,
                producer_id,
            )
            return HttpResponseRedirect(changelist_url)
        permanence_id = query_params.get("permanence", "0")
        permanence = Permanence.objects.filter(id=permanence_id).first()
        extra_context = extra_context or {}
        extra_context.update(
            {
                "PERMANENCE": permanence,
            }
        )
        return super().changelist_view(request, extra_context)

    def render_change_form(
        self, request, context, add=False, change=False, form_url="", obj=None
    ):
        # obj is the edited offer_item
        if obj is None:
            # Adding is not allowed in the administration interface but you never know
            permanence = None
            offer_item = None
        else:
            permanence = obj.permanence.get_permanence_display()
            offer_item = obj.get_long_name_with_customer_price()
        extra_context = {
            "PERMANENCE": permanence,
            "DELIVERY_POINT": EMPTY_STRING,  # TODO
            "OFFER_ITEM": offer_item,
        }
        if obj is not None:
            from django.urls import reverse

            extra_context["PRODUCT_CHANGE_URL"] = "{}?next={}".format(
                reverse(
                    "admin:repanier_product_change",
                    args=(obj.product_id,),
                ),
                request.get_full_path(),
            )
        context.update(extra_context)
        return super().render_change_form(request, context, add, change, form_url, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        if "delete_selected" in actions:
            del actions["delete_selected"]
        if not actions:
            try:
                self.list_display.remove("action_checkbox")
            except ValueError:
                pass
            except AttributeError:
                pass
        return actions

    @transaction.atomic
    def save_related(self, request, form, formsets, change):
        for formset in formsets:
            # option.py -> construct_change_message doesn't test the presence of those array not created at form initialisation...
            if not hasattr(formset, "new_objects"):
                formset.new_objects = []
            if not hasattr(formset, "changed_objects"):
                formset.changed_objects = []
            if not hasattr(formset, "deleted_objects"):
                formset.deleted_objects = []
        offer_item = OfferItem.objects.filter(id=form.instance.id).first()
        formset = formsets[0]
        for purchase_form in formset:
            purchase = purchase_form.instance
            previous_customer = purchase_form.fields["previous_customer"].initial
            if previous_customer is not None and previous_customer != purchase.customer:
                # Delete the purchase because the customer has changed
                purchase = Purchase.objects.filter(
                    customer_id=previous_customer.id,
                    offer_item_id=offer_item.id,
                ).first()
                if purchase is not None:
                    purchase.quantity_invoiced = DECIMAL_ZERO
                    purchase.save()
        for purchase_form in formset:
            purchase_form_instance = purchase_form.instance
            try:
                customer = purchase_form_instance.customer
            except Customer.DoesNotExist:  # RelatedObjectDoesNotExist
                customer = None
            if customer is None:
                purchase_form.repanier_is_valid = False
            else:
                purchase = rule_of_3_reload_purchase(
                    customer, offer_item, purchase_form, purchase_form_instance
                )
                if offer_item.order_unit in [
                    OrderUnit.KG,
                    OrderUnit.PC_KG,
                    OrderUnit.LT,
                ]:
                    purchase_price = purchase.purchase_price
                    previous_purchase_price = purchase_form.fields[
                        "previous_purchase_price"
                    ].initial
                else:
                    purchase_price = previous_purchase_price = REPANIER_MONEY_ZERO
                if purchase_price != previous_purchase_price:
                    purchase.purchase_price = purchase_price
                    if offer_item.producer_unit_price.amount != DECIMAL_ZERO:
                        purchase.quantity_invoiced = (
                            purchase_price.amount
                            / offer_item.producer_unit_price.amount
                        ).quantize(RoundUpTo.FOUR_DECIMALS)
                    else:
                        purchase.quantity_invoiced = DECIMAL_ZERO
                else:
                    purchase.purchase_price.amount = (
                        purchase.quantity_invoiced
                        * offer_item.producer_unit_price.amount
                    ).quantize(RoundUpTo.TWO_DECIMALS)

        if not offer_item.wrapped and offer_item.order_unit in [
            OrderUnit.KG,
            OrderUnit.PC_KG,
        ]:
            rule_of_3 = form.cleaned_data["rule_of_3"]
            if rule_of_3:
                rule_of_3_target = form.cleaned_data[
                    "offer_purchase_price"
                ].amount.quantize(RoundUpTo.TWO_DECIMALS)
                valid_purchase_forms = [
                    purchase_form
                    for purchase_form in formset
                    if purchase_form.repanier_is_valid
                ]
                new_quantities = distribute_rule_of_3(
                    quantities=[
                        valid_purchase_form.instance.quantity_invoiced
                        for valid_purchase_form in valid_purchase_forms
                    ],
                    line_totals=[
                        valid_purchase_form.instance.purchase_price.amount
                        for valid_purchase_form in valid_purchase_forms
                    ],
                    unit_prices=[
                        offer_item.producer_unit_price.amount
                        for valid_purchase_form in valid_purchase_forms
                    ],
                    target=rule_of_3_target,
                )
                if new_quantities is not None:
                    for (
                        valid_purchase_form,
                        quantity_invoiced,
                    ) in zip(valid_purchase_forms, new_quantities):
                        purchase = valid_purchase_form.instance
                        purchase.quantity_invoiced = quantity_invoiced
                        purchase.save()

        price_changed = bool({"producer_unit_price", "unit_deposit"} & set(form.changed_data))
        for purchase_form in formset:
            if (purchase_form.has_changed() or price_changed) and purchase_form.repanier_is_valid:
                purchase_form.instance.save()

        if price_changed:
            saved_ids = [
                purchase_form.instance.pk
                for purchase_form in formset
                if purchase_form.repanier_is_valid and purchase_form.instance.pk
            ]
            for purchase in Purchase.objects.select_for_update().filter(
                offer_item=offer_item
            ).exclude(pk__in=saved_ids):
                purchase.save()

        # Important : linked with (1*)
        offer_item.permanence.calculate_order_amount()
        # The admin adjusted the invoiced quantities: re-sign the
        # confirmed invoices touching this offer item.
        from repanier.models.invoice import CustomerInvoice

        CustomerInvoice.re_sign_confirmations(
            Purchase.objects.filter(offer_item=offer_item)
            .values_list("customer_invoice_id", flat=True)
            .distinct()
        )
