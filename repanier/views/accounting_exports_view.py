import datetime

from dal import autocomplete, forward
from django import forms
from urllib.parse import quote

from django.contrib.admin.views.decorators import staff_member_required
from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse, reverse_lazy
from django.utils.datastructures import MultiValueDict
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from repanier.accounting_policy import AccountingPolicy
from repanier.const import AccountingMode, SaleStatus
from repanier.models.customer import Customer
from repanier.models.group import Group
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import Purchase
from repanier.xlsx.xlsx_accounting_exports import (
    AccountingExportFilters,
    export_closing_producer_response,
    export_member_accounts_response,
    export_producer_accounts_response,
    export_preparation_trace,
    _http_response,
)
from repanier.xlsx.xlsx_invoice import export_bank, export_invoice
from repanier.xlsx.xlsx_offer import export_offer
from repanier.xlsx.xlsx_order import generate_customer_xlsx, generate_producer_xlsx
from repanier.xlsx.xlsx_product import export_product_prices
from repanier.xlsx.xlsx_purchase import export_purchase
from repanier.xlsx.xlsx_stock import export_permanence_stock


PERMANENCE_EXPORT_STATUSES = [
    SaleStatus.PLANNED,
    SaleStatus.OPENED,
    SaleStatus.SEND,
    SaleStatus.INVOICED,
]


class AccountingExportAutocompletePermanence(autocomplete.Select2QuerySetView):
    model = Permanence

    def get_queryset(self):
        user = self.request.user
        if not user.is_staff or not (
            getattr(user, "is_invoice_manager", False) or user.is_superuser
        ):
            return Permanence.objects.none()
        qs = Permanence.objects.filter(status__in=PERMANENCE_EXPORT_STATUSES).order_by(
            "-permanence_date", "-id"
        )
        year = self.forwarded.get("year", None)
        if year:
            qs = qs.filter(permanence_date__year=year)
        status = self.forwarded.get("status", None)
        if status:
            qs = qs.filter(status=status)
        if self.q:
            qs = qs.filter(short_name_v2__icontains=self.q)
        return qs


class AccountingExportAutocompleteOffer(autocomplete.Select2QuerySetView):
    model = OfferItem

    def get_queryset(self):
        user = self.request.user
        if not user.is_staff or not (
            getattr(user, "is_invoice_manager", False) or user.is_superuser
        ):
            return OfferItem.objects.none()
        qs = OfferItem.objects.select_related("permanence", "producer").order_by(
            "-permanence__permanence_date", "producer__short_profile_name", "long_name_v2"
        )
        permanence = self.forwarded.get("permanence", None)
        if permanence:
            qs = qs.filter(permanence_id=permanence)
        if self.q:
            qs = qs.filter(long_name_v2__icontains=self.q)
        return qs

    def get_result_label(self, item):
        return "{} / {} / {}".format(
            item.permanence, item.producer.short_profile_name, item.get_long_name_with_customer_price()
        )


class AccountingExportAutocompleteProducer(autocomplete.Select2QuerySetView):
    model = Producer

    def get_queryset(self):
        user = self.request.user
        if not user.is_staff or not (
            getattr(user, "is_invoice_manager", False) or user.is_superuser
        ):
            return Producer.objects.none()
        qs = Producer.objects.filter(is_active=True).order_by(
            "-represent_this_buyinggroup", "short_profile_name"
        )
        if self.q:
            qs = qs.filter(short_profile_name__icontains=self.q)
        return qs

    def get_result_label(self, item):
        if item.represent_this_buyinggroup:
            return format_html("<strong>{}</strong>", item.short_profile_name)
        return item.short_profile_name

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        import json

        data = json.loads(response.content)
        all_label = str(_("All producers"))
        page = str(self.request.GET.get("page", "1"))
        if page == "1" and (not self.q or self.q.lower() in all_label.lower()):
            data.setdefault("results", []).insert(
                0, {"id": "__all__", "text": all_label, "selected_text": all_label}
            )
            response.content = json.dumps(data)
        return response


class AccountingExportAutocompleteGroup(autocomplete.Select2QuerySetView):
    model = Group

    def get_queryset(self):
        user = self.request.user
        if not user.is_staff or not (
            getattr(user, "is_invoice_manager", False) or user.is_superuser
        ):
            return Group.objects.none()
        qs = Group.objects.filter(is_active=True, is_group=True).order_by("short_basket_name")
        if self.q:
            qs = qs.filter(short_basket_name__icontains=self.q)
        return qs


class AccountingExportAutocompleteCustomer(autocomplete.Select2QuerySetView):
    model = Customer

    def get_queryset(self):
        user = self.request.user
        if not user.is_staff or not (
            getattr(user, "is_invoice_manager", False) or user.is_superuser
        ):
            return Customer.objects.none()
        qs = Customer.objects.filter(is_active=True, is_anonymized=False).order_by(
            "-represent_this_buyinggroup", "short_basket_name"
        )
        group = self.forwarded.get("group", None)
        if group:
            qs = qs.filter(group_id=group)
        if self.q:
            qs = qs.filter(short_basket_name__icontains=self.q)
        return qs

    def get_result_label(self, item):
        if item.represent_this_buyinggroup:
            return format_html("<strong>{}</strong>", item.short_basket_name)
        return item.short_basket_name

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        import json

        data = json.loads(response.content)
        all_label = str(_("All members"))
        page = str(self.request.GET.get("page", "1"))
        if page == "1" and (not self.q or self.q.lower() in all_label.lower()):
            data.setdefault("results", []).insert(
                0, {"id": "__all__", "text": all_label, "selected_text": all_label}
            )
            response.content = json.dumps(data)
        return response


def _year_choices():
    current_year = datetime.date.today().year
    return [(str(y), str(y)) for y in range(current_year, current_year - 4, -1)]


class AccountingExportFilterForm(forms.Form):
    year = forms.ChoiceField(
        required=False,
        label=_("Year"),
        choices=(),
    )
    permanence = forms.ModelChoiceField(
        queryset=Permanence.objects.filter(status__in=PERMANENCE_EXPORT_STATUSES),
        required=False,
        label=_("Permanence"),
        widget=autocomplete.ModelSelect2(
            url=reverse_lazy("repanier:accounting_export_autocomplete_permanence"),
            forward=(forward.Field("year"), forward.Field("status")),
            attrs={"data-placeholder": _("All permanences")},
        ),
    )
    offer = forms.ModelChoiceField(
        queryset=OfferItem.objects.all(),
        required=False,
        label=_("Offer"),
        help_text=_("Applies to purchase-line exports only."),
        widget=autocomplete.ModelSelect2(
            url=reverse_lazy("repanier:accounting_export_autocomplete_offer"),
            forward=(forward.Field("permanence"),),
            attrs={"data-placeholder": _("All offers")},
        ),
    )
    producer = forms.ModelMultipleChoiceField(
        queryset=Producer.objects.filter(is_active=True),
        required=False,
        label=_("Producer"),
        widget=autocomplete.ModelSelect2Multiple(
            url=reverse_lazy("repanier:accounting_export_autocomplete_producer"),
            attrs={"data-placeholder": _("All producers"), "data-html": "true"},
        ),
    )
    group = forms.ModelChoiceField(
        queryset=Group.objects.filter(is_active=True, is_group=True),
        required=False,
        label=_("Group"),
        widget=autocomplete.ModelSelect2(
            url=reverse_lazy("repanier:accounting_export_autocomplete_group"),
            attrs={"data-placeholder": _("All groups")},
        ),
    )
    customer = forms.ModelMultipleChoiceField(
        queryset=Customer.objects.filter(is_active=True, is_anonymized=False),
        required=False,
        label=_("Member"),
        widget=autocomplete.ModelSelect2Multiple(
            url=reverse_lazy("repanier:accounting_export_autocomplete_customer"),
            forward=(forward.Field("group"),),
            attrs={"data-placeholder": _("All members"), "data-html": "true"},
        ),
    )
    status = forms.ChoiceField(
        choices=(),
        required=False,
        label=_("Permanence status"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound and isinstance(self.data, dict) and not hasattr(self.data, "getlist"):
            self.data = MultiValueDict(
                {k: v if isinstance(v, (list, tuple)) else [v] for k, v in self.data.items()}
            )
        self.producer_all = False
        self.customer_all = False
        if self.is_bound:
            # Make bound data mutable so we can strip the "__all__" sentinel.
            if hasattr(self.data, "_mutable"):
                self.data._mutable = True

            def _raw_getlist(key):
                if hasattr(self.data, "getlist"):
                    return self.data.getlist(key)
                value = self.data.get(key)
                if value is None:
                    return []
                if isinstance(value, (list, tuple)):
                    return list(value)
                return [value]

            def _raw_setlist(key, values):
                if hasattr(self.data, "setlist"):
                    self.data.setlist(key, values)
                elif isinstance(self.data, dict):
                    self.data[key] = values

            self.producer_all = "__all__" in _raw_getlist("producer")
            self.customer_all = "__all__" in _raw_getlist("customer")
            if self.producer_all:
                _raw_setlist("producer", [v for v in _raw_getlist("producer") if v != "__all__"])
            if self.customer_all:
                _raw_setlist("customer", [v for v in _raw_getlist("customer") if v != "__all__"])
            if hasattr(self.data, "_mutable"):
                self.data._mutable = False
        if self.producer_all:
            self.fields["producer"].widget.choices = [("__all__", _("All producers"))]
        if self.customer_all:
            self.fields["customer"].widget.choices = [("__all__", _("All members"))]
        self.fields["year"].choices = _year_choices()
        if not self.is_bound:
            self.fields["year"].initial = str(datetime.date.today().year)
        status_choices = [
            ("", _("All")),
            (SaleStatus.PLANNED, SaleStatus.PLANNED.label),
            (SaleStatus.OPENED, SaleStatus.OPENED.label),
            (SaleStatus.SEND, SaleStatus.SEND.label),
        ]
        if AccountingPolicy.manage_accounting():
            status_choices.append((SaleStatus.INVOICED, SaleStatus.INVOICED.label))
        else:
            status_choices.append((SaleStatus.ARCHIVED, SaleStatus.ARCHIVED.label))
        status_choices.append((SaleStatus.CANCELLED, SaleStatus.CANCELLED.label))
        self.fields["status"].choices = status_choices




def _active_filters(form):
    if not form.is_bound or not form.is_valid():
        return []
    labels = []
    for name, field in form.fields.items():
        value = form.cleaned_data.get(name)
        if name == "producer" and getattr(form, "producer_all", False):
            labels.append({"name": name, "label": field.label, "value": str(_("All producers"))})
            continue
        if name == "customer" and getattr(form, "customer_all", False):
            labels.append({"name": name, "label": field.label, "value": str(_("All members"))})
            continue
        if not value:
            continue
        label = field.label
        if hasattr(value, "all") and hasattr(value, "__iter__") and not isinstance(value, (str, bytes)):
            # QuerySet or list of model instances
            items = list(value)
            if not items:
                continue
            display = ", ".join(str(v) for v in items)
        elif hasattr(field, "choices") and not hasattr(value, "_meta"):
            choices = {str(k): v for k, v in field.choices if k not in ("", None)}
            display = str(choices.get(str(value), value))
        elif hasattr(value, "__str__") and not isinstance(value, str):
            display = str(value)
        else:
            display = str(value)
        labels.append({"name": name, "label": label, "value": display})
    return labels


def _export_filename(base, filters):
    parts = [base]
    if filters.year:
        parts.append(str(filters.year))
    elif filters.date_from or filters.date_to:
        if filters.date_from:
            parts.append(str(filters.date_from))
        if filters.date_to:
            parts.append(str(filters.date_to))
    if filters.permanence_id:
        parts.append("permanence-{}".format(filters.permanence_id))
    return "_".join(parts)


@staff_member_required
def accounting_exports(request):
    user = request.user
    if not getattr(user, "is_invoice_manager", False) and not user.is_superuser:
        raise Http404

    if request.GET:
        form = AccountingExportFilterForm(request.GET)
        filter_params = request.GET
    else:
        initial_year = str(datetime.date.today().year)
        form = AccountingExportFilterForm({"year": initial_year})
        filter_params = {"year": initial_year}

    if not AccountingPolicy.use_groups():
        form.fields["group"].disabled = True
        form.fields["group"].widget.attrs["disabled"] = "disabled"

    def _getlist(params, key):
        if hasattr(params, "getlist"):
            return params.getlist(key)
        value = params.get(key)
        if value is None:
            return []
        if isinstance(value, (list, tuple)):
            return list(value)
        return [value]

    raw_filter_params = {
        "year": filter_params.get("year"),
        "permanence": filter_params.get("permanence"),
        "offer": filter_params.get("offer"),
        "producer": _getlist(filter_params, "producer"),
        "group": filter_params.get("group"),
        "customer": _getlist(filter_params, "customer"),
        "status": filter_params.get("status"),
    }
    filters = AccountingExportFilters(raw_filter_params)

    valid = form.is_valid()
    if valid:
        cleaned = form.cleaned_data
        filters = AccountingExportFilters(
            {
                "year": cleaned.get("year"),
                "permanence": cleaned.get("permanence").pk if cleaned.get("permanence") else None,
                "offer": cleaned.get("offer").pk if cleaned.get("offer") else None,
                "producer": [] if form.producer_all else list(cleaned.get("producer").values_list("pk", flat=True)),
                "group": cleaned.get("group").pk if cleaned.get("group") else None,
                "customer": [] if form.customer_all else list(cleaned.get("customer").values_list("pk", flat=True)),
                "status": cleaned.get("status"),
            }
        )
    # Restore __all__ sentinel for form rendering
    if getattr(form, "producer_all", False) or getattr(form, "customer_all", False):
        if hasattr(form.data, "_mutable"):
            form.data._mutable = True
        if getattr(form, "producer_all", False):
            if hasattr(form.data, "setlist"):
                form.data.setlist("producer", ["__all__"])
            elif isinstance(form.data, dict):
                form.data["producer"] = ["__all__"]
        if getattr(form, "customer_all", False):
            if hasattr(form.data, "setlist"):
                form.data.setlist("customer", ["__all__"])
            elif isinstance(form.data, dict):
                form.data["customer"] = ["__all__"]
        if hasattr(form.data, "_mutable"):
            form.data._mutable = False
    active_filters = _active_filters(form) if valid else []

    def _count(qs):
        return qs.count() if qs is not None else 0

    manage_accounting = AccountingPolicy.manage_accounting()
    manage_member_balances = AccountingPolicy.manage_member_balances()

    producer_qs = filters.producer_closures() if (valid and AccountingPolicy.manage_bank_account()) else None
    member_qs = filters.member_accounts() if (valid and manage_member_balances) else None
    trace_qs = filters.preparation_trace_events() if valid else None
    receipt_qs = filters.preparation_trace_receipts() if valid else None

    year = int(filters.year) if filters.year else datetime.date.today().year
    customer_purchases_count = 0
    producer_purchases_count = 0
    cp_qs = pp_qs = customer_tariffs_qs = None
    if valid:
        cp_qs = Purchase.objects.get_invoices(year=year)
        if filters.customer_ids:
            cp_qs = cp_qs.filter(customer_invoice__customer_charged_id__in=filters.customer_ids)
        else:
            cp_qs = cp_qs.filter(
                customer_invoice__customer_charged_id__in=Customer.objects.filter(
                    is_active=True, is_anonymized=False
                ).values_list("id", flat=True)
            )
        if filters.status:
            cp_qs = cp_qs.filter(status=filters.status)
        if filters.group_id:
            cp_qs = cp_qs.filter(customer__group_id=filters.group_id)
        if filters.offer_id:
            cp_qs = cp_qs.filter(offer_item_id=filters.offer_id)
        if filters.producer_ids:
            cp_qs = cp_qs.filter(producer_id__in=filters.producer_ids)
        if filters.permanence_id:
            cp_qs = cp_qs.filter(permanence_id=filters.permanence_id)
        cp_qs = cp_qs.select_related("permanence", "producer", "customer", "offer_item")
        customer_purchases_count = cp_qs.count()

        pp_qs = Purchase.objects.get_invoices(year=year)
        if filters.producer_ids:
            pp_qs = pp_qs.filter(producer_id__in=filters.producer_ids)
        else:
            pp_qs = pp_qs.filter(
                producer_id__in=Producer.objects.filter(is_active=True).values_list("id", flat=True)
            )
        if filters.status:
            pp_qs = pp_qs.filter(status=filters.status)
        if filters.group_id:
            pp_qs = pp_qs.filter(customer__group_id=filters.group_id)
        if filters.offer_id:
            pp_qs = pp_qs.filter(offer_item_id=filters.offer_id)
        if filters.customer_ids:
            pp_qs = pp_qs.filter(customer_invoice__customer_charged_id__in=filters.customer_ids)
        if filters.permanence_id:
            pp_qs = pp_qs.filter(permanence_id=filters.permanence_id)
        pp_qs = pp_qs.select_related("permanence", "producer", "customer", "offer_item")
        producer_purchases_count = pp_qs.count()

    selected_permanence = (
        Permanence.objects.filter(pk=filters.permanence_id).first()
        if (valid and filters.permanence_id)
        else None
    )
    if selected_permanence is not None:
        tariff_producer_qs = Producer.objects.filter(permanence=selected_permanence, is_active=True)
    else:
        tariff_producer_qs = Producer.objects.filter(is_active=True)
    if filters.producer_ids:
        tariff_producer_qs = tariff_producer_qs.filter(pk__in=filters.producer_ids)
    customer_tariffs_qs = Product.objects.filter(
        is_active=True,
        is_into_offer=True,
        producer__in=tariff_producer_qs,
    ).select_related("producer", "department_for_customer").order_by(
        "department_for_customer", "long_name_v2", "order_average_weight"
    ) if valid else None

    show_producer_closures = AccountingPolicy.manage_bank_account()
    show_member_accounts = AccountingPolicy.manage_member_balances()
    if selected_permanence is not None:
        from repanier.models.invoice import CustomerInvoice
        closed_customer_order_count = CustomerInvoice.objects.filter(
            permanence=selected_permanence
        ).count()
        closed_producer_order_count = (
            Purchase.objects.filter(permanence=selected_permanence)
            .values("producer_id")
            .distinct()
            .count()
        )
    else:
        closed_customer_order_count = 0
        closed_producer_order_count = 0
    order_export_opened = selected_permanence is not None and selected_permanence.status == SaleStatus.OPENED
    order_export_closed = selected_permanence is not None and selected_permanence.status == SaleStatus.SEND
    order_export_ok = order_export_opened or order_export_closed
    offer_export_ok = selected_permanence is not None and selected_permanence.status in (
        SaleStatus.PLANNED,
        SaleStatus.WAIT_FOR_OPEN,
        SaleStatus.OPENED,
    )
    if offer_export_ok:
        export_offer_count = OfferItem.objects.filter(
            permanence_id=selected_permanence.id
        ).count()
    else:
        export_offer_count = 0
    permanence_purchase_count = (
        Purchase.objects.filter(permanence=selected_permanence).count()
        if selected_permanence is not None
        else 0
    )
    accounting_report_ok = selected_permanence is not None and selected_permanence.status == SaleStatus.INVOICED
    export_sections = [
        {
            "title": _("Catalogue / Offer"),
            "cards": [
                {
                    "key": "customer_tariffs",
                    "title": _("Customer tariffs"),
                    "description": _("Customer price list for selected producer(s), or all producers if none selected; if a permanence is selected, limited to producers of that permanence."),
                    "filters": [_("Permanence"), _("Producer")],
                    "ignored": [_("Year"), _("Offer"), _("Member"), _("Group"), _("Permanence status")],
                    "available": True,
                    "count": customer_tariffs_qs.count() if customer_tariffs_qs is not None else 0,
                    "preview": list(customer_tariffs_qs[:5]) if customer_tariffs_qs is not None else [],
                    "preview_type": "tariff",
                },
                {
                    "key": "export_offer",
                    "title": _("Offer on the order screen"),
                    "description": _("Offer export for the selected permanence (same as the permanence offer export)."),
                    "filters": [_("Permanence")],
                    "ignored": [_("Year"), _("Offer"), _("Producer"), _("Member"), _("Group"), _("Permanence status")],
                    "available": offer_export_ok,
                    "count": export_offer_count,
                    "preview": [],
                    "preview_type": "none",
                },
            ],
        },
        {
            "title": _("Preparation / Orders"),
            "cards": [
                {
                    "key": "customer_closed_order",
                    "title": _("Member orders"),
                    "description": _("Member order export for the selected permanence (opened or closed orders depending on permanence status)."),
                    "filters": [_("Permanence")],
                    "ignored": [_("Year"), _("Offer"), _("Producer"), _("Member"), _("Group"), _("Permanence status")],
                    "available": order_export_ok,
                    "count": closed_customer_order_count if order_export_ok else 0,
                    "preview": [],
                    "preview_type": "none",
                },
                {
                    "key": "producer_closed_order",
                    "title": _("Producer orders"),
                    "description": _("Producer order export for the selected permanence (opened or closed orders depending on permanence status)."),
                    "filters": [_("Permanence")],
                    "ignored": [_("Year"), _("Offer"), _("Member"), _("Group"), _("Permanence status"), _("Producer")],
                    "available": order_export_ok,
                    "count": closed_producer_order_count if order_export_ok else 0,
                    "preview": [],
                    "preview_type": "none",
                },
                *(
                    [
                        {
                            "key": "permanence_purchases",
                            "title": _("Purchase list (permanence)"),
                            "description": _("Purchase/preparation list for the selected permanence. Export, edit in Excel, then re-import before invoicing."),
                            "filters": [_("Permanence")],
                            "ignored": [_("Year"), _("Offer"), _("Producer"), _("Member"), _("Group"), _("Permanence status")],
                            "available": selected_permanence is not None,
                            "count": permanence_purchase_count,
                            "preview": [],
                            "preview_type": "none",
                            "import_url": (
                                "{}?next={}".format(
                                    reverse("admin:permanence-import-invoice", args=[selected_permanence.id]),
                                    quote(request.get_full_path()),
                                )
                                if selected_permanence is not None and selected_permanence.status == SaleStatus.SEND
                                else ""
                            ),
                            "import_label": _("Re-import modified file"),
                        }
                    ]
                    if AccountingPolicy.accounting_mode() != AccountingMode.SIMPLE_ORDERS
                    else []
                ),
            ],
        },
    ]
    if AccountingPolicy.accounting_mode() == AccountingMode.INTERNAL_BANK:
        export_sections.append(
            {
                "title": _("Invoicing / Accounting"),
                "cards": [
                    *(
                        [
                            {
                                "key": "member",
                                "title": _("Member report"),
                                "description": _("Full member history: contact, current balance, accounted invoices with purchase details, and in-progress/not-accounted items on a second sheet. Select exactly one member."),
                                "filters": [_("Member")],
                                "ignored": [_("Year"), _("Permanence"), _("Offer"), _("Producer"), _("Group"), _("Permanence status")],
                                "available": valid and len(filters.customer_ids) == 1 and not getattr(form, "customer_all", False),
                                "count": 1 if (valid and len(filters.customer_ids) == 1 and not getattr(form, "customer_all", False)) else 0,
                                "preview": list(member_qs[:1]) if (member_qs is not None and len(filters.customer_ids) == 1 and not getattr(form, "customer_all", False)) else [],
                                "preview_type": "member",
                            }
                        ]
                        if show_member_accounts
                        else []
                    ),
                    *(
                        [
                            {
                                "key": "producer",
                                "title": _("Producer report"),
                                "description": _("Full producer history: contact, current balance, accounted invoices with sale details, and in-progress/not-accounted items on a second sheet. Select exactly one producer."),
                                "filters": [_("Producer")],
                                "ignored": [_("Year"), _("Permanence"), _("Offer"), _("Member"), _("Group"), _("Permanence status")],
                                "available": valid and len(filters.producer_ids) == 1 and not getattr(form, "producer_all", False),
                                "count": 1 if (valid and len(filters.producer_ids) == 1 and not getattr(form, "producer_all", False)) else 0,
                                "preview": list(Producer.objects.filter(pk__in=filters.producer_ids)[:1]) if (valid and len(filters.producer_ids) == 1 and not getattr(form, "producer_all", False)) else [],
                                "preview_type": "producer_single",
                            }
                        ]
                        if show_producer_closures
                        else []
                    ),
                    {
                        "key": "accounting_report",
                        "title": _("Accounting report (permanence)"),
                        "description": _("Combined accounting report for the selected invoiced permanence: bank, invoices, and stock."),
                        "filters": [_("Permanence")],
                        "ignored": [_("Year"), _("Offer"), _("Producer"), _("Member"), _("Group"), _("Permanence status")],
                        "available": accounting_report_ok,
                        "count": 1 if accounting_report_ok else 0,
                        "preview": [],
                        "preview_type": "none",
                    },
                ],
            }
        )
    export_sections.append(
        {
            "title": _("Analysis / Control"),
            "cards": [
                {
                    "key": "customer_purchases",
                    "title": _("Purchases by member"),
                    "description": _("Purchases by selected member(s), or all members if none selected."),
                    "filters": [_("Year"), _("Permanence"), _("Offer"), _("Producer"), _("Member"), _("Group"), _("Permanence status")],
                    "ignored": [],
                    "available": True,
                    "count": customer_purchases_count,
                    "preview": list(cp_qs[:5]) if cp_qs is not None else [],
                    "preview_type": "purchase",
                },
                {
                    "key": "producer_purchases",
                    "title": _("Purchases by producer"),
                    "description": _("Purchases by selected producer(s), or all producers if none selected."),
                    "filters": [_("Year"), _("Permanence"), _("Offer"), _("Producer"), _("Member"), _("Group"), _("Permanence status")],
                    "ignored": [],
                    "available": True,
                    "count": producer_purchases_count,
                    "preview": list(pp_qs[:5]) if pp_qs is not None else [],
                    "preview_type": "purchase",
                },
                *(
                    [
                        {
                            "key": "preparation_trace",
                            "title": _("Preparation trace"),
                            "description": _("Two sheets: preparation events and deposit receipts."),
                            "filters": [_("Year"), _("Permanence"), _("Producer"), _("Member"), _("Group"), _("Permanence status")],
                            "ignored": [_("Offer")],
                            "available": True,
                            "count": (_count(trace_qs) + _count(receipt_qs)) if valid else 0,
                            "preview": list(trace_qs[:5]) if trace_qs is not None else [],
                            "preview_type": "trace",
                            "receipt_count": _count(receipt_qs),
                            "trace_count": _count(trace_qs),
                        }
                    ]
                    if AccountingPolicy.accounting_mode() != AccountingMode.SIMPLE_ORDERS
                    else []
                ),
            ],
        }
    )

    download = request.GET.get("download")
    download_token = request.GET.get("download_token")

    def _mark_download(response):
        if download_token:
            response.set_cookie("repanier_export_download", download_token, samesite="Lax")
        return response

    if download:
        if not valid:
            pass
        elif download == "producer":
            if len(filters.producer_ids) != 1 or getattr(form, "producer_all", False):
                raise Http404
            response = export_producer_accounts_response(filters)
            if response is None:
                raise Http404
            response["Content-Disposition"] = 'attachment; filename="{}.xlsx"'.format(
                _export_filename("producer-report", filters)
            )
            return _mark_download(response)
        elif download == "member":
            if len(filters.customer_ids) != 1 or getattr(form, "customer_all", False):
                raise Http404
            response = export_member_accounts_response(filters)
            if response is None:
                raise Http404
            response["Content-Disposition"] = 'attachment; filename="{}.xlsx"'.format(
                _export_filename("member-report", filters)
            )
            return _mark_download(response)
        elif download == "preparation_trace":
            wb = export_preparation_trace(filters)
            response = _http_response(wb, _export_filename("preparation-trace", filters))
            return _mark_download(response)
        elif download == "customer_purchases":
            year = filters.year or datetime.date.today().year
            customer_qs = (
                Customer.objects.filter(pk__in=filters.customer_ids)
                if filters.customer_ids
                else Customer.objects.filter(is_active=True, is_anonymized=False)
            )
            wb = None
            for customer in customer_qs.order_by("short_basket_name"):
                wb = export_invoice(year=year, customer=customer, wb=wb, sheet_name=customer, filters=filters)
            if wb is not None:
                response = HttpResponse(
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
                response["Content-Disposition"] = "attachment; filename={0}-{1}.xlsx".format(
                    "{} {}".format(_("Accounting"), year),
                    settings.REPANIER_SETTINGS_GROUP_NAME,
                )
                wb.save(response)
                return _mark_download(response)
        elif download == "producer_purchases":
            year = filters.year or datetime.date.today().year
            producer_qs = (
                Producer.objects.filter(pk__in=filters.producer_ids)
                if filters.producer_ids
                else Producer.objects.filter(is_active=True)
            )
            wb = None
            for producer in producer_qs.order_by("short_profile_name"):
                wb = export_invoice(year=year, producer=producer, wb=wb, sheet_name=producer, filters=filters)
            if wb is not None:
                response = HttpResponse(
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
                response["Content-Disposition"] = "attachment; filename={0}-{1}.xlsx".format(
                    "{} {}".format(_("Payment"), year),
                    settings.REPANIER_SETTINGS_GROUP_NAME,
                )
                wb.save(response)
                return _mark_download(response)
        elif download == "customer_tariffs":
            if selected_permanence is not None:
                producer_qs = Producer.objects.filter(permanence=selected_permanence, is_active=True)
            else:
                producer_qs = Producer.objects.filter(is_active=True)
            if filters.producer_ids:
                producer_qs = producer_qs.filter(pk__in=filters.producer_ids)
            wb = export_product_prices(producer_qs=producer_qs, wb=None, producer_prices=False)
            if wb is not None:
                response = HttpResponse(
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
                response["Content-Disposition"] = "attachment; filename={0}.xlsx".format(
                    _("Customer rate")
                )
                wb.save(response)
                return _mark_download(response)
        elif download == "export_offer":
            permanence = selected_permanence
            if offer_export_ok and permanence is not None:
                wb = export_offer(permanence=permanence, wb=None)
                if wb is not None:
                    response = HttpResponse(
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                    response["Content-Disposition"] = "attachment; filename={0}-{1}.xlsx".format(
                        _("Preview report"), permanence
                    )
                    wb.save(response)
                    return _mark_download(response)
        elif download == "permanence_purchases":
            permanence = selected_permanence
            if permanence is not None:
                wb = export_purchase(permanence=permanence, wb=None)
                if wb is not None:
                    response = HttpResponse(
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                    response["Content-Disposition"] = "attachment; filename={0}-{1}.xlsx".format(
                        _("Purchases"), permanence
                    )
                    wb.save(response)
                    return _mark_download(response)
        elif download == "accounting_report":
            permanence = selected_permanence
            if accounting_report_ok and permanence is not None:
                wb = export_bank(permanence=permanence, wb=None, sheet_name=permanence)
                wb = export_invoice(permanence=permanence, wb=wb, sheet_name=permanence)
                wb = export_permanence_stock(permanence=permanence, wb=wb, ws_customer_title=None)
                if wb is not None:
                    response = HttpResponse(
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                    response["Content-Disposition"] = "attachment; filename={0}-{1}.xlsx".format(
                        _("Accounting report"), permanence
                    )
                    wb.save(response)
                    return _mark_download(response)
        elif download == "customer_closed_order":
            permanence = selected_permanence
            if order_export_ok and permanence is not None:
                from repanier.models.deliveryboard import DeliveryBoard
                deliveries_id = (
                    list(DeliveryBoard.objects.filter(permanence_id=permanence.id).values_list("id", flat=True))
                    if permanence.with_delivery_point
                    else ()
                )
                wb = generate_customer_xlsx(permanence=permanence, deliveries_id=deliveries_id)[0]
                if wb is not None:
                    response = HttpResponse(
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                    response["Content-Disposition"] = "attachment; filename={0}-{1}.xlsx".format(
                        _("Customers"), permanence
                    )
                    wb.save(response)
                    return _mark_download(response)
        elif download == "producer_closed_order":
            permanence = selected_permanence
            if order_export_ok and permanence is not None:
                wb = None
                producer_qs = Producer.objects.filter(permanence=permanence).order_by("short_profile_name")
                for producer in producer_qs:
                    wb = generate_producer_xlsx(permanence, producer=producer, wb=wb)
                if wb is not None:
                    response = HttpResponse(
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                    response["Content-Disposition"] = "attachment; filename={0}-{1}.xlsx".format(
                        _("Producers"), permanence
                    )
                    wb.save(response)
                    return _mark_download(response)

    return render(
        request,
        "repanier/admin/accounting_exports.html",
        {
            "form": form,
            "export_sections": export_sections,
            "active_filters": active_filters,
            "valid_form": valid,
            "has_query": bool(request.GET),
            "REPANIER_MANAGE_MEMBER_BALANCES": manage_member_balances,
            "REPANIER_MANAGE_ACCOUNTING": manage_accounting,
        },
    )
