# -*- coding: utf-8
import json
import uuid
from os import sep as os_sep

from django import forms
from django.contrib import admin
from django.contrib import messages as contrib_messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.checks import messages
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse_lazy, reverse, path
from django.utils.html import format_html, mark_safe
from django.utils.translation import gettext_lazy as _
from import_export import resources, fields
from import_export.admin import ImportExportMixin
from import_export.formats.base_formats import CSV, XLSX
from import_export.widgets import ForeignKeyWidget, ManyToManyWidget
from repanier.admin.admin_filter import (
    AdminFilterProducer,
    AdminFilterDepartment,
    AdminFilterOrderUnit,
)
from repanier.admin.tools import check_cancel_in_post, check_product
from repanier.admin.per_page_mixin import PerPageAdminMixin
from repanier.accounting_policy import AccountingPolicy
from repanier.const import (
    LUT_ALL_VAT,
    LUT_ALL_VAT_REVERSE,
    REPANIER_MONEY_ZERO,
    DECIMAL_ZERO,
    DECIMAL_ONE,
    EMPTY_STRING,
    LIMIT_ORDER_QTY_ITEM,
    LUT_VAT,
    OrderUnit,
    RoundUpTo,
)
from repanier.middleware import get_request_params, get_query_filters, add_filter
from repanier.models.lut import LUT_DepartmentForCustomer, LUT_ProductionMode
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.task import task_product
from repanier.tools import (
    get_repanier_template_name,
    get_repanier_static_name,
)
from repanier.widget.select_admin_order_unit import SelectAdminOrderUnitWidget
from repanier.xlsx.widget import (
    IdWidget,
    DecimalBooleanWidget,
    ThreeDecimalsWidget,
    TwoMoneysWidget,
    HTMLWidget,
    OrderUnitWidget,
    TaxLevelWidget,
)


class ProductResource(resources.ModelResource):
    id = fields.Field(attribute="id", widget=IdWidget(), readonly=True)
    technical_uuid = fields.Field(attribute="technical_uuid")
    producer = fields.Field(
        attribute="producer",
        widget=ForeignKeyWidget(Producer, field="short_profile_name"),
    )
    product = fields.Field(attribute="long_name_v2")
    description = fields.Field(attribute="offer_description_v2", widget=HTMLWidget())
    department = fields.Field(
        attribute="department_for_customer",
        widget=ForeignKeyWidget(LUT_DepartmentForCustomer, field="short_name_v2"),
    )
    unit = fields.Field(
        attribute="order_unit",
        widget=OrderUnitWidget(OrderUnit.choices, OrderUnit.PC),
    )
    average_weight = fields.Field(
        attribute="order_average_weight", widget=ThreeDecimalsWidget()
    )
    producer_unit_price = fields.Field(
        attribute="producer_unit_price", widget=TwoMoneysWidget()
    )
    customer_unit_price = fields.Field(
        attribute="customer_unit_price", widget=TwoMoneysWidget()
    )
    unit_deposit = fields.Field(attribute="unit_deposit", widget=TwoMoneysWidget())
    tax_level = fields.Field(
        attribute="vat_level", widget=TaxLevelWidget(LUT_ALL_VAT, LUT_ALL_VAT_REVERSE)
    )
    minimum_order_quantity = fields.Field(
        attribute="customer_minimum_order_quantity", widget=ThreeDecimalsWidget()
    )
    increment_order_quantity = fields.Field(
        attribute="customer_increment_order_quantity", widget=ThreeDecimalsWidget()
    )
    wrapped = fields.Field(attribute="wrapped", widget=DecimalBooleanWidget())
    stock = fields.Field(attribute="stock", widget=ThreeDecimalsWidget())
    label = fields.Field(
        attribute="production_mode",
        widget=ManyToManyWidget(
            LUT_ProductionMode, separator="; ", field="short_name_v2"
        ),
    )
    is_into_offer = fields.Field(
        attribute="is_into_offer", widget=DecimalBooleanWidget(), readonly=True
    )
    is_active = fields.Field(
        attribute="is_active", widget=DecimalBooleanWidget(), readonly=True
    )

    def before_import_row(self, row, **kwargs):
        if not row.get("technical_uuid"):
            product_id = row.get("id")
            technical_uuid = None
            if product_id:
                try:
                    technical_uuid = (
                        Product.objects.filter(pk=int(product_id))
                        .values_list("technical_uuid", flat=True)
                        .first()
                    )
                except Exception:
                    technical_uuid = None
            row["technical_uuid"] = str(technical_uuid or uuid.uuid4())

    def before_save_instance(self, instance, row, **kwargs):
        """
        Override to add additional logic.
        """
        if not instance.technical_uuid:
            instance.technical_uuid = uuid.uuid4()
        if instance.wrapped is None:
            instance.wrapped = False
        if instance.producer_unit_price is None:
            instance.producer_unit_price = REPANIER_MONEY_ZERO
        if instance.customer_unit_price is None:
            instance.customer_unit_price = REPANIER_MONEY_ZERO
        if instance.unit_deposit is None:
            instance.unit_deposit = REPANIER_MONEY_ZERO
        if instance.customer_minimum_order_quantity is None:
            instance.customer_minimum_order_quantity = DECIMAL_ZERO
        if instance.customer_increment_order_quantity is None:
            instance.customer_increment_order_quantity = DECIMAL_ZERO
        if instance.stock is None:
            instance.stock = DECIMAL_ZERO
        if instance.order_unit is None:
            raise ValueError(_("The order unit must be set."))
        if instance.order_unit == OrderUnit.DEPOSIT:
            instance.stock = DECIMAL_ZERO
            instance.unit_deposit = REPANIER_MONEY_ZERO
        if instance.producer_unit_price < DECIMAL_ZERO:
            if instance.order_unit != OrderUnit.DEPOSIT:
                raise ValueError(_("The price must be greater than or equal to zero."))
        if instance.unit_deposit is not None and instance.unit_deposit < DECIMAL_ZERO:
            raise ValueError(_("The price must be greater than or equal to zero."))
        if instance.order_unit != OrderUnit.DEPOSIT:
            if instance.customer_unit_price < DECIMAL_ZERO:
                raise ValueError(_("The price must be greater than or equal to zero."))
            if instance.order_unit in {
                OrderUnit.PC,
                OrderUnit.PC_PRICE_KG,
                OrderUnit.PC_PRICE_LT,
                OrderUnit.PC_PRICE_PC,
                OrderUnit.PC_KG,
            }:
                # Do not allow decimal value when the qty represents pieces.
                if (
                    instance.customer_minimum_order_quantity
                    != instance.customer_minimum_order_quantity // 1
                ):
                    raise ValueError(
                        _("The minimum order quantity must be an integer.")
                    )
                if (
                    instance.customer_increment_order_quantity
                    != instance.customer_increment_order_quantity // 1
                ):
                    raise ValueError(_("The increment must be an integer."))
                if instance.stock != instance.stock // 1:
                    raise ValueError(_("The stock must be an integer."))

        if (
            instance.order_unit == OrderUnit.DEPOSIT
            and instance.producer_unit_price > DECIMAL_ZERO
        ):
            instance.producer_unit_price = -abs(instance.producer_unit_price)

        if instance.order_unit < OrderUnit.DEPOSIT:
            if instance.customer_minimum_order_quantity <= DECIMAL_ZERO:
                raise ValueError(
                    _("The minimum order quantity must be greater than zero.")
                )

            if instance.customer_increment_order_quantity <= DECIMAL_ZERO:
                raise ValueError(_("The increment must be greater than zero."))

        reference = instance.reference or EMPTY_STRING
        if reference:
            qs = Product.objects.filter(reference=reference, producer=instance.producer)
            if instance.id is not None:
                qs = qs.exclude(id=instance.id)
            if qs.exists():
                raise ValueError(
                    _("The reference %(reference)s is already used by %(product)s")
                    % {"reference": reference, "product": qs.first()}
                )

    class Meta:
        model = Product
        fields = (
            "id",
            "technical_uuid",
            "reference",
            "producer",
            "department",
            "product",
            "unit",
            "wrapped",
            "average_weight",
            "producer_unit_price",
            "customer_unit_price",
            "unit_deposit",
            "tax_level",
            "minimum_order_quantity",
            "increment_order_quantity",
            "stock",
            "label",
            "is_into_offer",
            "is_active",
            "description",
        )
        export_order = fields
        import_id_fields = ("technical_uuid",)
        skip_unchanged = True
        report_skipped = False
        use_transactions = False


class ProductDataForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not AccountingPolicy.use_deposits():
            self.fields.pop("unit_deposit", None)
        if "order_unit" in self.fields:
            current_order_unit = (
                str(self.instance.order_unit)
                if self.instance and self.instance.pk and self.instance.order_unit
                else None
            )
            self.fields["order_unit"].choices = [
                choice
                for choice in self.fields["order_unit"].choices
                if str(choice[0]) != str(OrderUnit.MEMBERSHIP_FEE)
                or str(choice[0]) == current_order_unit
            ]
        if self.instance and self.instance.pk and self.instance.order_unit == OrderUnit.DEPOSIT:
            for field_name in ("producer_unit_price", "unit_deposit", "customer_unit_price"):
                if field_name in self.fields:
                    value = getattr(self.instance, field_name, None)
                    if value is not None:
                        amount = value.amount if hasattr(value, "amount") else value
                        abs_amount = abs(amount)
                        self.initial[field_name] = abs_amount
                        self.fields[field_name].initial = abs_amount
            # VAT not applicable on deposits; backend forces it on save.
        quantity_decimal_rules = {
            OrderUnit.PC: {"customer_minimum_order_quantity": 0, "stock": 0},
            OrderUnit.PC_PRICE_KG: {"customer_minimum_order_quantity": 0, "stock": 0},
            OrderUnit.PC_PRICE_LT: {"customer_minimum_order_quantity": 0, "stock": 0},
            OrderUnit.PC_PRICE_PC: {
                "order_average_weight": 0,
                "customer_minimum_order_quantity": 0,
                "stock": 0,
            },
            OrderUnit.PC_KG: {
                "customer_minimum_order_quantity": 0,
                "customer_increment_order_quantity": 0,
                "stock": 0,
            },
            OrderUnit.KG: {
                "customer_minimum_order_quantity": 3,
                "customer_increment_order_quantity": 3,
                "stock": 3,
            },
            OrderUnit.LT: {
                "customer_minimum_order_quantity": 3,
                "customer_increment_order_quantity": 3,
                "stock": 3,
            },
        }
        if self.instance and self.instance.pk:
            rules = quantity_decimal_rules.get(self.instance.order_unit) or quantity_decimal_rules.get(
                str(self.instance.order_unit)
            )
            if rules:
                from decimal import Decimal, ROUND_HALF_UP

                for field_name, decimals in rules.items():
                    if field_name not in self.fields:
                        continue
                    self.fields[field_name].decimal_places = decimals
                    self.fields[field_name].widget.attrs["step"] = (
                        "1" if decimals == 0 else "0.001"
                    )
                    if self.initial.get(field_name) is not None:
                        try:
                            quantum = Decimal("1") if decimals == 0 else Decimal("0.001")
                            self.initial[field_name] = Decimal(
                                str(self.initial[field_name])
                            ).quantize(quantum, rounding=ROUND_HALF_UP)
                        except Exception:
                            pass

    class Media:
        js = ("repanier/js/admin/product_producer_help.js",)

    def clean(self):
        if any(self.errors):
            # Don't bother validating the formset unless each form is valid on its own
            return

        producer = self.cleaned_data.get("producer", None)
        if producer is None:
            self.add_error(
                "producer",
                _("Please select a producer in the filter of the previous screen..."),
            )
            return
        else:
            reference = self.cleaned_data.get("reference", EMPTY_STRING)
            if reference:
                qs = Product.objects.filter(
                    reference=reference, producer_id=producer.id
                )
                if self.instance.id is not None:
                    qs = qs.exclude(id=self.instance.id)
                if qs.exists():
                    self.add_error(
                        "reference",
                        _("The reference is already used by %(product)s")
                        % {"product": qs.first()},
                    )

        order_unit = self.cleaned_data.get("order_unit")
        if order_unit is None:
            if self.instance and self.instance.pk:
                order_unit = self.instance.order_unit
            else:
                order_unit = OrderUnit.PC
        if order_unit == OrderUnit.DEPOSIT:
            self.cleaned_data["stock"] = DECIMAL_ZERO
            if "vat_level" in self.cleaned_data:
                self.cleaned_data["vat_level"] = "100"

        producer_unit_price = self.cleaned_data.get("producer_unit_price")
        if producer_unit_price is not None and producer_unit_price < DECIMAL_ZERO:
            self.add_error(
                "producer_unit_price",
                _("The price must be greater than or equal to zero."),
            )

        unit_deposit = self.cleaned_data.get("unit_deposit")
        if unit_deposit is not None and unit_deposit < DECIMAL_ZERO:
            self.add_error(
                "unit_deposit",
                _("The price must be greater than or equal to zero."),
            )

        customer_unit_price = self.cleaned_data.get("customer_unit_price")
        if customer_unit_price is not None and customer_unit_price < DECIMAL_ZERO:
            self.add_error(
                "customer_unit_price",
                _("The price must be greater than or equal to zero."),
            )

        if order_unit == OrderUnit.DEPOSIT:
            if "unit_deposit" in self.cleaned_data:
                self.cleaned_data["unit_deposit"] = REPANIER_MONEY_ZERO
            if producer_unit_price is not None and producer_unit_price >= DECIMAL_ZERO:
                self.cleaned_data["producer_unit_price"] = -abs(producer_unit_price)

        if order_unit < OrderUnit.DEPOSIT:
            customer_minimum_order_quantity = self.cleaned_data.get(
                "customer_minimum_order_quantity"
            )
            customer_increment_order_quantity = self.cleaned_data.get(
                "customer_increment_order_quantity"
            )
            stock = self.cleaned_data.get("stock")

            if order_unit in {
                OrderUnit.PC,
                OrderUnit.PC_PRICE_KG,
                OrderUnit.PC_PRICE_LT,
                OrderUnit.PC_PRICE_PC,
                OrderUnit.PC_KG,
            }:
                # Do not allow decimal value when the qty represents pieces.
                if (
                    customer_minimum_order_quantity is not None
                    and customer_minimum_order_quantity
                    != customer_minimum_order_quantity // 1
                ):
                    self.add_error(
                        "customer_minimum_order_quantity",
                        _("The minimum order quantity must be an integer."),
                    )
                if (
                    customer_increment_order_quantity is not None
                    and customer_increment_order_quantity
                    != customer_increment_order_quantity // 1
                ):
                    self.add_error(
                        "customer_increment_order_quantity",
                        _("The increment must be an integer."),
                    )
                if stock is not None and stock != stock // 1:
                    self.add_error("stock", _("The stock must be an integer."))
            if (
                customer_minimum_order_quantity is not None
                and customer_minimum_order_quantity <= DECIMAL_ZERO
            ):
                self.add_error(
                    "customer_minimum_order_quantity",
                    _("The minimum order quantity must be greater than zero."),
                )

            if (
                customer_increment_order_quantity is not None
                and customer_increment_order_quantity <= DECIMAL_ZERO
            ):
                self.add_error(
                    "customer_increment_order_quantity",
                    _("The increment must be greater than zero."),
                )


        # Non-blocking duplicate warning.
        long_name = self.cleaned_data.get("long_name_v2")
        department = self.cleaned_data.get("department_for_customer")
        if producer and long_name:
            from repanier.product_matching import find_similar_products

            self.duplicate_candidates = find_similar_products(
                name=long_name,
                producer_id=producer.id,
                department_id=getattr(department, "id", None),
                order_unit=order_unit,
                order_average_weight=self.cleaned_data.get("order_average_weight"),
                exclude_product_id=self.instance.pk,
            )
        else:
            self.duplicate_candidates = []
    class Meta:
        model = Product
        fields = "__all__"
        widgets = {
            "long_name_v2": forms.TextInput(attrs={"style": "width: 95%;"}),
            "order_unit": SelectAdminOrderUnitWidget(attrs={"style": "width: 95%;"}),
        }

class ProductInvoicedPriceFilter(admin.SimpleListFilter):
    title = _("Invoiced price")
    parameter_name = "invoiced_price"

    def lookups(self, request, model_admin):
        return (
            ("diff", _("Different from last invoiced price")),
            ("never", _("Never sold")),
        )

    def queryset(self, request, queryset):
        from django.db.models import F
        value = self.value()
        if value == "never":
            return queryset.filter(last_offer_unit_price__isnull=True)
        if value == "diff":
            return queryset.exclude(last_offer_unit_price__isnull=True).exclude(
                producer_unit_price=F("last_offer_unit_price")
            )
        return queryset


@admin.register(Product)
class ProductAdmin(PerPageAdminMixin, ImportExportMixin, admin.ModelAdmin):
    change_list_template = "admin/repanier/product/change_list.html"
    per_page_change_list_template = "admin/repanier/product/change_list.html"
    change_form_template = "admin/repanier/product/change_form.html"
    form = ProductDataForm
    change_list_url = reverse_lazy("admin:repanier_product_changelist")
    resource_class = ProductResource
    list_display = (
        "producer",
        "department_for_customer",
        "get_reference_display",
        "get_long_name_with_customer_price",
        "get_row_actions",
        "get_htmx_producer_unit_price",
        "get_htmx_stock",
    )
    list_display_links = ("get_long_name_with_customer_price",)
    readonly_fields = ("is_updated_on",)
    list_select_related = ("producer", "department_for_customer")
    list_per_page = 50
    list_max_show_all = 200
    filter_horizontal = ("production_mode",)
    ordering = ("department_for_customer", "long_name_v2")
    search_fields = ("long_name_v2", "reference")
    def get_list_filter(self, request):
        filters = [
            AdminFilterProducer,
            AdminFilterDepartment,
            "is_into_offer",
            ProductInvoicedPriceFilter,
            "wrapped",
            AdminFilterOrderUnit,
            "is_active",
        ]
        if AccountingPolicy.is_internal_bank():
            filters.append("vat_level")
        return filters
    autocomplete_fields = ["department_for_customer", "production_mode"]

    def get_fieldsets(self, request, product=None):
        use_deposits = AccountingPolicy.use_deposits()
        is_internal_bank = AccountingPolicy.is_internal_bank()

        price_fields = (
            ("producer_unit_price", "order_average_weight")
            if not use_deposits
            else ("producer_unit_price", "unit_deposit", "order_average_weight")
        )
        quantity_fields = (
            "customer_minimum_order_quantity",
            "customer_increment_order_quantity",
        )

        price_and_unit_fields = [
            "order_unit",
            price_fields,
            quantity_fields,
            "stock",
            "wrapped",
        ]
        if is_internal_bank:
            price_and_unit_fields.append("vat_level")

        return (
            (
                None,
                {
                    "fields": [
                        "producer",
                        "department_for_customer",
                        "long_name_v2",
                        "reference",
                        "is_active",
                    ]
                },
            ),
            (
                _("Price and unit"),
                {"fields": price_and_unit_fields},
            ),
            (
                _("Offer and presentation"),
                {
                    "fields": [
                        "is_into_offer",
                        "placement",
                        "picture2",
                        "offer_description_v2",
                        "production_mode",
                    ]
                },
            ),
        )

    def has_module_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        user = request.user
        if user.is_repanier_staff:
            return True
        return False

    def has_add_permission(self, request):
        return self.has_delete_permission(request)

    def has_change_permission(self, request, product=None):
        return self.has_delete_permission(request)

    def get_redirect_to_change_list_url(self):
        return "{}{}".format(self.change_list_url, get_query_filters())

    @check_cancel_in_post
    @check_product
    def duplicate_product(self, request, product_id, product):
        if "apply" in request.POST:
            if "producers" in request.POST:
                producers = request.POST.getlist("producers", [])
                if len(producers) == 1:
                    producer = Producer.objects.filter(id=producers[0]).first()
                    if producer is not None:
                        user_message, user_message_level = task_product.admin_duplicate(
                            product, producer
                        )
                        self.message_user(request, user_message, user_message_level)
                    return HttpResponseRedirect(self.get_redirect_to_change_list_url())
            user_message = _("You must select one and only one producer.")
            user_message_level = messages.ERROR
            self.message_user(request, user_message, user_message_level)
            return HttpResponseRedirect(self.get_redirect_to_change_list_url())
        template_name = get_repanier_template_name(
            "admin/confirm_duplicate_product.html"
        )

        return render(
            request,
            template_name,
            {
                **self.admin_site.each_context(request),
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "action": "duplicate_product",
                "product": product,
                "producers": Producer.objects.filter(is_active=True),
            },
        )

    duplicate_product.short_description = _("Duplicate")

    def get_form(self, request, product=None, **kwargs):

        query_params = get_request_params()
        if product is not None:
            producer_queryset = Producer.objects.filter(id=product.producer_id)
        else:
            producer_id = query_params.get("producer", "0")
            producer_queryset = Producer.objects.filter(id=producer_id)

        producer = producer_queryset.first()

        form = super().get_form(request, product, **kwargs)

        producer_field = form.base_fields["producer"]

        picture_field = form.base_fields["picture2"]
        vat_level_field = form.base_fields.get("vat_level")
        department_field = form.base_fields["department_for_customer"]

        # department_field is not required in the product model
        department_field.required = True
        # TODO : Make it dependent of the producer country
        if vat_level_field is not None:
            vat_level_field.widget.choices = LUT_VAT
        producer_field.widget.can_add_related = False
        producer_field.widget.can_delete_related = False
        producer_field.widget.attrs["readonly"] = True

        production_mode_field = form.base_fields.get("production_mode")

        order_unit_field = form.base_fields.get("order_unit")
        if order_unit_field is not None:
            order_unit_field.help_text = _(
                "Defines how quantity, weight/volume and deposit fields are interpreted."
            )

        producer_unit_price_field = form.base_fields.get("producer_unit_price")
        if producer_unit_price_field is not None:
            if producer is not None and producer.producer_price_are_wo_vat:
                producer_unit_price_field.help_text = _(
                    "Producer price excluding VAT, as configured for this producer."
                )
            else:
                producer_unit_price_field.help_text = _(
                    "Producer price including VAT, as configured for this producer."
                )

        unit_deposit_field = form.base_fields.get("unit_deposit")
        if unit_deposit_field is not None:
            unit_deposit_field.help_text = ""

        if producer is not None:
            # One folder by producer for clarity
            if hasattr(picture_field.widget, "upload_to"):
                picture_field.widget.upload_to = "{}{}{}".format(
                    "product", os_sep, producer.id
                )

        if product is not None:
            producer_field.empty_label = None
            producer_field.queryset = producer_queryset
            if production_mode_field is not None:
                production_mode_field.empty_label = None
        else:
            if producer is not None:
                producer_field.empty_label = None
                producer_field.queryset = producer_queryset
            else:
                producer_field.queryset = Producer.objects.filter(is_active=True).order_by(
                    "short_profile_name"
                )
                producer_field.empty_label = _("Select a producer...")
            is_active_value = query_params.get("is_active__exact", False)
            is_active_field = form.base_fields["is_active"]
            if is_active_value == "0":
                is_active_field.initial = False
            else:
                is_active_field.initial = True
            is_into_offer_value = query_params.get("is_into_offer__exact", False)
            is_into_offer_field = form.base_fields["is_into_offer"]
            if is_into_offer_value == "0":
                is_into_offer_field.initial = False
            else:
                is_into_offer_field.initial = True

        producer_qs = form.base_fields["producer"].queryset
        producer_vat_map = {
            str(p.id): bool(p.producer_price_are_wo_vat) for p in producer_qs
        }
        producer_field.widget.attrs["data-producer-price-wo-vat"] = json.dumps(
            producer_vat_map
        )
        producer_field.widget.attrs["data-help-wo-vat"] = str(
            _("Producer price excluding VAT, as configured for this producer.")
        )
        producer_field.widget.attrs["data-help-with-vat"] = str(
            _("Producer price including VAT, as configured for this producer.")
        )
        return form

    def get_changelist_formset(self, request, **kwargs):
        formset_class = super().get_changelist_formset(request, **kwargs)

        class ProductChangelistFormSet(formset_class):
            def _construct_form(self, i, **kwargs):
                form = super()._construct_form(i, **kwargs)
                if (
                    form.instance
                    and form.instance.pk
                    and form.instance.order_unit == OrderUnit.DEPOSIT
                ):
                    if not form.is_bound and "producer_unit_price" in form.fields:
                        value = getattr(form.instance, "producer_unit_price", None)
                        if value is not None:
                            amount = value.amount if hasattr(value, "amount") else value
                            abs_amount = abs(amount)
                            form.initial["producer_unit_price"] = abs_amount
                            form.fields["producer_unit_price"].initial = abs_amount
                    if "stock" in form.fields:
                        form.fields["stock"].disabled = True
                        form.fields["stock"].widget = forms.HiddenInput()
                        form.initial["stock"] = DECIMAL_ZERO
                elif not form.is_bound and form.instance and form.instance.pk:
                    quantity_decimal_rules = {
                        OrderUnit.PC: {"customer_minimum_order_quantity": 0, "stock": 0},
                        OrderUnit.PC_PRICE_KG: {"customer_minimum_order_quantity": 0, "stock": 0},
                        OrderUnit.PC_PRICE_LT: {"customer_minimum_order_quantity": 0, "stock": 0},
                        OrderUnit.PC_PRICE_PC: {
                            "order_average_weight": 0,
                            "customer_minimum_order_quantity": 0,
                            "stock": 0,
                        },
                        OrderUnit.PC_KG: {
                            "customer_minimum_order_quantity": 0,
                            "customer_increment_order_quantity": 0,
                            "stock": 0,
                        },
                        OrderUnit.KG: {
                            "customer_minimum_order_quantity": 3,
                            "customer_increment_order_quantity": 3,
                            "stock": 3,
                        },
                        OrderUnit.LT: {
                            "customer_minimum_order_quantity": 3,
                            "customer_increment_order_quantity": 3,
                            "stock": 3,
                        },
                    }
                    rules = quantity_decimal_rules.get(form.instance.order_unit) or quantity_decimal_rules.get(
                        str(form.instance.order_unit)
                    )
                    if rules:
                        from decimal import Decimal, ROUND_HALF_UP

                        for field_name, decimals in rules.items():
                            if field_name not in form.fields:
                                continue
                            form.fields[field_name].decimal_places = decimals
                            form.fields[field_name].widget.attrs["step"] = (
                                "1" if decimals == 0 else "0.001"
                            )
                            if form.initial.get(field_name) is not None:
                                try:
                                    quantum = (
                                        Decimal("1") if decimals == 0 else Decimal("0.001")
                                    )
                                    form.initial[field_name] = Decimal(
                                        str(form.initial[field_name])
                                    ).quantize(quantum, rounding=ROUND_HALF_UP)
                                except Exception:
                                    pass
                return form

        return ProductChangelistFormSet

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        producer_id = request.GET.get("producer")
        selected_producer = None
        if producer_id:
            selected_producer = Producer.objects.filter(pk=producer_id, is_active=True).first()
        extra_context["selected_producer"] = selected_producer
        if selected_producer is not None:
            extra_context["add_product_for_producer_url"] = (
                f"{reverse('admin:repanier_product_add')}?producer={selected_producer.pk}"
            )
        return super().changelist_view(request, extra_context=extra_context)

    def find_duplicates(self, request):
        from django.core.exceptions import PermissionDenied

        # Read-only catalog report: the order and invoice managers of the
        # coordination team may open it (the button lives on the product
        # list). The destructive merge and the learning screens stay
        # restricted to the Repanier administrators.
        if not (
            request.user.is_superuser
            or getattr(request.user, "is_repanier_admin", False)
            or getattr(request.user, "is_order_manager", False)
            or getattr(request.user, "is_invoice_manager", False)
        ):
            raise PermissionDenied
        from repanier.product_matching import find_duplicate_pairs, find_similar_products, _normalize_name, _same_conditioning

        producer_id = request.GET.get("producer")
        product_id = request.GET.get("product")
        try:
            min_score = int(request.GET.get("min_score", "85") or 85)
        except ValueError:
            min_score = 85
        min_score = max(0, min(100, min_score))

        focus_product = None
        pairs = []
        if product_id:
            focus_product = Product.objects.filter(pk=product_id).select_related(
                "producer", "department_for_customer"
            ).first()
        if focus_product:
            producer_id = str(focus_product.producer_id)
            candidates = find_similar_products(
                name=focus_product.long_name_v2,
                producer_id=focus_product.producer_id,
                department_id=focus_product.department_for_customer_id,
                order_unit=focus_product.order_unit,
                order_average_weight=focus_product.order_average_weight,
                exclude_product_id=focus_product.pk,
                limit=50,
            )
            for c in candidates:
                if c["score"] < min_score and not c["exact"]:
                    continue
                left, right = focus_product, c["product"]
                # ensure dates present for ordering
                from django.db.models import Subquery, OuterRef
                from repanier.models.offeritem import OfferItemReadOnly
                for p in (left, right):
                    if getattr(p, "last_offer_date", None) is None:
                        p.last_offer_date = OfferItemReadOnly.objects.filter(product_id=p.pk, may_order=True).order_by("-permanence__permanence_date","-id").values_list("permanence__permanence_date", flat=True).first()
                left_rank = (0, None) if left.last_offer_date is None else (1, -left.last_offer_date.toordinal())
                right_rank = (0, None) if right.last_offer_date is None else (1, -right.last_offer_date.toordinal())
                pair_left, pair_right = (left, right) if left_rank <= right_rank else (right, left)
                same_name = _normalize_name(pair_left.long_name_v2) == _normalize_name(pair_right.long_name_v2)
                same_conditioning = _same_conditioning(pair_left, pair_right)
                pairs.append({
                    "left": pair_left,
                    "right": pair_right,
                    "score": c["score"],
                    "exact": c["exact"],
                    "same_department": c.get("same_department", False),
                    "both_departments": bool(pair_left.department_for_customer_id and pair_right.department_for_customer_id),
                    "same_name": same_name,
                    "same_conditioning": same_conditioning,
                })
        else:
            result = find_duplicate_pairs(producer_id=producer_id or None, min_score=min_score)
            if isinstance(result, dict):
                pairs = result.get("pairs", [])
                duplicate_scan_truncated = result.get("truncated", False)
                duplicate_scan_scanned = result.get("scanned", 0)
            else:
                pairs = result
                duplicate_scan_truncated = False
                duplicate_scan_scanned = len(pairs)

        if product_id:
            duplicate_scan_truncated = False
            duplicate_scan_scanned = len(pairs)

        producers = Producer.objects.filter(is_active=True).order_by("short_profile_name")
        selected_producer = producers.filter(pk=producer_id).first() if producer_id else None
        context = {
            **self.admin_site.each_context(request),
            "title": _("Potential duplicate products"),
            "opts": self.model._meta,
            "pairs": pairs,
            "producers": producers,
            "selected_producer": selected_producer,
            "focus_product": focus_product,
            "min_score": min_score,
            "duplicate_scan_truncated": duplicate_scan_truncated,
            "duplicate_scan_scanned": duplicate_scan_scanned,
        }
        return render(request, "admin/repanier/product/find_duplicates.html", context)

    def _product_merge_snapshot(self, left, right, score=None):
        from repanier.product_matching import _normalize_name, _same_conditioning
        return {
            "left_id": left.pk,
            "right_id": right.pk,
            "left_name": left.long_name_v2,
            "right_name": right.long_name_v2,
            "producer_id": left.producer_id,
            "same_name": _normalize_name(left.long_name_v2) == _normalize_name(right.long_name_v2),
            "same_conditioning": _same_conditioning(left, right),
            "left_order_unit": str(left.order_unit),
            "right_order_unit": str(right.order_unit),
            "left_avg_weight": str(left.order_average_weight),
            "right_avg_weight": str(right.order_average_weight),
            "left_reference": left.reference,
            "right_reference": right.reference,
            "left_active": left.is_active,
            "right_active": right.is_active,
            "score": score,
        }

    def _record_duplicate_decision(self, *, producer, left, right, decision, source, score=None, canonical=None, duplicate=None, user=None):
        from repanier.models.product_duplicate_decision import ProductDuplicateDecision
        try:
            ProductDuplicateDecision.objects.create(
                producer=producer,
                left_product=left,
                right_product=right,
                canonical_product=canonical,
                duplicate_product=duplicate,
                decision=decision,
                source=source,
                score=score,
                features_snapshot=self._product_merge_snapshot(left, right, score=score),
                decided_by=user if getattr(user, "is_authenticated", False) else None,
            )
        except Exception:
            # Feedback capture must not block the admin action (e.g. migration not applied yet).
            import logging
            logging.getLogger(__name__).warning("Could not record product duplicate decision", exc_info=True)

    def merge_products(self, request):
        from django.db import transaction
        from django.db.models import ProtectedError
        from repanier.models.offeritem import OfferItem, OfferItemReadOnly
        from repanier.models.product_alias import ProductAlias
        from repanier.models.product_duplicate_decision import ProductDuplicateDecision

        # The merge is an explicit, confirmed action of the duplicate
        # cleanup workflow: the order and invoice managers of the
        # coordination team may use it, like the duplicate report.
        # Only the learning screen stays restricted to the Repanier
        # administrators.
        if not (
            request.user.is_superuser
            or getattr(request.user, "is_repanier_admin", False)
            or getattr(request.user, "is_order_manager", False)
            or getattr(request.user, "is_invoice_manager", False)
        ):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied

        def _clean_id(value):
            if value is None:
                return None
            v = str(value).strip().replace("\xa0", "").replace(" ", "")
            return v if v.isdigit() else None

        left_id = _clean_id(request.GET.get("left") or request.POST.get("left"))
        right_id = _clean_id(request.GET.get("right") or request.POST.get("right"))
        products = list(
            Product.objects.filter(pk__in=[p for p in [left_id, right_id] if p])
            .select_related("producer", "department_for_customer")
        )
        products_by_id = {str(p.pk): p for p in products}
        left = products_by_id.get(str(left_id))
        right = products_by_id.get(str(right_id))
        if not left or not right or left.pk == right.pk:
            self.message_user(request, _("Select two different products to merge."), level=contrib_messages.ERROR)
            return HttpResponseRedirect(reverse("admin:product-find-duplicates"))
        if left.producer_id != right.producer_id:
            self.message_user(request, _("Products from different producers cannot be merged."), level=contrib_messages.ERROR)
            return HttpResponseRedirect(reverse("admin:product-find-duplicates") + f"?producer={left.producer_id}")

        from repanier.const import SaleStatus
        # Usage counts for confirmation
        def usage(product):
            last_offer = (
                OfferItemReadOnly.objects.filter(product_id=product.pk, may_order=True)
                .order_by("-permanence__permanence_date", "-id")
                .values_list("permanence__permanence_date", flat=True)
                .first()
            )
            return {
                "offer_items": OfferItemReadOnly.objects.filter(product_id=product.pk).count(),
                "aliases": ProductAlias.objects.filter(canonical_product_id=product.pk).count(),
                "last_offer_date": last_offer,
            }

        left_usage = usage(left)
        right_usage = usage(right)

        conflicts = list(
            OfferItemReadOnly.objects.filter(product_id=left.pk)
            .filter(permanence_id__in=OfferItemReadOnly.objects.filter(product_id=right.pk).values("permanence_id"))
            .select_related("permanence", "producer")
            .order_by("-permanence__permanence_date", "-id")[:20]
        )
        # also include the matching right-side rows for same permanences
        conflict_rows = []
        undeletable_conflicts = []
        deletable_conflicts = []
        if conflicts:
            from repanier.models.purchase import Purchase
            closed_statuses = {SaleStatus.INVOICED, SaleStatus.ARCHIVED, SaleStatus.CANCELLED}
            conflict_perm_ids = [c.permanence_id for c in conflicts]
            rows = list(
                OfferItemReadOnly.objects.filter(permanence_id__in=conflict_perm_ids, product_id__in=[left.pk, right.pk])
                .select_related("permanence", "producer", "product")
                .order_by("-permanence__permanence_date", "permanence_id", "product_id", "id")
            )
            offer_item_ids = [r.id for r in rows]
            has_purchase_ids = set(
                Purchase.objects.filter(offer_item_id__in=offer_item_ids).values_list("offer_item_id", flat=True)
            )
            for r in rows:
                r.has_purchases = r.id in has_purchase_ids
                r.permanence_is_closed = r.permanence.status in closed_statuses
                r.can_delete_conflict = (not r.has_purchases) and r.permanence_is_closed
                if r.can_delete_conflict:
                    deletable_conflicts.append(r)
                else:
                    undeletable_conflicts.append(r)
            conflict_rows = rows

        if request.method == "POST":
            canonical_id = request.POST.get("canonical")
            action = request.POST.get("action")
            if action == "delete_conflict_offer_item":
                offer_item_id = (request.POST.get("offer_item_id") or "").strip()
                canonical_id = request.POST.get("canonical")
                canonical = products_by_id.get(str(canonical_id))
                duplicate = right if canonical == left else left if canonical == right else None
                if not offer_item_id.isdigit():
                    self.message_user(request, _("Invalid offer item."), level=contrib_messages.ERROR)
                elif duplicate is None:
                    self.message_user(request, _("Please choose the canonical product to keep."), level=contrib_messages.ERROR)
                else:
                    from repanier.models.purchase import Purchase
                    from repanier.models.offeritem import OfferItem
                    closed_statuses = {SaleStatus.INVOICED, SaleStatus.ARCHIVED, SaleStatus.CANCELLED}
                    oi = OfferItem.objects.filter(
                        pk=offer_item_id,
                        product_id=duplicate.pk,
                        permanence_id__in=OfferItemReadOnly.objects.filter(product_id=left.pk).values("permanence_id"),
                    ).filter(
                        permanence_id__in=OfferItemReadOnly.objects.filter(product_id=right.pk).values("permanence_id"),
                    ).select_related("permanence", "product").first()
                    if oi is None:
                        self.message_user(request, _("Conflicting offer item not found (only the duplicate/source line can be deleted)."), level=contrib_messages.ERROR)
                    elif Purchase.objects.filter(offer_item_id=oi.pk).exists():
                        self.message_user(request, _("Cannot delete this offer item because purchases are linked to it."), level=contrib_messages.ERROR)
                    elif oi.permanence.status not in closed_statuses:
                        self.message_user(request, _("Cannot delete this offer item because the permanence is not closed (invoiced/cancelled/archived)."), level=contrib_messages.ERROR)
                    else:
                        perm_label = getattr(oi.permanence, "get_permanence_display", lambda: str(oi.permanence))()
                        oi.delete()
                        self.message_user(request, format_html(_("Conflicting offer item {} deleted for {} ({}). You can now retry the merge."), oi.pk, oi.product, perm_label))
                return HttpResponseRedirect(reverse("admin:product-merge") + f"?left={left.pk}&right={right.pk}")
            if action == "not_duplicate":
                self._record_duplicate_decision(
                    producer=left.producer, left=left, right=right,
                    decision=ProductDuplicateDecision.DECISION_NOT_DUPLICATE,
                    source=ProductDuplicateDecision.SOURCE_FIND_DUPLICATES,
                    user=request.user,
                )
                self.message_user(request, _("Pair marked as not a duplicate."))
                return HttpResponseRedirect(reverse("admin:product-find-duplicates") + f"?producer={left.producer_id}")

            canonical = products_by_id.get(str(canonical_id))
            duplicate = right if canonical == left else left if canonical == right else None
            if canonical is None or duplicate is None:
                self.message_user(request, _("Please choose the canonical product to keep."), level=contrib_messages.ERROR)
            else:
                # Double click guard: the merge is slow enough for a second
                # click to race the first POST. The two product rows are
                # locked for the whole merge and an already merged pair is
                # politely refused instead of merged twice.
                with transaction.atomic():
                    list(
                        Product.objects.filter(pk__in=[left.pk, right.pk]).select_for_update()
                    )
                    if ProductDuplicateDecision.objects.filter(
                        decision=ProductDuplicateDecision.DECISION_MERGED,
                        canonical_product_id=canonical.pk,
                        duplicate_product_id=duplicate.pk,
                    ).exists():
                        self.message_user(request, _("These products have already been merged."))
                        return HttpResponseRedirect(
                            reverse("admin:product-find-duplicates") + f"?producer={left.producer_id}"
                        )
                    duplicate.refresh_from_db(fields=["is_active"])
                    if not duplicate.is_active:
                        self.message_user(
                            request,
                            _("The duplicate product is no longer active: nothing to merge."),
                            level=contrib_messages.WARNING,
                        )
                        return HttpResponseRedirect(
                            reverse("admin:product-find-duplicates") + f"?producer={left.producer_id}"
                        )
                    # Safety checks
                    duplicate_offer_items = OfferItemReadOnly.objects.filter(product_id=duplicate.pk)
                    duplicate_offer_item_count = duplicate_offer_items.count()
                    conflict_qs = (
                        OfferItemReadOnly.objects.filter(product_id=duplicate.pk)
                        .filter(permanence_id__in=OfferItemReadOnly.objects.filter(product_id=canonical.pk).values("permanence_id"))
                        .select_related("permanence")
                        .order_by("-permanence__permanence_date", "-id")
                    )
                    conflict = conflict_qs.first()
                    if conflict:
                        from repanier.models.purchase import Purchase
                        closed_statuses = {SaleStatus.INVOICED, SaleStatus.ARCHIVED, SaleStatus.CANCELLED}
                        conflict_perm_ids = list(conflict_qs.values_list("permanence_id", flat=True).distinct())
                        duplicate_rows = list(
                            OfferItem.objects.filter(product_id=duplicate.pk, permanence_id__in=conflict_perm_ids)
                            .select_related("permanence")
                        )
                        undeletable = []
                        deletable = []
                        for row in duplicate_rows:
                            if Purchase.objects.filter(offer_item_id=row.pk).exists() or row.permanence.status not in closed_statuses:
                                undeletable.append(row)
                            else:
                                deletable.append(row)
                        if undeletable:
                            labels = []
                            seen = set()
                            for row in undeletable:
                                if row.permanence_id in seen:
                                    continue
                                seen.add(row.permanence_id)
                                labels.append(getattr(row.permanence, "get_permanence_display", lambda: str(row.permanence))())
                            self.message_user(
                                request,
                                format_html(_("The merge cannot be completed because both products were purchased in the same permanence: {}."), ", ".join(labels)),
                                level=contrib_messages.ERROR,
                            )
                        else:
                            # delete duplicate-side conflicting rows then merge
                            for row in deletable:
                                row.delete()
                            try:
                                with transaction.atomic():
                                    OfferItemReadOnly.objects.filter(product_id=duplicate.pk).update(product_id=canonical.pk)
                                    for alias in ProductAlias.objects.filter(canonical_product_id=duplicate.pk):
                                        if ProductAlias.objects.filter(canonical_product_id=canonical.pk, alias_label=alias.alias_label).exclude(pk=alias.pk).exists():
                                            alias.delete()
                                        else:
                                            alias.canonical_product_id = canonical.pk
                                            alias.save(update_fields=["canonical_product"])
                                    dup_name = (duplicate.long_name_v2 or "").strip()
                                    if dup_name:
                                        ProductAlias.objects.get_or_create(
                                            canonical_product_id=canonical.pk,
                                            alias_label=dup_name,
                                            defaults={"confidence": 100, "manually_validated": True},
                                        )
                                    duplicate.is_active = False
                                    duplicate.is_into_offer = False
                                    duplicate.save(update_fields=["is_active", "is_into_offer"])
                                    self._record_duplicate_decision(
                                        producer=left.producer, left=left, right=right,
                                        decision=ProductDuplicateDecision.DECISION_MERGED,
                                        source=ProductDuplicateDecision.SOURCE_MERGE,
                                        canonical=canonical, duplicate=duplicate,
                                        user=request.user,
                                    )
                                self.message_user(
                                    request,
                                    format_html(
                                        _("Products merged. Kept: {}. Deactivated duplicate: {}. Conflicting duplicate offer lines were deleted and remaining history was repointed."),
                                        canonical.get_long_name() or canonical.reference or canonical.pk,
                                        duplicate.get_long_name() or duplicate.reference or duplicate.pk,
                                    ),
                                )
                                return HttpResponseRedirect(reverse("admin:product-find-duplicates") + f"?producer={left.producer_id}")
                            except ProtectedError:
                                self.message_user(request, _("Cannot merge: the duplicate product is still referenced by protected records."), level=contrib_messages.ERROR)
                    else:
                        try:
                            with transaction.atomic():
                                # Repoint offer items to canonical (OfferItem is a snapshot; history stays intact).
                                OfferItemReadOnly.objects.filter(product_id=duplicate.pk).update(product_id=canonical.pk)
                                # Reassign aliases from duplicate to canonical when safe.
                                for alias in ProductAlias.objects.filter(canonical_product_id=duplicate.pk):
                                    if ProductAlias.objects.filter(canonical_product_id=canonical.pk, alias_label=alias.alias_label).exclude(pk=alias.pk).exists():
                                        alias.delete()
                                    else:
                                        alias.canonical_product_id = canonical.pk
                                        alias.save(update_fields=["canonical_product"])
                                # Keep a trace of merged name.
                                dup_name = (duplicate.long_name_v2 or "").strip()
                                if dup_name:
                                    ProductAlias.objects.get_or_create(
                                        canonical_product_id=canonical.pk,
                                        alias_label=dup_name,
                                        defaults={"confidence": 100, "manually_validated": True},
                                    )
                                duplicate.is_active = False
                                duplicate.is_into_offer = False
                                duplicate.save(update_fields=["is_active", "is_into_offer"])
                                self._record_duplicate_decision(
                                    producer=left.producer, left=left, right=right,
                                    decision=ProductDuplicateDecision.DECISION_MERGED,
                                    source=ProductDuplicateDecision.SOURCE_MERGE,
                                    canonical=canonical, duplicate=duplicate,
                                    user=request.user,
                                )
                            self.message_user(
                                request,
                                format_html(
                                    _("Products merged. Kept: {}. Deactivated duplicate: {}. Offer history lines were repointed to the kept product."),
                                    canonical.get_long_name() or canonical.reference or canonical.pk,
                                    duplicate.get_long_name() or duplicate.reference or duplicate.pk,
                                ),
                            )
                            return HttpResponseRedirect(reverse("admin:product-find-duplicates") + f"?producer={left.producer_id}")
                        except ProtectedError:
                            self.message_user(request, _("Cannot merge: the duplicate product is still referenced by protected records."), level=contrib_messages.ERROR)


        context = {
            **self.admin_site.each_context(request),
            "title": _("Merge duplicate products"),
            "opts": self.model._meta,
            "left": left,
            "right": right,
            "left_usage": left_usage,
            "right_usage": right_usage,
            "conflict_rows": conflict_rows,
        }
        return render(request, "admin/repanier/product/merge_products.html", context)

    def duplicate_learning(self, request):
        from django.core.exceptions import PermissionDenied
        from repanier.product_matching import find_duplicate_pairs

        if not (request.user.is_superuser or getattr(request.user, "is_repanier_admin", False)):
            raise PermissionDenied

        producer_id = request.GET.get("producer")
        try:
            min_score = int(request.GET.get("min_score", "75") or 75)
        except ValueError:
            min_score = 75
        min_score = max(0, min(100, min_score))
        try:
            limit = int(request.GET.get("limit", "50") or 50)
        except ValueError:
            limit = 50
        limit = max(1, min(200, limit))
        result = find_duplicate_pairs(producer_id=producer_id or None, min_score=min_score, limit=limit)
        if isinstance(result, dict):
            pairs = result.get("pairs", [])
            duplicate_scan_truncated = result.get("truncated", False)
            duplicate_scan_scanned = result.get("scanned", 0)
        else:
            pairs = result
            duplicate_scan_truncated = False
            duplicate_scan_scanned = len(pairs)
        producers = Producer.objects.filter(is_active=True).order_by("short_profile_name")
        selected_producer = producers.filter(pk=producer_id).first() if producer_id else None
        context = {
            **self.admin_site.each_context(request),
            "title": _("Product duplicate review"),
            "opts": self.model._meta,
            "pairs": pairs,
            "producers": producers,
            "selected_producer": selected_producer,
            "min_score": min_score,
            "limit": limit,
            "duplicate_scan_truncated": duplicate_scan_truncated,
            "duplicate_scan_scanned": duplicate_scan_scanned,
        }
        return render(request, "admin/repanier/product/duplicate_learning.html", context)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "merge/",
                self.admin_site.admin_view(self.merge_products),
                name="product-merge",
            ),
            path(
                "duplicate-learning/",
                self.admin_site.admin_view(self.duplicate_learning),
                name="product-duplicate-learning",
            ),
            path(
                "find-duplicates/",
                self.admin_site.admin_view(self.find_duplicates),
                name="product-find-duplicates",
            ),
            path(
                "<int:product_id>/duplicate-product/",
                self.admin_site.admin_view(self.duplicate_product),
                name="duplicate-product",
            ),
            path(
                "<int:product_id>/inline-update/",
                self.admin_site.admin_view(self.inline_update),
                name="product-inline-update",
            ),
            path(
                "<int:product_id>/apply-last-price/",
                self.admin_site.admin_view(self.apply_last_price),
                name="product-apply-last-price",
            ),
            path(
                "order-preview/",
                self.admin_site.admin_view(self.order_preview),
                name="product-order-preview",
            ),
            path(
                "<int:product_id>/order-preview/",
                self.admin_site.admin_view(self.order_preview),
                name="product-order-preview-existing",
            ),
        ]
        return custom_urls + urls

    def _preview_decimal(self, request, name, default=DECIMAL_ZERO):
        from decimal import Decimal, InvalidOperation
        raw = request.POST.get(name)
        if raw is None:
            raw = request.POST.get(f"{name}_0")
        if raw is None or raw == "":
            return default
        try:
            return Decimal(str(raw).replace(",", ".").strip())
        except (InvalidOperation, ValueError):
            return default

    def _preview_bool(self, request, name, default=False):
        if name not in request.POST:
            # unchecked checkbox is absent in POST; keep default when field not posted at all
            return default
        return request.POST.get(name) in ("on", "true", "1", "True")

    def order_preview(self, request, product_id=None):
        from django.http import HttpResponse, HttpResponseBadRequest
        from django.template.loader import render_to_string

        if request.method != "POST":
            return HttpResponseBadRequest("POST required")

        user = request.user
        if not (user.is_order_manager or user.is_invoice_manager or user.is_repanier_staff):
            return HttpResponse(status=403)

        # Base on existing product when editing, else new.
        if product_id:
            product = Product.objects.filter(pk=product_id).first()
            if product is None:
                return HttpResponseBadRequest("Unknown product")
        else:
            product = Product()

        try:
            return self._order_preview_response(request, product)
        except Exception as e:
            return HttpResponse(
                '<div class="help" style="color:#b94a48;">Preview error: {}</div>'.format(e)
            )

    def _order_preview_response(self, request, product):
        from django.http import HttpResponse
        from django.template.loader import render_to_string

        # Apply posted values (best-effort)
        order_unit = request.POST.get("order_unit")
        if order_unit:
            product.order_unit = order_unit
        long_name = request.POST.get("long_name_v2")
        if long_name is not None:
            product.long_name_v2 = long_name
        producer_id = request.POST.get("producer")
        if producer_id:
            try:
                product.producer_id = int(producer_id)
            except (TypeError, ValueError):
                pass
        # checkboxes: absent means unchecked when the full form is posted
        product.wrapped = request.POST.get("wrapped") in ("on", "true", "1", "True")

        product.customer_minimum_order_quantity = self._preview_decimal(request, "customer_minimum_order_quantity", product.customer_minimum_order_quantity or DECIMAL_ZERO)
        product.customer_increment_order_quantity = self._preview_decimal(request, "customer_increment_order_quantity", product.customer_increment_order_quantity or DECIMAL_ZERO)
        product.customer_alert_order_quantity = self._preview_decimal(request, "customer_alert_order_quantity", getattr(product, "customer_alert_order_quantity", DECIMAL_ZERO) or DECIMAL_ZERO)
        product.stock = self._preview_decimal(request, "stock", product.stock or DECIMAL_ZERO)
        product.order_average_weight = self._preview_decimal(request, "order_average_weight", product.order_average_weight or DECIMAL_ONE)

        producer_price = self._preview_decimal(request, "producer_unit_price", getattr(product.producer_unit_price, "amount", DECIMAL_ZERO) or DECIMAL_ZERO)
        unit_deposit = self._preview_decimal(request, "unit_deposit", getattr(product.unit_deposit, "amount", DECIMAL_ZERO) or DECIMAL_ZERO)
        customer_price = self._preview_decimal(request, "customer_unit_price", getattr(product.customer_unit_price, "amount", DECIMAL_ZERO) or DECIMAL_ZERO)
        # Use producer price + deposit as indicative unit amount for preview.
        unit_price_amount = (producer_price + unit_deposit).quantize(RoundUpTo.TWO_DECIMALS)
        # Best-effort update prices for name preview
        try:
            product.producer_unit_price = producer_price
        except Exception:
            pass
        try:
            product.unit_deposit = unit_deposit
        except Exception:
            pass
        try:
            product.customer_unit_price = customer_price
        except Exception:
            pass
        vat_level = request.POST.get("vat_level")
        if vat_level:
            try:
                product.vat_level = vat_level
            except Exception:
                pass

        # Recalculate customer price from producer price using producer multiplier.
        try:
            if product.producer_id:
                # ensure producer relation is available
                _producer = product.producer
                product.recalculate_prices()
                # keep preview unit amount consistent with recalculated values
                unit_price_amount = (product.customer_unit_price.amount + (product.unit_deposit.amount if product.unit_deposit else DECIMAL_ZERO)).quantize(RoundUpTo.TWO_DECIMALS)
        except Exception:
            pass

        warnings = []
        q_min = product.customer_minimum_order_quantity or DECIMAL_ZERO
        q_step = product.customer_increment_order_quantity or DECIMAL_ZERO
        stock_limited = bool(product.stock and product.stock > DECIMAL_ZERO)
        try:
            q_alert = product.get_q_alert()
        except Exception:
            q_alert = q_min * LIMIT_ORDER_QTY_ITEM if q_min > DECIMAL_ZERO else DECIMAL_ZERO

        if q_min <= DECIMAL_ZERO:
            warnings.append(_("Minimum order quantity should be greater than zero."))
        if q_step <= DECIMAL_ZERO:
            warnings.append(_("Order increment should be greater than zero."))
        if q_min > DECIMAL_ZERO and q_step > DECIMAL_ZERO and q_step < q_min:
            # not always wrong, but worth warning
            warnings.append(_("Increment is smaller than minimum quantity."))
        if q_min > q_alert:
            warnings.append(_("Minimum quantity is greater than available quantity/stock: members will see \"Sold out\"."))

        options = []
        if q_min > DECIMAL_ZERO and q_step > DECIMAL_ZERO and q_min <= q_alert:
            q_valid = q_min
            counter = 0
            while q_valid <= q_alert and counter <= LIMIT_ORDER_QTY_ITEM:
                counter += 1
                label = product.get_display(
                    qty=q_valid,
                    order_unit=product.order_unit,
                    unit_price_amount=unit_price_amount,
                )
                options.append({"value": q_valid, "label": label})
                if q_valid < q_step:
                    q_valid = q_step
                else:
                    q_valid = q_valid + q_step

        if product.order_unit in (OrderUnit.KG, OrderUnit.PC_KG) and not product.wrapped:
            warnings.append(_("Not wrapped: member will be asked for the actual weight/amount at ordering."))

        long_name_display = ""
        try:
            if product.id is not None:
                long_name_display = product.get_long_name_with_customer_price()
            else:
                long_name_display = product.get_long_name(customer_price=True)
        except Exception:
            long_name_display = product.long_name_v2 or ""

        context = {
            "options": options,
            "warnings": warnings,
            "q_min": q_min,
            "q_step": q_step,
            "q_alert": q_alert,
            "stock_limited": stock_limited,
            "unit_price_amount": unit_price_amount,
            "order_unit": product.order_unit,
            "long_name_display": long_name_display,
            "debug_values": "unit={} min_raw={} step_raw={} stock_raw={}".format(
                request.POST.get("order_unit"),
                request.POST.get("customer_minimum_order_quantity"),
                request.POST.get("customer_increment_order_quantity"),
                request.POST.get("stock"),
            ) if not options else "",
        }
        html = render_to_string("admin/repanier/product/order_preview.html", context, request=request)
        return HttpResponse(html)

    def get_long_name_with_customer_price(self, product):
        return format_html(
            '<span id="product-long-name-{}">{}</span>',
            product.pk,
            product.get_long_name_with_customer_price(),
        )

    get_long_name_with_customer_price.short_description = _("Customer tariff")
    get_long_name_with_customer_price.admin_order_field = "long_name_v2"

    def _attach_last_offer_price(self, product):
        if hasattr(product, "last_offer_unit_price"):
            return
        from repanier.const import SaleStatus
        from repanier.models.offeritem import OfferItemReadOnly

        last_offer = (
            OfferItemReadOnly.objects.filter(
                product_id=product.id,
                permanence__status__in=[
                    SaleStatus.SEND,
                    SaleStatus.INVOICED,
                    SaleStatus.ARCHIVED,
                ],
            )
            .order_by("-permanence__permanence_date", "-id")
            .select_related("permanence")
            .first()
        )
        if last_offer is None:
            product.last_offer_unit_price = None
            product.last_offer_permanence_date = None
        else:
            product.last_offer_unit_price = last_offer.producer_unit_price.amount
            product.last_offer_permanence_date = last_offer.permanence.permanence_date

    def _get_last_offer_price_diff(self, product):
        last = getattr(product, "last_offer_unit_price", None)
        if last is None:
            return None
        from decimal import Decimal

        last_amount = last.amount if hasattr(last, "amount") else Decimal(str(last))
        current = product.producer_unit_price.amount
        if last_amount == current:
            return None
        return last_amount

    def _render_inline_price(self, product, error=None, display_value=None, saved=False):
        from decimal import Decimal, ROUND_HALF_UP
        from django.utils.formats import date_format
        from django.utils.html import escape
        import repanier.apps as repanier_apps

        self._attach_last_offer_price(product)

        amount = product.producer_unit_price.amount
        if product.order_unit == OrderUnit.DEPOSIT:
            amount = abs(amount)
        value = display_value if display_value is not None else amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        currency_after = repanier_apps.REPANIER_SETTINGS_AFTER_AMOUNT
        if repanier_apps.REPANIER_SETTINGS_CURRENCY_DISPLAY == "?":
            currency_icon = mark_safe('<i class="fas fa-euro-sign"></i>')
        else:
            currency_icon = escape(repanier_apps.REPANIER_SETTINGS_CURRENCY_DISPLAY)
        prefix = "" if currency_after else format_html('<span class="repanier-money-input-icon">{}</span>', currency_icon)
        suffix = format_html('<span class="repanier-money-input-icon">{}</span>', currency_icon) if currency_after else ""
        error_html = (
            format_html('<div style="color:#ba2121;font-size:11px;">{}</div>', error)
            if error else ""
        )
        diff_html = mark_safe("")
        last_amount = self._get_last_offer_price_diff(product)
        last_raw = getattr(product, "last_offer_unit_price", None)
        if last_amount is not None and not error:
            display_last = last_amount
            if product.order_unit == OrderUnit.DEPOSIT:
                display_last = abs(display_last)
            display_last = display_last.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            last_date = getattr(product, "last_offer_permanence_date", None)
            date_txt = date_format(last_date, "SHORT_DATE_FORMAT") if last_date else ""
            apply_url = reverse("admin:product-apply-last-price", args=[product.pk])
            diff_html = format_html(
                '<div style="margin-top:4px; font-size:11px; color:#9a6700; line-height:1.3;">'
                '<span>{} {}{}</span> '
                '<button type="button" class="button" style="padding:0 6px; min-width:0; font-size:11px; line-height:1.6;" '
                'hx-post="{}" hx-target="#product-price-{}" hx-swap="outerHTML">{}</button>'
                '</div>',
                _("Last invoiced:"),
                display_last,
                format_html(" ({})", date_txt) if date_txt else "",
                apply_url,
                product.pk,
                _("Apply"),
            )
        elif last_raw is None and not error:
            diff_html = format_html(
                '<div style="margin-top:4px; font-size:11px; color:#888; line-height:1.3;">{}</div>',
                _("Never sold"),
            )
        if saved and not error:
            saved_html = format_html('<span class="repanier-money-input-icon repanier-inline-saved" data-saved="1" style="color:#1f7a3a;width:2.2em;padding:0;text-align:center;flex:0 0 2.2em;" title="{}">&#10003;</span>', _('Saved'))
        else:
            saved_html = mark_safe('<span class="repanier-money-input-icon repanier-inline-saved" style="color:#1f7a3a;width:2.2em;padding:0;text-align:center;flex:0 0 2.2em;">&nbsp;</span>')
        post_url = reverse("admin:product-inline-update", args=[product.pk])
        return format_html(
            '<span id="product-price-{}">'
            '<span class="repanier-money-input-container">'
            '{}'
            '<span class="repanier-money-input-calculator" title="{}"><i class="fa-solid fa-calculator"></i></span>'
            '<input type="text" name="value" value="{}" class="repanier-money-input-field" style="width:90px;" '
            'form="product-inline-noform" '
            'hx-post="{}" hx-target="#product-price-{}" hx-swap="outerHTML" hx-trigger="change" '
            'hx-vals=\'{{"field":"producer_unit_price"}}\' hx-include="this" '
            'oninput="this.value=evaluateAsFloat(this.value)" '
            'onkeydown="if(event.key===\'Enter\'){{event.preventDefault();this.dispatchEvent(new Event(\'change\',{{bubbles:true}}));}}">'
            '{}'
            '{}'
            '</span>{}{}'
            '</span>',
            product.pk,
            prefix,
            _("Calculator: type a formula like 4*2,20= and the field keeps only the result (decimal comma, a dot groups thousands)."),
            value,
            post_url,
            product.pk,
            suffix,
            saved_html,
            error_html,
            diff_html,
        )

    def _render_inline_stock(self, product, error=None, display_value=None, saved=False):
        from decimal import Decimal

        value = product.stock
        # avoid normalize() scientific notation (e.g. 10 -> 1E+1)
        if value == value.to_integral_value():
            display = str(value.quantize(Decimal("1")))
        else:
            display = format(value.normalize(), "f").rstrip("0").rstrip(".")
        if display_value is not None:
            display = display_value
        error_html = (
            format_html('<div style="color:#ba2121;font-size:11px;">{}</div>', error)
            if error else ""
        )
        if saved and not error:
            saved_html = format_html('<span class="repanier-money-input-icon repanier-inline-saved" data-saved="1" style="color:#1f7a3a;width:2.2em;padding:0;text-align:center;flex:0 0 2.2em;" title="{}">&#10003;</span>', _('Saved'))
        else:
            saved_html = mark_safe('<span class="repanier-money-input-icon repanier-inline-saved" style="color:#1f7a3a;width:2.2em;padding:0;text-align:center;flex:0 0 2.2em;">&nbsp;</span>')
        post_url = reverse("admin:product-inline-update", args=[product.pk])
        return format_html(
            '<span id="product-stock-{}">'
            '<span class="repanier-money-input-container">'
            '<input type="text" name="value" value="{}" class="repanier-money-input-field" style="width:80px;" '
            'form="product-inline-noform" '
            'hx-post="{}" hx-target="#product-stock-{}" hx-swap="outerHTML" hx-trigger="change" '
            'hx-vals=\'{{"field":"stock"}}\' hx-include="this" '
            'onkeydown="if(event.key===\'Enter\'){{event.preventDefault();this.dispatchEvent(new Event(\'change\',{{bubbles:true}}));}}">'
            '{}' 
            '</span>{}'
            '</span>',
            product.pk,
            display,
            post_url,
            product.pk,
            saved_html,
            error_html,
        )

    def get_htmx_producer_unit_price(self, product):
        return self._render_inline_price(product)

    get_htmx_producer_unit_price.short_description = _("Producer unit price")
    get_htmx_producer_unit_price.admin_order_field = "producer_unit_price"

    def get_htmx_stock(self, product):
        return self._render_inline_stock(product)

    get_htmx_stock.short_description = _("Stock")
    get_htmx_stock.admin_order_field = "stock"

    def inline_update(self, request, product_id, product=None):
        from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
        from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden

        if request.method != "POST":
            return HttpResponseBadRequest("POST required")
        if not self.has_change_permission(request):
            return HttpResponseForbidden("Forbidden")

        product = Product.objects.filter(id=product_id).select_related("producer").first()
        if product is None:
            return HttpResponseBadRequest("Unknown product")

        field = request.POST.get("field")
        raw_value = (request.POST.get("value") or "").strip().replace(" ", "").replace("\u00a0", "")

        try:
            return self._inline_update_field(request, product, field, raw_value)
        except Exception as e:
            if field == "producer_unit_price":
                return HttpResponse(self._render_inline_price(product, error=str(e), display_value=raw_value))
            if field == "stock":
                return HttpResponse(self._render_inline_stock(product, error=str(e), display_value=raw_value))
            return HttpResponseBadRequest(str(e))

    def _inline_update_field(self, request, product, field, raw_value):
        from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
        from django.http import HttpResponse, HttpResponseBadRequest

        if field == "producer_unit_price":
            # accept decimal comma or dot
            raw = raw_value.replace(",", ".")
            try:
                amount = Decimal(raw)
            except (InvalidOperation, ValueError):
                return HttpResponse(self._render_inline_price(product, error=_("Invalid value: %(value)s") % {"value": raw_value}, display_value=raw_value))
            if amount < DECIMAL_ZERO:
                return HttpResponse(self._render_inline_price(product, error=_("The price must be greater than or equal to zero."), display_value=raw_value))
            if product.order_unit == OrderUnit.DEPOSIT:
                amount = -abs(amount)
            from repanier.fields.RepanierMoneyField import RepanierMoney
            product.producer_unit_price = RepanierMoney(
                amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            )
            product.recalculate_prices()
            product.save(update_fields=["producer_unit_price", "producer_vat", "customer_unit_price", "customer_vat"])
            response = HttpResponse(self._render_inline_price(product, saved=True))
            # refresh the customer price/name cell (depends on price)
            name_html = format_html(
                '<span id="product-long-name-{}" hx-swap-oob="true">{}</span>',
                product.pk,
                product.get_long_name_with_customer_price(),
            )
            response.write(name_html)
            return response

        if field == "stock":
            raw = raw_value.replace(",", ".")
            try:
                stock = Decimal(raw)
            except (InvalidOperation, ValueError):
                return HttpResponse(self._render_inline_stock(product, error=_("Invalid value: %(value)s") % {"value": raw_value}, display_value=raw_value))
            if stock < DECIMAL_ZERO:
                return HttpResponse(self._render_inline_stock(product, error=_("The stock must be greater than or equal to zero."), display_value=raw_value))
            # enforce integer stock for piece-like units (same rule as admin form)
            if product.order_unit in {
                OrderUnit.PC,
                OrderUnit.PC_PRICE_KG,
                OrderUnit.PC_PRICE_LT,
                OrderUnit.PC_PRICE_PC,
                OrderUnit.PC_KG,
            } and stock != stock.to_integral_value():
                return HttpResponse(self._render_inline_stock(product, error=_("The stock must be an integer."), display_value=raw_value))
            product.stock = stock
            product.save(update_fields=["stock"])
            return HttpResponse(self._render_inline_stock(product, saved=True))

        return HttpResponseBadRequest("Unknown field")

    def apply_last_price(self, request, product_id, product=None):
        from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
        from repanier.const import SaleStatus
        from repanier.models.offeritem import OfferItemReadOnly

        if request.method != "POST":
            return HttpResponseBadRequest("POST required")
        if not self.has_change_permission(request):
            return HttpResponseForbidden("Forbidden")

        product = Product.objects.filter(id=product_id).select_related("producer").first()
        if product is None:
            return HttpResponseBadRequest("Unknown product")

        last_offer = (
            OfferItemReadOnly.objects.filter(
                product_id=product.id,
                permanence__status__in=[
                    SaleStatus.SEND,
                    SaleStatus.INVOICED,
                    SaleStatus.ARCHIVED,
                ],
            )
            .order_by("-permanence__permanence_date", "-id")
            .only("producer_unit_price", "permanence_id")
            .first()
        )
        if last_offer is None:
            return HttpResponse(self._render_inline_price(product, error=str(_("No recent invoiced price found."))))

        last_amount = last_offer.producer_unit_price.amount
        if last_amount == product.producer_unit_price.amount:
            product.last_offer_unit_price = last_amount
            product.last_offer_permanence_date = None
            return HttpResponse(self._render_inline_price(product, saved=True))

        product.producer_unit_price = last_offer.producer_unit_price
        product.recalculate_prices()
        product.save(
            update_fields=["producer_unit_price", "producer_vat", "customer_unit_price", "customer_vat"]
        )
        product.last_offer_unit_price = product.producer_unit_price.amount
        product.last_offer_permanence_date = None
        response = HttpResponse(self._render_inline_price(product, saved=True))
        name_html = format_html(
            '<span id="product-long-name-{}" hx-swap-oob="true">{}</span>',
            product.pk,
            product.get_long_name_with_customer_price(),
        )
        response.write(name_html)
        return response

    def get_row_actions(self, product):
        return format_html(
            '<div class="repanier-button-row">'
            '<a class="repanier-a-tooltip repanier-a-info" href="{}" data-repanier-tooltip="{}"><i class="fas fa-retweet"></i></a>'
            "{}"
            "</div>",
            add_filter(reverse("admin:duplicate-product", args=[product.pk])),
            _("Duplicate"),
            product.get_html_admin_is_into_offer(),
            _("In offer"),
        )

    get_row_actions.short_description = EMPTY_STRING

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

    def save_model(self, request, product, form, change):
        super().save_model(request, product, form, change)
        changed = set(getattr(form, "changed_data", []))
        if not ({"long_name_v2", "producer", "reference"} & changed):
            return
        candidates = getattr(form, "duplicate_candidates", [])
        if not candidates:
            return
        duplicates_url = reverse("admin:product-find-duplicates") + f"?product={product.pk}"
        links = []
        for candidate in candidates:
            duplicate = candidate["product"]
            links.append(
                format_html(
                    "{} ({}%)",
                    duplicate.get_long_name() or duplicate.reference or f"#{duplicate.pk}",
                    candidate["score"],
                )
            )
        self.message_user(
            request,
            format_html(
                '{} <a href="{}">{}</a> — {}',
                _("Possible duplicate product(s) for this producer:"),
                duplicates_url,
                _("Review duplicates"),
                format_html(", ".join(["{}"] * len(links)), *links),
            ),
            level=contrib_messages.WARNING,
        )

    def get_queryset(self, request):
        from django.db.models import OuterRef, Subquery
        from repanier.const import SaleStatus
        from repanier.models.offeritem import OfferItemReadOnly

        qs = super().get_queryset(request)
        qs = qs.filter(is_box=False).exclude(order_unit=OrderUnit.MEMBERSHIP_FEE)
        latest_price = (
            OfferItemReadOnly.objects.filter(
                product_id=OuterRef("pk"),
                permanence__status__in=[
                    SaleStatus.SEND,
                    SaleStatus.INVOICED,
                    SaleStatus.ARCHIVED,
                ],
            )
            .order_by("-permanence__permanence_date", "-id")
            .values("producer_unit_price")[:1]
        )
        latest_permanence_date = (
            OfferItemReadOnly.objects.filter(
                product_id=OuterRef("pk"),
                permanence__status__in=[
                    SaleStatus.SEND,
                    SaleStatus.INVOICED,
                    SaleStatus.ARCHIVED,
                ],
            )
            .order_by("-permanence__permanence_date", "-id")
            .values("permanence__permanence_date")[:1]
        )
        return qs.annotate(
            last_offer_unit_price=Subquery(latest_price),
            last_offer_permanence_date=Subquery(latest_permanence_date),
        )

    def get_import_formats(self):
        """
        Returns available import formats.
        """
        return [f for f in (XLSX, CSV) if f().can_import()]

    def get_export_formats(self):
        """
        Returns available export formats.
        """
        return [f for f in (XLSX, CSV) if f().can_export()]

    class Media:
        js = (
            "admin/js/jquery.init.js",
            "repanier/htmx/js/htmx.min.js",
            get_repanier_static_name("js/admin/calculator-parser.js"),
            get_repanier_static_name("js/admin/product_inline_edit.js"),
        )
