from decimal import Decimal

from django import forms
from django.contrib import admin
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from repanier.accounting_policy import AccountingPolicy
from repanier.const import DECIMAL_ZERO, SaleStatus
from repanier.fields.RepanierMoneyField import RepanierMoney
from repanier.models.preparation import (
    DepositContainerType,
    DepositReceipt,
    PreparationSyncEvent,
)
from repanier.tools import sint


class DepositsEnabledAdminMixin:
    def has_module_permission(self, request):
        return AccountingPolicy.use_deposits() and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return AccountingPolicy.use_deposits() and super().has_view_permission(request, obj=obj)

    def has_add_permission(self, request):
        return AccountingPolicy.use_deposits() and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return AccountingPolicy.use_deposits() and super().has_change_permission(request, obj=obj)

    def has_delete_permission(self, request, obj=None):
        return AccountingPolicy.use_deposits() and super().has_delete_permission(request, obj=obj)


@admin.register(DepositContainerType)
class DepositContainerTypeAdmin(DepositsEnabledAdminMixin, admin.ModelAdmin):
    list_display = ("label", "code", "unit_credit", "is_active", "sort_order")
    list_editable = ("is_active", "sort_order")
    list_filter = ("is_active",)
    search_fields = ("label", "code")
    ordering = ("sort_order", "label")

    def get_fields(self, request, obj=None):
        return ["code", "label", "unit_credit", "is_active", "sort_order"]


class DepositReceiptAdminForm(forms.ModelForm):
    class Meta:
        model = DepositReceipt
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()
        customer = cleaned_data.get("customer") or self.instance.customer_id
        permanence = cleaned_data.get("permanence") or self.instance.permanence
        if not customer:
            self.add_error("customer", _("This field is required."))
        if permanence is not None and permanence.status in {
            SaleStatus.INVOICED,
            SaleStatus.ARCHIVED,
        }:
            self.add_error(
                "permanence",
                _("A deposit return cannot be recorded on an invoiced or archived permanence."),
            )
        returned = sint(cleaned_data.get("returned_count"))
        missing = sint(cleaned_data.get("missing_count"))
        if returned < 0:
            self.add_error("returned_count", _("The value must be zero or positive."))
        if missing < 0:
            self.add_error("missing_count", _("The value must be zero or positive."))
        return cleaned_data


@admin.register(DepositReceipt)
class DepositReceiptAdmin(DepositsEnabledAdminMixin, admin.ModelAdmin):
    form = DepositReceiptAdminForm
    list_display = (
        "permanence",
        "customer",
        "container_type",
        "returned_count",
        "missing_count",
        "credit_amount",
        "accounting_status",
        "client_timestamp",
    )
    list_filter = ("accounting_status", "status", "container_type")
    search_fields = (
        "permanence__short_name_v2",
        "customer__short_basket_name",
        "customer__user__email",
        "container_type__label",
        "container_type__code",
    )
    autocomplete_fields = ("customer", "container_type")
    raw_id_fields = ("permanence",)
    ordering = ("-client_timestamp", "-id")
    date_hierarchy = "client_timestamp"
    readonly_fields = ("credit_amount", "status", "accounting_status", "accounting_applied_at", "server_timestamp", "uuid")

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "permanence",
                    "customer",
                    "container_type",
                    ("returned_count", "missing_count"),
                    "credit_amount",
                )
            },
        ),
        (
            _("Status"),
            {
                "fields": ("status", "accounting_status", "accounting_applied_at", "client_timestamp", "server_timestamp", "uuid"),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            # Keep simple: allow correction of counts, but not identity links.
            for field in ("permanence", "customer", "container_type"):
                if field not in readonly:
                    readonly.append(field)
        return readonly

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related("permanence", "customer", "container_type")

    def save_model(self, request, obj, form, change):
        if not obj.client_timestamp:
            obj.client_timestamp = timezone.now()
        obj.status = PreparationSyncEvent.STATUS_APPLIED
        obj.accounting_status = "applied"
        if not obj.accounting_applied_at:
            obj.accounting_applied_at = timezone.now()
        returned = sint(obj.returned_count)
        missing = sint(obj.missing_count)
        if returned < 0:
            returned = 0
        if missing < 0:
            missing = 0
        obj.returned_count = returned
        obj.missing_count = missing
        net = returned - missing
        unit_credit = DECIMAL_ZERO
        if obj.container_type_id:
            obj.container_type = DepositContainerType.objects.filter(id=obj.container_type_id).first() or obj.container_type
            if obj.container_type:
                unit_credit = obj.container_type.unit_credit.amount
        obj.credit_amount = RepanierMoney((unit_credit * Decimal(net)).quantize(Decimal("0.01")))
        super().save_model(request, obj, form, change)
        self._recalculate(obj)

    def delete_model(self, request, obj):
        permanence_id = obj.permanence_id
        customer_id = obj.customer_id
        super().delete_model(request, obj)
        self._recalculate_ids(permanence_id, customer_id)

    def delete_queryset(self, request, queryset):
        affected = list(queryset.values_list("permanence_id", "customer_id"))
        super().delete_queryset(request, queryset)
        for permanence_id, customer_id in set(affected):
            self._recalculate_ids(permanence_id, customer_id)

    def _recalculate(self, obj):
        self._recalculate_ids(obj.permanence_id, obj.customer_id)

    def _recalculate_ids(self, permanence_id, customer_id):
        if not permanence_id:
            return
        from repanier.models.invoice import CustomerInvoice
        from repanier.models.permanence import Permanence

        if customer_id:
            invoice = CustomerInvoice.objects.filter(
                permanence_id=permanence_id, customer_id=customer_id
            ).first()
            if invoice is not None:
                invoice.calculate_order_amount()
                invoice.save()
        permanence = Permanence.objects.filter(id=permanence_id).first()
        if permanence is not None:
            permanence.calculate_order_amount()
            permanence.save()
