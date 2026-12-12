from dal import autocomplete
from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.urls import path
from django.http import JsonResponse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from import_export import resources, fields
from import_export.admin import ImportExportMixin
from repanier.admin.per_page_mixin import PerPageAdminMixin
from import_export.formats.base_formats import CSV, XLSX, XLS
from repanier.admin.admin_filter import AdminFilterBankAccountStatus
from repanier.const import (
    BankAccountBusinessReason,
    BankMovement,
    DECIMAL_ZERO,
    EMPTY_STRING,
    REPANIER_MONEY_ZERO,
    SaleStatus,
)
from repanier.fields.RepanierMoneyField import FormRepanierMoneyField
from repanier.models.bankaccount import BankAccount
from repanier.models.customer import Customer
from repanier.models.invoice import ProducerInvoice, CustomerInvoice
from repanier.models.producer import Producer
from repanier.accounting_policy import AccountingPolicy
from repanier.xlsx.widget import (
    IdWidget,
    TwoMoneysWidget,
    ProducerNameWidget,
    CustomerNameWidget,
    DateWidgetExcel,
)


class BankAccountResource(resources.ModelResource):
    id = fields.Field(attribute="id", widget=IdWidget(), readonly=True)
    permanence = fields.Field(attribute="permanence", readonly=True)
    operation_date = fields.Field(attribute="operation_date", widget=DateWidgetExcel())
    operation_status = fields.Field(attribute="operation_status")
    business_reason = fields.Field(attribute="business_reason")
    producer_name = fields.Field(
        attribute="producer",
        widget=ProducerNameWidget(Producer, field="short_profile_name"),
    )
    customer_name = fields.Field(
        attribute="customer",
        widget=CustomerNameWidget(Customer, field="short_basket_name"),
    )
    bank_amount_in = fields.Field(attribute="bank_amount_in", widget=TwoMoneysWidget())
    bank_amount_out = fields.Field(
        attribute="bank_amount_out", widget=TwoMoneysWidget()
    )
    customer_invoice = fields.Field(
        attribute="customer_invoice__date_balance",
        widget=DateWidgetExcel(),
        readonly=True,
    )
    producer_invoice = fields.Field(
        attribute="producer_invoice__date_balance",
        widget=DateWidgetExcel(),
        readonly=True,
    )

    def __init__(self, *args, allow_unusual_amount_direction=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.allow_unusual_amount_direction = allow_unusual_amount_direction

    def before_save_instance(self, instance, row, **kwargs):
        """
        Override to add additional logic.
        """
        if instance.id is None:
            allow_unusual = kwargs.pop(
                "allow_unusual_amount_direction",
                getattr(self, "allow_unusual_amount_direction", False),
            )
            if instance.bank_amount_out is None:
                instance.bank_amount_out = DECIMAL_ZERO
            if instance.bank_amount_in is None:
                instance.bank_amount_in = DECIMAL_ZERO
            if instance.business_reason in (
                BankAccountBusinessReason.GROUP_EXPENSE,
                BankAccountBusinessReason.GROUP_INCOME,
            ):
                # Group income/expense movements are booked on the group account
                # so that they are included in the bank anchor at invoicing.
                instance.customer = Customer.get_or_create_group()
                instance.producer = None
            explicit_statuses = (
                BankAccountBusinessReason.CUSTOMER_PAYMENT,
                BankAccountBusinessReason.CUSTOMER_REFUND,
                BankAccountBusinessReason.PRODUCER_WAIVER,
                BankAccountBusinessReason.GROUP_EXPENSE,
                BankAccountBusinessReason.GROUP_INCOME,
                BankAccountBusinessReason.PRODUCER_PAYMENT,
            )
            is_explicit = (
                instance.operation_status in explicit_statuses
                or (instance.business_reason or EMPTY_STRING) in explicit_statuses
            )
            if instance.producer is None and instance.customer is None:
                if not is_explicit and instance.bank_amount_out != DECIMAL_ZERO:
                    only_one_target = ProducerInvoice.objects.filter(
                        status=SaleStatus.SEND,
                        total_price_with_tax=instance.bank_amount_out,
                    ).count()
                    if only_one_target == 1:
                        instance.producer = (
                            ProducerInvoice.objects.filter(
                                status=SaleStatus.SEND,
                                total_price_with_tax=instance.bank_amount_out,
                            )
                            .first()
                            .producer
                        )
                elif not is_explicit and instance.bank_amount_in != DECIMAL_ZERO:
                    only_one_target = CustomerInvoice.objects.filter(
                        status=SaleStatus.SEND,
                        total_price_with_tax=instance.bank_amount_in,
                    ).count()
                    if only_one_target == 1:
                        instance.customer = (
                            CustomerInvoice.objects.filter(
                                status=SaleStatus.SEND,
                                total_price_with_tax=instance.bank_amount_in,
                            )
                            .first()
                            .customer
                        )
            unusual_direction = BankAccount.validate_explicit_movement(
                operation_status=instance.operation_status,
                business_reason=getattr(instance, "business_reason", EMPTY_STRING),
                producer=instance.producer,
                customer=instance.customer,
                bank_amount_in=instance.bank_amount_in,
                bank_amount_out=instance.bank_amount_out,
                customer_invoice=instance.customer_invoice,
                producer_invoice=instance.producer_invoice,
                allow_unusual_direction=allow_unusual,
            )
            if unusual_direction:
                comment = (instance.operation_comment or EMPTY_STRING).strip()
                if not comment:
                    raise ValueError(
                        _(
                            "An operation with an unusual amount direction requires a comment."
                        )
                    )
                marker = BankAccount.UNUSUAL_DIRECTION_CONFIRMED_MARKER
                if marker not in comment:
                    trace = f"{marker}: {comment}"
                    instance.operation_comment = trace[:100]
            if instance.producer is not None and instance.customer is not None:
                raise ValueError(_("Only a customer or a producer may be entered."))
            if instance.producer is not None:
                if BankAccount.objects.filter(
                    producer=instance.producer,
                    bank_amount_in=instance.bank_amount_in,
                    bank_amount_out=instance.bank_amount_out,
                    operation_date=instance.operation_date,
                ).exists():
                    raise ValueError(_("This movement already exists."))
                # if BankAccount.objects.filter(
                #     producer=instance.producer,
                #     bank_amount_in=instance.bank_amount_in,
                #     bank_amount_out=instance.bank_amount_out,
                #     operation_comment=instance.operation_comment,
                # ).exists():
                #     raise ValueError(_("This movement already exists."))
            if instance.customer is not None:
                if BankAccount.objects.filter(
                    customer=instance.customer,
                    bank_amount_in=instance.bank_amount_in,
                    bank_amount_out=instance.bank_amount_out,
                    operation_date=instance.operation_date,
                ).exists():
                    raise ValueError(_("This movement already exists."))
                # if BankAccount.objects.filter(
                #     customer=instance.customer,
                #     bank_amount_in=instance.bank_amount_in,
                #     bank_amount_out=instance.bank_amount_out,
                #     operation_comment=instance.operation_comment,
                # ).exists():
                #     raise ValueError(_("This movement already exists."))

    def skip_row(self, instance, original, row, import_validation_errors=None):
        if instance.id is not None:
            # The import may not be used to update bank movements.
            return True
        super().skip_row(instance, original, row, import_validation_errors)

    class Meta:
        model = BankAccount
        fields = (
            "id",
            "permanence",
            "operation_date",
            "operation_status",
            "business_reason",
            "producer_name",
            "customer_name",
            "bank_amount_in",
            "bank_amount_out",
            "operation_comment",
            "customer_invoice",
            "producer_invoice",
        )
        export_order = fields
        import_id_fields = ("id",)
        skip_unchanged = True
        report_skipped = False
        use_transactions = False


class CustomerAutocomplete(autocomplete.Select2QuerySetView):
    model = Customer

    search_fields = [
        "short_basket_name",
        "long_basket_name",
        "user__email",
        "bank_account1",
        "bank_account2",
    ]

    def get_queryset(self):
        # Don't forget to filter out results depending on the visitor !
        if not self.request.user.is_staff:
            return Customer.objects.none()

        qs = super().get_queryset()
        qs = qs.filter(is_active=True)
        # The buying group account is only used by GROUP_INCOME / GROUP_EXPENSE,
        # never proposed for customer payments/refunds.
        qs = qs.exclude(represent_this_buyinggroup=True)

        return qs

    def get_result_label(self, item):
        if item.bank_account1:
            bank_account1 = "-{}".format(item.bank_account1)
        else:
            bank_account1 = EMPTY_STRING
        if item.bank_account2:
            bank_account2 = "-{}".format(item.bank_account2)
        else:
            bank_account2 = EMPTY_STRING
        return "{}{}{}".format(item.short_basket_name, bank_account1, bank_account2)


class ProducerAutocomplete(autocomplete.Select2QuerySetView):
    model = Producer

    search_fields = [
        "short_profile_name",
        "long_profile_name",
        "bank_account",
    ]

    def get_queryset(self):
        # Don't forget to filter out results depending on the visitor !
        if not self.request.user.is_staff:
            return Producer.objects.none()

        qs = super().get_queryset()
        qs = qs.filter(is_active=True)
        # The buying group producer account is reserved for the group itself,
        # never proposed for producer waivers/payments.
        qs = qs.exclude(represent_this_buyinggroup=True)

        return qs

    def get_result_label(self, item):
        if item.bank_account:
            bank_account = "-{}".format(item.bank_account)
        else:
            bank_account = EMPTY_STRING
        return "{}{}".format(item.short_profile_name, bank_account)


class BankAccountDataForm(forms.ModelForm):
    confirm_unusual_direction = forms.BooleanField(
        label=_("Confirm unusual amount direction"),
        required=False,
        help_text=_(
            "Required only for an unusual cash-in direction on a producer waiver "
            "or producer claimed amount."
        ),
    )

    customer = forms.ModelChoiceField(
        label=_("Customer"),
        queryset=Customer.objects.filter(is_active=True),
        required=False,
        widget=autocomplete.ModelSelect2(
            url="admin:repanier_bankaccount_form_customer",
            # forward=(forward.Field("permanence"),),
            attrs={
                "data-dropdown-auto-width": "true",
                "data-width": "40%",
            },
        ),
    )
    producer = forms.ModelChoiceField(
        label=_("Producer"),
        queryset=Producer.objects.filter(
            represent_this_buyinggroup=False, is_active=True
        ),
        required=False,
        widget=autocomplete.ModelSelect2(
            url="admin:repanier_bankaccount_form_producer",
            # forward=(forward.Field("permanence"),),
            attrs={
                "data-dropdown-auto-width": "true",
                "data-width": "40%",
            },
        ),
    )

    bank_amount_in = FormRepanierMoneyField(
        label=_("Cash in"),
        help_text=_("Payment on the account"),
        max_digits=8,
        decimal_places=2,
        required=False,
        initial=REPANIER_MONEY_ZERO,
    )
    bank_amount_out = FormRepanierMoneyField(
        label=_("Cash out"),
        help_text=_("Payment from the account"),
        max_digits=8,
        decimal_places=2,
        required=False,
        initial=REPANIER_MONEY_ZERO,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        bank_account = self.instance
        allowed_reasons = [
            BankAccountBusinessReason.CUSTOMER_PAYMENT,
            BankAccountBusinessReason.CUSTOMER_REFUND,
            BankAccountBusinessReason.PRODUCER_WAIVER,
            BankAccountBusinessReason.GROUP_EXPENSE,
            BankAccountBusinessReason.GROUP_INCOME,
            BankAccountBusinessReason.PRODUCER_PAYMENT,
        ]
        reason_choices = [("", "---------")] + [
            choice for choice in BankAccountBusinessReason.choices if choice[0] in allowed_reasons
        ]
        if (
            bank_account.id is not None
            and bank_account.business_reason
            and bank_account.business_reason not in allowed_reasons
        ):
            reason_choices = [
                choice
                for choice in BankAccountBusinessReason.choices
                if choice[0] == bank_account.business_reason
            ] + reason_choices
        if "business_reason" in self.fields:
            self.fields["business_reason"].label = _("Justification")
            self.fields["business_reason"].choices = reason_choices
            self.fields["business_reason"].required = False
            if bank_account.id is None and not self.initial.get("business_reason"):
                if self.initial.get("customer"):
                    self.fields["business_reason"].initial = (
                        BankAccountBusinessReason.CUSTOMER_PAYMENT
                    )
                elif self.initial.get("producer"):
                    self.fields["business_reason"].initial = (
                        BankAccountBusinessReason.PRODUCER_PAYMENT
                    )
            if (
                bank_account.id is None
                and self.initial.get("business_reason")
                in (
                    BankAccountBusinessReason.GROUP_EXPENSE,
                    BankAccountBusinessReason.GROUP_INCOME,
                )
                and "customer" in self.fields
            ):
                self.fields["customer"].initial = Customer.get_or_create_group().pk
        # Keep operation_status as accounting role; default manual entries to NOT_LATEST_TOTAL.
        if "operation_status" in self.fields:
            if bank_account.id is None and not self.initial.get("operation_status"):
                self.fields["operation_status"].initial = BankMovement.NOT_LATEST_TOTAL
        if "operation_date" in self.fields:
            self.fields["operation_date"].help_text = _(
                "Must be on or after the latest bank total date."
            )
        if bank_account.id is not None:
            if "bank_amount_in" in self.fields:
                self.fields["bank_amount_in"].initial = bank_account.bank_amount_in
            if "bank_amount_out" in self.fields:
                self.fields["bank_amount_out"].initial = bank_account.bank_amount_out

            if (
                bank_account.customer_invoice is not None
                or bank_account.producer_invoice is not None
            ):
                for field_name in (
                    "operation_date",
                    "operation_comment",
                    "bank_amount_in",
                    "bank_amount_out",
                    "confirm_unusual_direction",
                    "customer",
                    "producer",
                ):
                    if field_name in self.fields:
                        self.fields[field_name].disabled = True
                        self.fields[field_name].widget.attrs["readonly"] = True
                if "business_reason" in self.fields:
                    self.fields["business_reason"].disabled = True
            elif bank_account.customer is None and bank_account.producer is None:
                for field_name in (
                    "operation_date",
                    "bank_amount_in",
                    "bank_amount_out",
                    "customer",
                    "producer",
                ):
                    if field_name in self.fields:
                        self.fields[field_name].disabled = True
                        self.fields[field_name].widget.attrs["readonly"] = True
                if "operation_comment" in self.fields:
                    self.fields["operation_comment"].widget.attrs["readonly"] = True
                    self.fields["operation_comment"].disabled = True
                if "business_reason" in self.fields:
                    self.fields["business_reason"].disabled = True

    def clean(self):
        if any(self.errors):
            # Don't bother validating the formset unless each form is valid on its own
            return
        customer = self.cleaned_data.get("customer")
        producer = self.cleaned_data.get("producer")
        operation_status = (
            self.cleaned_data.get("operation_status")
            or self.instance.operation_status
            or BankMovement.NOT_LATEST_TOTAL
        )
        business_reason = self.cleaned_data.get("business_reason") or EMPTY_STRING
        bank_amount_in = self.cleaned_data.get("bank_amount_in") or DECIMAL_ZERO
        bank_amount_out = self.cleaned_data.get("bank_amount_out") or DECIMAL_ZERO
        confirmed = self.cleaned_data.get("confirm_unusual_direction", False)
        reason = business_reason
        if reason in (None, EMPTY_STRING) and operation_status in (
            BankAccountBusinessReason.CUSTOMER_PAYMENT,
            BankAccountBusinessReason.CUSTOMER_REFUND,
            BankAccountBusinessReason.PRODUCER_WAIVER,
            BankAccountBusinessReason.GROUP_EXPENSE,
            BankAccountBusinessReason.GROUP_INCOME,
            BankAccountBusinessReason.PRODUCER_PAYMENT,
        ):
            reason = operation_status
            self.cleaned_data["business_reason"] = reason
            self.cleaned_data["operation_status"] = BankMovement.NOT_LATEST_TOTAL
            operation_status = BankMovement.NOT_LATEST_TOTAL
        if reason in (
            BankAccountBusinessReason.CUSTOMER_PAYMENT,
            BankAccountBusinessReason.CUSTOMER_REFUND,
        ):
            producer = None
            self.cleaned_data["producer"] = None
        elif reason in (
            BankAccountBusinessReason.PRODUCER_WAIVER,
            BankAccountBusinessReason.PRODUCER_PAYMENT,
        ):
            customer = None
            self.cleaned_data["customer"] = None
        elif reason in (
            BankAccountBusinessReason.GROUP_EXPENSE,
            BankAccountBusinessReason.GROUP_INCOME,
        ):
            producer = None
            self.cleaned_data["producer"] = None
            customer = Customer.get_or_create_group()
            self.cleaned_data["customer"] = customer
        hidden_amount_field = None
        if reason in (BankAccountBusinessReason.CUSTOMER_PAYMENT, BankAccountBusinessReason.GROUP_INCOME):
            hidden_amount_field = "bank_amount_out"
        elif reason in (BankAccountBusinessReason.CUSTOMER_REFUND, BankAccountBusinessReason.GROUP_EXPENSE):
            hidden_amount_field = "bank_amount_in"
        elif reason in (
            BankAccountBusinessReason.PRODUCER_WAIVER,
            BankAccountBusinessReason.PRODUCER_PAYMENT,
        ):
            hidden_amount_field = "bank_amount_out" if confirmed else "bank_amount_in"
        if hidden_amount_field == "bank_amount_in" and bank_amount_in != DECIMAL_ZERO:
            self.add_error("bank_amount_in", _("This field must be zero for the selected direction."))
        if hidden_amount_field == "bank_amount_out" and bank_amount_out != DECIMAL_ZERO:
            self.add_error("bank_amount_out", _("This field must be zero for the selected direction."))
        try:
            unusual_direction = BankAccount.validate_explicit_movement(
                operation_status=operation_status,
                business_reason=reason,
                producer=producer,
                customer=customer,
                bank_amount_in=bank_amount_in,
                bank_amount_out=bank_amount_out,
                customer_invoice=self.instance.customer_invoice,
                producer_invoice=self.instance.producer_invoice,
                allow_unusual_direction=confirmed,
            )
            if unusual_direction and not confirmed:
                raise forms.ValidationError(
                    _("Confirm the unusual amount direction before saving.")
                )
            if unusual_direction:
                comment = (self.cleaned_data.get("operation_comment") or "").strip()
                if not comment:
                    raise forms.ValidationError(
                        _(
                            "A comment is required for an unusual amount direction."
                        )
                    )
                trace = BankAccount.UNUSUAL_DIRECTION_CONFIRMED_MARKER
                if trace not in comment:
                    self.cleaned_data["operation_comment"] = (
                        f"{trace}: {comment}"[:100]
                    )
        except ValidationError as error:
            raise forms.ValidationError(error.messages)
        initial_id = self.instance.id
        initial_customer = self.instance.customer
        initial_producer = self.instance.producer
        if customer is None and producer is None:
            if reason in (
                BankAccountBusinessReason.GROUP_EXPENSE,
                BankAccountBusinessReason.GROUP_INCOME,
            ):
                pass
            elif reason in (
                BankAccountBusinessReason.CUSTOMER_PAYMENT,
                BankAccountBusinessReason.CUSTOMER_REFUND,
            ):
                self.add_error(
                    "customer",
                    _("A customer movement must be assigned to a customer."),
                )
                self.add_error(
                    "producer",
                    _("A customer movement must not be assigned to a producer."),
                )
            elif initial_id is not None:
                if initial_customer is None and initial_producer is None:
                    raise forms.ValidationError(_("You may not update a balance."))
                else:
                    self.add_error(
                        "customer", _("Either a customer or a producer must be set.")
                    )
                    self.add_error(
                        "producer", _("Either a customer or a producer must be set.")
                    )
            else:
                bank_account = BankAccount.objects.filter(
                    operation_status=BankMovement.LATEST_TOTAL
                ).first()
                if bank_account:
                    # You may only insert the first latest bank total at initialisation of the website
                    self.add_error(
                        "customer", _("Either a customer or a producer must be set.")
                    )
                    self.add_error(
                        "producer", _("Either a customer or a producer must be set.")
                    )
        else:
            if (
                self.instance.customer_invoice is not None
                or self.instance.producer_invoice is not None
            ):
                raise forms.ValidationError(
                    _("You may not update a bank operation linked to an invoice.")
                )
        if customer is not None and producer is not None:
            self.add_error(
                "customer", _("Only one customer or one producer must be given.")
            )
            self.add_error(
                "producer", _("Only one customer or one producer must be given.")
            )
        latest_total = BankAccount.objects.filter(
            operation_status=BankMovement.LATEST_TOTAL
        ).first()
        if latest_total is not None:
            operation_date = self.cleaned_data.get("operation_date")
            if operation_date < latest_total.operation_date:
                self.add_error(
                    "operation_date",
                    _(
                        "The operation date must be greater than or equal to the latest total operation date."
                    ),
                )

    class Meta:
        model = BankAccount
        fields = "__all__"
        exclude = ("operation_status",)

class AdminFilterBankAccountCustomer(admin.RelatedOnlyFieldListFilter):
    def field_choices(self, field, request, model_admin):
        pk_qs = (
            model_admin.get_queryset(request)
            .distinct()
            .values_list(f"{self.field_path}__pk", flat=True)
        )
        ordering = self.field_admin_ordering(field, request, model_admin)
        return field.get_choices(
            include_blank=False,
            limit_choices_to={"pk__in": pk_qs, "is_active": True},
            ordering=ordering,
        )


class AdminFilterBankAccountProducer(admin.RelatedOnlyFieldListFilter):
    def field_choices(self, field, request, model_admin):
        pk_qs = (
            model_admin.get_queryset(request)
            .distinct()
            .values_list(f"{self.field_path}__pk", flat=True)
        )
        ordering = self.field_admin_ordering(field, request, model_admin)
        return field.get_choices(
            include_blank=False,
            limit_choices_to={"pk__in": pk_qs, "is_active": True},
            ordering=ordering,
        )


@admin.register(BankAccount)
class BankAccountAdmin(PerPageAdminMixin, ImportExportMixin, admin.ModelAdmin):
    change_list_template = "admin/repanier/change_list_per_page_import_export.html"
    per_page_change_list_template = "admin/repanier/change_list_per_page_import_export.html"
    form = BankAccountDataForm
    resource_class = BankAccountResource

    class Media:
        js = ("repanier/js/admin/bankaccount_justification.js",)
    @admin.display(description=_("Business reason"))
    def business_reason_display(self, obj):
        if not obj or not obj.business_reason:
            return "-"
        return format_html(
            '<span data-business-reason="{}">{}</span>',
            obj.business_reason,
            obj.get_business_reason_display(),
        )

    def get_fieldsets(self, request, obj=None):
        is_invoice_linked = obj is not None and (
            obj.customer_invoice_id is not None or obj.producer_invoice_id is not None
        )
        business_reason_field = (
            "business_reason_display" if is_invoice_linked else "business_reason"
        )
        amount_in_field = "get_bank_amount_in" if is_invoice_linked else "bank_amount_in"
        amount_out_field = "get_bank_amount_out" if is_invoice_linked else "bank_amount_out"
        fieldsets = [
            (
                _("Movement"),
                {
                    "fields": [
                        "operation_date",
                        business_reason_field,
                        "operation_comment",
                    ]
                },
            ),
            (
                _("Counterparty"),
                {"fields": ["producer", "customer"]},
            ),
            (
                _("Amounts"),
                {
                    "fields": [
                        amount_in_field,
                        amount_out_field,
                        "confirm_unusual_direction",
                    ]
                },
            ),
        ]
        if is_invoice_linked:
            accounting_fields = []
            if obj.customer_invoice_id is not None:
                accounting_fields.append("customer_invoice")
            if obj.producer_invoice_id is not None:
                accounting_fields.append("producer_invoice")
            accounting_fields.append("is_updated_on")
            fieldsets.append(
                (_("Accounting link"), {"fields": accounting_fields})
            )
        return fieldsets
    list_per_page = 50
    list_max_show_all = 200
    list_display = [
        "operation_date",
        "get_justification",
        "get_producer",
        "get_customer",
        "get_bank_amount_in",
        "get_bank_amount_out",
        "operation_comment",
    ]
    date_hierarchy = "operation_date"
    list_filter = (
        AdminFilterBankAccountStatus,
        ("customer", AdminFilterBankAccountCustomer),
        ("producer", AdminFilterBankAccountProducer),
    )
    ordering = ("-operation_date", "-id")
    search_fields = (
        "producer__short_profile_name",
        "customer__short_basket_name",
        "operation_comment",
    )
    actions = []

    def has_delete_permission(self, request, bank_account=None):
        return False

    def has_add_permission(self, request):
        if not AccountingPolicy.manage_bank_account():
            return False
        user = request.user
        if user.is_invoice_manager:
            return True
        return False

    def has_change_permission(self, request, bank_account=None):
        return self.has_add_permission(request)

    def get_urls(self):
        urls = super().get_urls()
        my_urls = [
            path(
                "customer_autocomplete/",
                CustomerAutocomplete.as_view(),
                name="repanier_bankaccount_form_customer",
            ),
            path(
                "producer_autocomplete/",
                ProducerAutocomplete.as_view(),
                name="repanier_bankaccount_form_producer",
            ),
            path(
                "recent-movements/",
                self.admin_site.admin_view(self.recent_movements_view),
                name="repanier_bankaccount_recent_movements",
            ),
        ]
        return my_urls + urls

    def recent_movements_view(self, request):
        if not self.has_add_permission(request):
            return JsonResponse({"error": "permission_denied"}, status=403)
        customer_id = request.GET.get("customer")
        producer_id = request.GET.get("producer")
        qs = BankAccount.objects.select_related("customer", "producer")
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        elif producer_id:
            qs = qs.filter(producer_id=producer_id)
        else:
            return JsonResponse({"movements": []})
        movements = []
        for movement in qs.order_by("-operation_date", "-id")[:5]:
            if movement.business_reason:
                justification = movement.get_business_reason_display()
            else:
                justification = movement.get_operation_status_display()
            movements.append(
                {
                    "date": movement.operation_date.strftime("%d/%m/%Y")
                    if movement.operation_date
                    else "",
                    "justification": str(justification),
                    "amount_in": str(movement.bank_amount_in)
                    if movement.bank_amount_in.amount != DECIMAL_ZERO
                    else "",
                    "amount_out": str(movement.bank_amount_out)
                    if movement.bank_amount_out.amount != DECIMAL_ZERO
                    else "",
                    "comment": movement.operation_comment or "",
                }
            )
        return JsonResponse(
            {
                "movements": movements,
                "labels": {
                    "title": str(_("Last 5 bank movements")),
                    "date": str(_("Date")),
                    "justification": str(_("Justification")),
                    "amount_in": str(_("Cash in")),
                    "amount_out": str(_("Cash out")),
                    "comment": str(_("Comment")),
                },
            }
        )

    def get_justification(self, obj):
        if obj.business_reason:
            return obj.get_business_reason_display()
        return obj.get_operation_status_display()

    get_justification.short_description = _("Justification")
    get_justification.admin_order_field = "business_reason"

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = ["is_updated_on", "customer_invoice", "producer_invoice"]
        if obj is not None and (
            obj.customer_invoice_id is not None or obj.producer_invoice_id is not None
        ):
            readonly_fields = list(
                dict.fromkeys(
                    readonly_fields
                    + [
                        "operation_date",
                        "business_reason_display",
                        "operation_comment",
                        "producer",
                        "customer",
                        "get_bank_amount_in",
                        "get_bank_amount_out",
                    ]
                )
            )
        return readonly_fields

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

    def render_change_form(
        self, request, context, add=False, change=False, form_url="", obj=None
    ):
        if obj is not None and (
            obj.customer_invoice_id is not None or obj.producer_invoice_id is not None
        ):
            context.update(
                {
                    "show_save": False,
                    "show_save_and_continue": False,
                    "show_save_and_add": False,
                    "show_save_as_new": False,
                    "show_delete_link": False,
                    "has_add_permission": False,
                }
            )
        return super().render_change_form(request, context, add, change, form_url, obj)

    def get_import_formats(self):
        """
        Returns available import formats.
        """
        return [f for f in (XLSX, XLS, CSV) if f().can_import()]

    def get_export_formats(self):
        """
        Returns available export formats.
        """
        return [f for f in (XLSX, CSV) if f().can_export()]
