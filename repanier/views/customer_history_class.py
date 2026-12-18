import datetime
from types import SimpleNamespace

from django.conf import settings
from django.http import Http404
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView
from repanier.accounting_policy import AccountingPolicy
from repanier.const import SaleStatus
from repanier.models import Customer
from repanier.models.bankaccount import BankAccount
from repanier.models.invoice import CustomerInvoice
from repanier.tools import get_repanier_template_name
from repanier.views.dashboard_view import get_group_status_context


class CustomerHistoryView(DetailView):
    template_name = get_repanier_template_name("customer_history_form.html")
    model = Customer
    my_invoices = False

    def get_object(self, queryset=None):
        # Keep rendering for an existing customer with no invoice, or a missing customer id.
        try:
            obj = super().get_object(queryset)
        except Http404:
            obj = None
        return obj

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["REPANIER_MANAGE_MEMBER_BALANCES"] = AccountingPolicy.manage_member_balances()
        # The group status block (projection after invoicing) is a
        # member-facing display: it follows the same switch as the
        # "who is who" transparency features.
        from repanier.apps import REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO

        context["display_who_is_who"] = REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO
        # Without the mandatory confirmation the document is the
        # basket, not a confirmation.
        context["download_label"] = (
            _("Download my confirmation (Excel)")
            if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
            else _("Download my basket (Excel)")
        )
        context["my_invoices"] = self.my_invoices
        # The permanence the member came from travels in the URL third
        # segment: the navbar basket follows it.
        context["permanence_id"] = self.kwargs.get("permanence_id", 0) or 0
        if self.request.user.is_staff:
            from django.urls import reverse
            context["admin_back_url"] = reverse("admin:repanier_customer_changelist")
        customer = context["object"]
        if customer is None:
            customer_id = self.kwargs.get("pk") or self.kwargs.get("customer_id")
            context["object"] = SimpleNamespace(
                id=customer_id,
                short_basket_name="",
                long_basket_name="",
                phone1="",
                user=SimpleNamespace(email=""),
                get_customer_balance=lambda: None,
            )
            context["not_invoiced_customer_invoice_set"] = CustomerInvoice.objects.none()
            context["not_invoiced_bank_account_set"] = BankAccount.objects.none()
            context["invoiced_array"] = []
            context["archived_customer_invoice_set"] = CustomerInvoice.objects.none()
            return context

        # This customer exists (possibly without invoices).
        not_invoiced_customer_invoice_set = CustomerInvoice.objects.filter(
            customer_id=customer.id,
            status__lt=SaleStatus.INVOICED,
        )
        context["not_invoiced_customer_invoice_set"] = not_invoiced_customer_invoice_set
        not_invoiced_bank_account_set = BankAccount.objects.filter(
            customer=customer.id,
            customer_invoice__isnull=True,
        ).order_by("operation_date")
        context["not_invoiced_bank_account_set"] = not_invoiced_bank_account_set

        # Prefetch bank accounts for all invoices to avoid N+1 queries
        customer_invoice_set = CustomerInvoice.objects.filter(
            customer_id=customer.id,
            status=SaleStatus.INVOICED,
        ).order_by("-invoice_sort_order").prefetch_related(
            "bankaccount_set"  # Prefetch all bank accounts for these invoices
        )
        invoiced_array = []
        for customer_invoice in customer_invoice_set:
            # bank_account_set is already prefetched, no additional query needed
            bank_account_set = sorted(
                customer_invoice.bankaccount_set.all(),
                key=lambda b: (b.operation_date or datetime.date.min, b.id),
            )
            total_price = customer_invoice.get_total_price_with_tax()
            has_activity = bool(total_price.amount) or bool(bank_account_set)
            invoiced_array.append(
                {
                    "customer_invoice": customer_invoice,
                    "bank_account_set": bank_account_set,
                    "has_activity": has_activity,
                    "show_balance": bool(customer_invoice.balance.amount),
                }
            )
        for i, item in enumerate(invoiced_array):
            if not item["show_balance"]:
                continue
            next_item = invoiced_array[i + 1] if i + 1 < len(invoiced_array) else None
            if (
                next_item is not None
                and not item["has_activity"]
                and item["customer_invoice"].balance == next_item["customer_invoice"].balance
            ):
                item["show_balance"] = False
        context["invoiced_array"] = invoiced_array
        archived_customer_invoice_set = CustomerInvoice.objects.filter(
            customer_id=customer.id,
            status=SaleStatus.ARCHIVED,
        ).order_by("-id")
        context["archived_customer_invoice_set"] = archived_customer_invoice_set
        context.update(get_group_status_context())
        context["group_status_hide_bank_anchor"] = True
        return context

    def get_queryset(self):
        if not AccountingPolicy.manage_member_balances():
            raise Http404
        user = self.request.user
        if user.is_repanier_staff:
            customer_id = self.kwargs.get("customer_id", user.customer_id)
        else:
            customer_id = user.customer_id
        self.my_invoices = customer_id == user.customer_id
        self.kwargs["pk"] = customer_id
        return Customer.objects.all()
