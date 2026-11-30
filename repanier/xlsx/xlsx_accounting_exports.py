import datetime
import logging
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from django.http import HttpResponse
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext as _

from repanier.accounting_policy import AccountingPolicy
from repanier.const import BankMovement, SaleStatus
from repanier.models.bankaccount import BankAccount
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice, ProducerInvoice
from repanier.models.producer import Producer
from repanier.models.purchase import Purchase
from repanier.xlsx.export_tools import (
    new_landscape_a4_sheet,
    worksheet_set_header,
)

logger = logging.getLogger(__name__)


class AccountingExportFilters:
    def __init__(self, params=None):
        import datetime as _dt

        params = params or {}
        self.year = params.get("year")
        self.date_from = params.get("date_from") or params.get("from")
        self.date_to = params.get("date_to") or params.get("to")
        if self.year:
            try:
                y = int(self.year)
                self.date_from = _dt.date(y, 1, 1)
                self.date_to = _dt.date(y, 12, 31)
            except (TypeError, ValueError):
                self.year = None
        self.permanence_id = params.get("permanence")
        self.offer_id = params.get("offer")
        producer = params.get("producer")
        customer = params.get("customer")
        self.producer_ids = self._normalize_ids(producer)
        self.customer_ids = self._normalize_ids(customer)
        self.producer_id = self.producer_ids[0] if len(self.producer_ids) == 1 else None
        self.group_id = params.get("group")
        self.customer_id = self.customer_ids[0] if len(self.customer_ids) == 1 else None
        self.status = params.get("status")
        self.validation_status = params.get("validation_status")
        self.operation_status = params.get("operation_status")

    @staticmethod
    def _normalize_ids(value):
        if not value or value == "__all__":
            return []
        if isinstance(value, (list, tuple, set)):
            values = list(value)
        else:
            values = [value]
        normalized = []
        for v in values:
            if not v or v == "__all__":
                return []
            if hasattr(v, "pk"):
                v = v.pk
            normalized.append(v)
        return normalized

    def apply_permanence(self, queryset):
        if self.date_from:
            queryset = queryset.filter(permanence_date__gte=self.date_from)
        if self.date_to:
            queryset = queryset.filter(permanence_date__lte=self.date_to)
        if self.permanence_id:
            queryset = queryset.filter(pk=self.permanence_id)
        if self.status:
            queryset = queryset.filter(status=self.status)
        return queryset

    def apply_invoice(self, queryset):
        queryset = queryset
        if self.date_from:
            queryset = queryset.filter(permanence__permanence_date__gte=self.date_from)
        if self.date_to:
            queryset = queryset.filter(permanence__permanence_date__lte=self.date_to)
        if self.permanence_id:
            queryset = queryset.filter(permanence_id=self.permanence_id)
        if self.status:
            queryset = queryset.filter(status=self.status)
        if self.validation_status:
            queryset = queryset.filter(status=self.validation_status)
        return queryset

    def producer_closures(self):
        queryset = ProducerInvoice.objects.all()
        queryset = self.apply_invoice(queryset)
        if self.producer_ids:
            queryset = queryset.filter(producer_id__in=self.producer_ids)
        return queryset.select_related("permanence", "producer").order_by(
            "-permanence__permanence_date",
            "producer__short_profile_name",
        )

    def member_accounts(self):
        if not AccountingPolicy.manage_member_balances():
            return Customer.objects.none()
        queryset = Customer.objects.filter(is_active=True, is_anonymized=False)
        if not AccountingPolicy.use_groups():
            queryset = queryset.filter(group__isnull=True)
        elif self.group_id:
            queryset = queryset.filter(group_id=self.group_id)
        if self.customer_ids:
            queryset = queryset.filter(pk__in=self.customer_ids)
        return queryset.select_related("user", "group").order_by(
            "short_basket_name"
        )

    def purchase_lines(self):
        """Offer filter applies only to detailed purchase-line exports."""
        queryset = Purchase.objects.all()
        if self.date_from:
            queryset = queryset.filter(permanence__permanence_date__gte=self.date_from)
        if self.date_to:
            queryset = queryset.filter(permanence__permanence_date__lte=self.date_to)
        if self.permanence_id:
            queryset = queryset.filter(permanence_id=self.permanence_id)
        if getattr(self, "offer_id", None):
            queryset = queryset.filter(offer_item_id=self.offer_id)
        if self.producer_ids:
            queryset = queryset.filter(producer_id__in=self.producer_ids)
        if self.customer_ids:
            queryset = queryset.filter(customer_id__in=self.customer_ids)
        if self.group_id and AccountingPolicy.use_groups():
            queryset = queryset.filter(customer__group_id=self.group_id)
        if self.status:
            queryset = queryset.filter(status=self.status)
        return queryset.select_related(
            "permanence",
            "producer",
            "customer",
            "offer_item",
        ).order_by(
            "-permanence__permanence_date",
            "producer__short_profile_name",
            "customer__short_basket_name",
        )

    def bank_movements(self):
        if not AccountingPolicy.manage_bank_account():
            return BankAccount.objects.none()
        queryset = BankAccount.objects.all()
        if self.date_from:
            queryset = queryset.filter(operation_date__gte=self.date_from)
        if self.date_to:
            queryset = queryset.filter(operation_date__lte=self.date_to)
        if self.permanence_id:
            queryset = queryset.filter(permanence_id=self.permanence_id)
        if self.producer_ids:
            queryset = queryset.filter(producer_id__in=self.producer_ids)
        if self.customer_ids:
            queryset = queryset.filter(customer_id__in=self.customer_ids)
        if self.group_id and AccountingPolicy.use_groups():
            queryset = queryset.filter(customer__group_id=self.group_id)
        if self.operation_status:
            queryset = queryset.filter(operation_status=self.operation_status)
        return queryset.select_related(
            "permanence",
            "producer",
            "customer",
        ).order_by("-operation_date", "-id")

    def preparation_trace_events(self):
        from repanier.models.preparation import PreparationSyncEvent

        queryset = PreparationSyncEvent.objects.all()
        if self.date_from:
            queryset = queryset.filter(permanence__permanence_date__gte=self.date_from)
        if self.date_to:
            queryset = queryset.filter(permanence__permanence_date__lte=self.date_to)
        if self.permanence_id:
            queryset = queryset.filter(permanence_id=self.permanence_id)
        if self.producer_ids:
            queryset = queryset.filter(purchase__producer_id__in=self.producer_ids)
        if self.customer_ids:
            queryset = queryset.filter(purchase__customer_id__in=self.customer_ids)
        if self.group_id and AccountingPolicy.use_groups():
            queryset = queryset.filter(purchase__customer__group_id=self.group_id)
        if self.status:
            queryset = queryset.filter(permanence__status=self.status)
        return queryset.select_related(
            "permanence",
            "purchase",
            "purchase__offer_item",
            "validated_by",
        ).order_by("permanence_id", "client_timestamp", "id")

    def preparation_trace_receipts(self):
        from repanier.models.preparation import DepositReceipt

        queryset = DepositReceipt.objects.all()
        if self.date_from:
            queryset = queryset.filter(permanence__permanence_date__gte=self.date_from)
        if self.date_to:
            queryset = queryset.filter(permanence__permanence_date__lte=self.date_to)
        if self.permanence_id:
            queryset = queryset.filter(permanence_id=self.permanence_id)
        if self.customer_ids:
            queryset = queryset.filter(customer_id__in=self.customer_ids)
        if self.group_id and AccountingPolicy.use_groups():
            queryset = queryset.filter(customer__group_id=self.group_id)
        if self.status:
            queryset = queryset.filter(permanence__status=self.status)
        return queryset.select_related(
            "permanence",
            "customer",
            "container_type",
        ).order_by("permanence_id", "client_timestamp", "id")


def export_purchase_lines(filters=None):
    filters = filters or AccountingExportFilters()
    if not AccountingPolicy.manage_accounting():
        return None
    header = [
        (_("Permanence"), 25),
        (_("Date"), 12),
        (_("Offer"), 30),
        (_("Producer"), 25),
        (_("Member"), 25),
        (_("Ordered"), 12),
        (_("Prepared"), 12),
        (_("Received"), 12),
        (_("Invoiced"), 12),
        (_("Origin"), 18),
    ]
    wb, ws = new_landscape_a4_sheet(
        None,
        _("Purchase lines"),
        _("Accounting export"),
        header,
    )
    row = 2
    for purchase in filters.purchase_lines().iterator(chunk_size=500):
        ws.cell(row=row, column=1, value=str(purchase.permanence))
        ws.cell(row=row, column=2, value=purchase.permanence.permanence_date)
        ws.cell(row=row, column=3, value=purchase.offer_item.get_long_name_with_customer_price())
        ws.cell(row=row, column=4, value=purchase.producer.short_profile_name)
        ws.cell(row=row, column=5, value=purchase.customer.short_basket_name)
        ws.cell(row=row, column=6, value=purchase.quantity_ordered)
        ws.cell(row=row, column=7, value=purchase.quantity_prepared)
        ws.cell(row=row, column=8, value=purchase.quantity_received)
        ws.cell(row=row, column=9, value=purchase.quantity_invoiced)
        ws.cell(row=row, column=10, value=purchase.origin)
        row += 1
    return wb


def export_preparation_trace(filters=None):
    filters = filters or AccountingExportFilters()

    header = [
        (_("Permanence"), 25),
        (_("UUID"), 38),
        (_("Operation"), 18),
        (_("Origin"), 16),
        (_("Validated by"), 22),
        (_("Validated at"), 22),
        (_("Accounting applied"), 22),
        (_("Status"), 15),
        (_("Conflict"), 25),
    ]
    wb, ws = new_landscape_a4_sheet(
        None,
        _("Preparation trace"),
        _("Accounting export"),
        header,
    )
    row = 2
    for event in filters.preparation_trace_events().iterator(chunk_size=500):
        ws.cell(row=row, column=1, value=str(event.permanence))
        ws.cell(row=row, column=2, value=str(event.uuid))
        ws.cell(row=row, column=3, value=event.operation)
        ws.cell(row=row, column=4, value=event.purchase.origin if event.purchase else "")
        ws.cell(row=row, column=5, value=str(event.validated_by) if event.validated_by else "")
        ws.cell(row=row, column=6, value=event.validated_at)
        ws.cell(row=row, column=7, value=event.accounting_applied_at)
        ws.cell(row=row, column=8, value=event.accounting_status or event.status)
        ws.cell(row=row, column=9, value=event.conflict_reason)
        row += 1

    wb, receipts_ws = new_landscape_a4_sheet(
        wb,
        _("Deposit receipts"),
        _("Accounting export"),
        [
            (_("Permanence"), 25),
            (_("UUID"), 38),
            (_("Customer"), 22),
            (_("Container"), 22),
            (_("Returned"), 12),
            (_("Missing"), 12),
            (_("Credit"), 12),
            (_("Accounting applied"), 22),
        ],
    )
    row = 2
    for receipt in filters.preparation_trace_receipts().iterator(chunk_size=500):
        receipts_ws.cell(row=row, column=1, value=str(receipt.permanence))
        receipts_ws.cell(row=row, column=2, value=str(receipt.uuid))
        receipts_ws.cell(row=row, column=3, value=str(receipt.customer) if receipt.customer else "")
        receipts_ws.cell(row=row, column=4, value=str(receipt.container_type))
        receipts_ws.cell(row=row, column=5, value=receipt.returned_count)
        receipts_ws.cell(row=row, column=6, value=receipt.missing_count)
        receipts_ws.cell(row=row, column=7, value=receipt.credit_amount.amount)
        receipts_ws.cell(row=row, column=8, value=receipt.accounting_applied_at)
        row += 1
    return wb


def _http_response(wb, filename):
    if not isinstance(wb, Workbook):
        raise TypeError("An openpyxl Workbook is required")
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="{}.xlsx"'.format(
        slugify(filename) or "accounting-export"
    )
    return response


def export_producer_closures(filters=None):
    filters = filters or AccountingExportFilters()
    if not AccountingPolicy.manage_accounting():
        return None

    wb = None
    header = [
        (_("Permanence"), 25),
        (_("Date"), 12),
        (_("Producer"), 25),
        (_("Status"), 15),
        (_("Calculated"), 15),
        (_("Claimed"), 15),
        (_("Booked"), 15),
        (_("Reference"), 20),
    ]
    wb, ws = new_landscape_a4_sheet(
        wb,
        _("Producer closures"),
        _("Accounting export"),
        header,
    )
    row = 2
    for invoice in filters.producer_closures().iterator(chunk_size=500):
        ws.cell(row=row, column=1, value=invoice.permanence.get_permanence_display())
        ws.cell(row=row, column=2, value=invoice.permanence.permanence_date)
        ws.cell(row=row, column=3, value=invoice.producer.short_profile_name)
        ws.cell(row=row, column=4, value=invoice.get_status_display())
        ws.cell(row=row, column=5, value=invoice.calculated_invoiced_balance.amount)
        ws.cell(row=row, column=6, value=invoice.to_be_invoiced_balance.amount)
        ws.cell(row=row, column=7, value=invoice.get_total_price_with_tax().amount)
        ws.cell(row=row, column=8, value=invoice.invoice_reference)
        row += 1

    return wb


def _report_write_info(ws, row, label, value, bold=False):
    c1 = ws.cell(row=row, column=1, value=label)
    c2 = ws.cell(row=row, column=2, value=value)
    c1.font = Font(bold=True)
    if bold:
        c2.font = Font(bold=True)
    return row + 1


def _report_write_guide(ws, start_row, lines):
    row = start_row
    for i, line in enumerate(lines):
        cell = ws.cell(row=row, column=1, value=line)
        if i == 0:
            cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=13)
        row += 1
    return row + 1


def _member_report_write_guide(ws, start_row):
    return _report_write_guide(
        ws,
        start_row,
        [
            _("How to read this document"),
            _("Sheet \"Accounted history\": only accounted invoices, their purchase details, and bank movements attached to them. Use this sheet to verify that your account is correct."),
            _("Sheet \"In progress (not accounted)\": orders in progress or not yet invoiced, and bank movements not yet attached to an invoice. These amounts may change."),
            _("The current balance shown above reflects the member's current accounting situation."),
        ],
    )


def _report_amount(value):
    if value is None:
        return ""
    amount = getattr(value, "amount", value)
    try:
        if amount == 0:
            return ""
    except Exception:
        pass
    return amount


def _report_write_table_header(ws, row, header):
    for col, item in enumerate(header, start=1):
        cell = ws.cell(row=row, column=col, value=item[0])
        cell.font = Font(bold=True)
        ws.column_dimensions[cell.column_letter].width = item[1]
    ws.freeze_panes = "A{}".format(row + 1)
    ws.print_title_rows = "{}:{}".format(row, row)
    return row + 1


def _report_write_detail_rows(ws, row, detail_rows):
    for _sort_date, _sort_id, values in sorted(
        detail_rows, key=lambda r: (r[0], r[1]), reverse=True
    ):
        for col, value in enumerate(values, start=1):
            ws.cell(row=row, column=col, value=value)
        row += 1
    return row


def export_member_accounts(filters=None):
    filters = filters or AccountingExportFilters()
    if not AccountingPolicy.manage_member_balances():
        return None

    customers_qs = filters.member_accounts()
    if filters.customer_ids:
        customers_qs = customers_qs.filter(pk__in=filters.customer_ids)
    if customers_qs.count() != 1:
        return None
    customer = customers_qs.select_related("user", "group").first()

    wb, ws = new_landscape_a4_sheet(
        None,
        _("Accounted history"),
        _("Member report"),
        header=None,
        add_print_title=False,
    )

    row = 1
    title_cell = ws.cell(row=row, column=1, value=_("Member report"))
    title_cell.font = Font(bold=True, size=14)
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=13)
    row += 2

    row = _report_write_info(ws, row, _("Member"), customer.short_basket_name)
    row = _report_write_info(ws, row, _("Email"), customer.user.email if customer.user else "")
    row = _report_write_info(ws, row, _("Report date"), timezone.localdate().strftime("%d/%m/%Y"))
    current_balance = customer.get_admin_balance() if hasattr(customer, "get_admin_balance") else customer.balance
    row = _report_write_info(ws, row, _("Current balance"), _report_amount(current_balance), bold=True)
    row += 1
    row = _member_report_write_guide(ws, row)

    header = [
        (_("Date"), 12),
        (_("Type"), 16),
        (_("Level"), 14),
        (_("Permanence"), 24),
        (_("Reference / description"), 38),
        (_("Producer"), 20),
        (_("Qty"), 10),
        (_("Unit price"), 12),
        (_("Debit"), 12),
        (_("Credit"), 12),
        (_("Status"), 14),
        (_("Reason"), 20),
        (_("Comment"), 30),
    ]
    row = _report_write_table_header(ws, row, header)

    accounted_invoices = (
        CustomerInvoice.objects.filter(
            customer_id=customer.id,
            status__in=[SaleStatus.INVOICED, SaleStatus.ARCHIVED],
        )
        .select_related("permanence")
        .prefetch_related("bankaccount_set")
        .order_by("-permanence__permanence_date", "-invoice_sort_order", "-id")
    )

    for invoice in accounted_invoices:
        permanence_label = str(invoice.permanence) if invoice.permanence_id else ""
        invoice_date = invoice.date_balance or (
            invoice.permanence.permanence_date if invoice.permanence_id else ""
        )
        invoice_total = invoice.get_total_price_with_tax()
        ws.cell(row=row, column=1, value=invoice_date)
        ws.cell(row=row, column=2, value=_("Invoice"))
        ws.cell(row=row, column=3, value=_("Invoice"))
        ws.cell(row=row, column=4, value=permanence_label)
        ws.cell(row=row, column=5, value=_("Invoice %(number)s") % {"number": invoice.id})
        ws.cell(row=row, column=6, value="")
        ws.cell(row=row, column=7, value="")
        ws.cell(row=row, column=8, value="")
        ws.cell(row=row, column=9, value=_report_amount(invoice_total))
        ws.cell(row=row, column=10, value="")
        ws.cell(row=row, column=11, value=str(invoice.get_status_display()))
        ws.cell(row=row, column=12, value="")
        ws.cell(row=row, column=13, value=getattr(invoice, "invoice_reference", "") or "")
        for col in range(1, 14):
            ws.cell(row=row, column=col).font = Font(bold=True)
        row += 1

        purchases = (
            Purchase.objects.filter(customer_invoice_id=invoice.id)
            .select_related("producer", "offer_item")
            .order_by("producer__short_profile_name", "offer_item__long_name_v2", "id")
        )
        for purchase in purchases:
            unit_price = purchase.get_customer_unit_price()
            line_total = purchase.selling_price
            ws.cell(row=row, column=1, value=invoice_date)
            ws.cell(row=row, column=2, value=_("Purchase"))
            ws.cell(row=row, column=3, value=_("Detail"))
            ws.cell(row=row, column=4, value=permanence_label)
            ws.cell(row=row, column=5, value=str(purchase.offer_item) if purchase.offer_item_id else "")
            ws.cell(row=row, column=6, value=purchase.producer.short_profile_name if purchase.producer_id else "")
            ws.cell(row=row, column=7, value=_report_amount(purchase.quantity_invoiced))
            ws.cell(row=row, column=8, value=_report_amount(unit_price))
            ws.cell(row=row, column=9, value=_report_amount(line_total))
            ws.cell(row=row, column=10, value="")
            ws.cell(row=row, column=11, value=str(_("Accounted")))
            ws.cell(row=row, column=12, value="")
            ws.cell(row=row, column=13, value=purchase.comment or "")
            row += 1

        for movement in invoice.bankaccount_set.all().order_by("-operation_date", "-id"):
            ws.cell(row=row, column=1, value=movement.operation_date)
            ws.cell(row=row, column=2, value=_("Bank movement"))
            ws.cell(row=row, column=3, value=_("Movement"))
            ws.cell(row=row, column=4, value=permanence_label)
            ws.cell(row=row, column=5, value=str(movement.get_operation_status_display()))
            ws.cell(row=row, column=6, value=movement.producer.short_profile_name if movement.producer_id else "")
            ws.cell(row=row, column=7, value="")
            ws.cell(row=row, column=8, value="")
            ws.cell(row=row, column=9, value=_report_amount(movement.bank_amount_out))
            ws.cell(row=row, column=10, value=_report_amount(movement.bank_amount_in))
            ws.cell(row=row, column=11, value=str(_("Accounted")))
            ws.cell(row=row, column=12, value=str(movement.get_business_reason_display()) if movement.business_reason else "")
            ws.cell(row=row, column=13, value=movement.operation_comment or "")
            row += 1

    wb, ws2 = new_landscape_a4_sheet(
        wb,
        _("In progress (not accounted)"),
        _("Member report"),
        header=None,
        add_print_title=False,
    )
    row = 1
    title2 = ws2.cell(row=row, column=1, value=_("In progress (not accounted)"))
    title2.font = Font(bold=True, size=14)
    ws2.merge_cells(start_row=row, start_column=1, end_row=row, end_column=13)
    row += 2
    info2 = ws2.cell(
        row=row,
        column=1,
        value=_("This sheet contains only items that are not yet accounted: orders in progress/not yet invoiced and bank movements not attached to an invoice. These amounts may change."),
    )
    info2.alignment = Alignment(wrap_text=True, vertical="top")
    ws2.merge_cells(start_row=row, start_column=1, end_row=row, end_column=13)
    row += 2

    row = _report_write_table_header(ws2, row, header)

    not_linked_movements = BankAccount.objects.filter(
        customer_id=customer.id,
        customer_invoice__isnull=True,
    ).select_related("permanence", "producer").order_by("operation_date", "id")
    for movement in not_linked_movements:
        permanence_label = str(movement.permanence) if movement.permanence_id else ""
        ws2.cell(row=row, column=1, value=movement.operation_date)
        ws2.cell(row=row, column=2, value=_("Bank movement"))
        ws2.cell(row=row, column=3, value=_("Movement"))
        ws2.cell(row=row, column=4, value=permanence_label)
        ws2.cell(row=row, column=5, value=str(movement.get_operation_status_display()))
        ws2.cell(row=row, column=6, value=movement.producer.short_profile_name if movement.producer_id else "")
        ws2.cell(row=row, column=7, value="")
        ws2.cell(row=row, column=8, value="")
        ws2.cell(row=row, column=9, value=_report_amount(movement.bank_amount_out))
        ws2.cell(row=row, column=10, value=_report_amount(movement.bank_amount_in))
        ws2.cell(row=row, column=11, value=str(_("Not accounted")))
        ws2.cell(row=row, column=12, value=str(movement.get_business_reason_display()) if movement.business_reason else "")
        ws2.cell(row=row, column=13, value=movement.operation_comment or "")
        row += 1

    in_progress_purchases = (
        Purchase.objects.filter(
            customer_id=customer.id,
            permanence__status__lte=SaleStatus.SEND,
        )
        .select_related("permanence", "producer", "offer_item")
        .order_by("permanence__permanence_date", "producer__short_profile_name", "offer_item__long_name_v2", "id")
    )
    for purchase in in_progress_purchases:
        permanence_label = str(purchase.permanence) if purchase.permanence_id else ""
        p_date = purchase.permanence.permanence_date if purchase.permanence_id else ""
        unit_price = purchase.get_customer_unit_price()
        line_total = purchase.selling_price
        status_label = str(purchase.permanence.get_status_display()) if purchase.permanence_id else str(_("Not accounted"))
        ws2.cell(row=row, column=1, value=p_date)
        ws2.cell(row=row, column=2, value=_("Purchase"))
        ws2.cell(row=row, column=3, value=_("Detail"))
        ws2.cell(row=row, column=4, value=permanence_label)
        ws2.cell(row=row, column=5, value=str(purchase.offer_item) if purchase.offer_item_id else "")
        ws2.cell(row=row, column=6, value=purchase.producer.short_profile_name if purchase.producer_id else "")
        ws2.cell(row=row, column=7, value=_report_amount(purchase.quantity_ordered))
        ws2.cell(row=row, column=8, value=_report_amount(unit_price))
        ws2.cell(row=row, column=9, value=_report_amount(line_total))
        ws2.cell(row=row, column=10, value="")
        ws2.cell(row=row, column=11, value=status_label)
        ws2.cell(row=row, column=12, value="")
        ws2.cell(row=row, column=13, value=purchase.comment or "")
        row += 1

    # Sheet 3: account verification / invoicing chain
    wb, ws3 = new_landscape_a4_sheet(
        wb,
        _("Account verification"),
        _("Member report"),
        header=None,
        add_print_title=False,
    )
    row = 1
    title3 = ws3.cell(row=row, column=1, value=_("Account verification"))
    title3.font = Font(bold=True, size=14)
    ws3.merge_cells(start_row=row, start_column=1, end_row=row, end_column=11)
    row += 2

    row = _report_write_info(ws3, row, _("Member"), customer.short_basket_name)
    row = _report_write_info(ws3, row, _("Email"), customer.user.email if customer.user else "")
    row = _report_write_info(ws3, row, _("Report date"), timezone.localdate().strftime("%d/%m/%Y"))
    row += 1

    bank_not_invoiced = customer.get_bank_not_invoiced()
    order_not_invoiced = customer.get_order_not_invoiced()
    accounted_balance = customer.balance
    current_balance = customer.get_admin_balance() if hasattr(customer, "get_admin_balance") else customer.balance
    calculated_balance = accounted_balance + bank_not_invoiced - order_not_invoiced
    difference = (getattr(calculated_balance, "amount", calculated_balance) or 0) - (
        getattr(current_balance, "amount", current_balance) or 0
    )

    recon_header = [
        (_("Component"), 40),
        (_("Amount"), 15),
        (_("Explanation"), 70),
    ]
    for col, item in enumerate(recon_header, start=1):
        cell = ws3.cell(row=row, column=col, value=item[0])
        cell.font = Font(bold=True)
        ws3.column_dimensions[cell.column_letter].width = item[1]
    row += 1

    recon_rows = [
        (
            _("Accounted balance (customer balance)"),
            _report_amount(accounted_balance),
            _("Balance stored on the member account; includes accounted invoices and accounting operations."),
        ),
        (
            _("+ Bank movements not attached to an invoice"),
            _report_amount(bank_not_invoiced),
            _("Sum of bank entries minus bank exits for movements not linked to a customer invoice."),
        ),
        (
            _("- Orders not invoiced"),
            _report_amount(order_not_invoiced),
            _("Orders in progress/not yet invoiced (status <= sent). They impact the current balance but are not yet accounted in invoices."),
        ),
        (
            _("= Calculated balance for verification"),
            _report_amount(calculated_balance),
            _("Accounted balance + bank movements not attached to an invoice - orders not invoiced."),
        ),
        (
            _("Current Repanier balance (authoritative)"),
            _report_amount(current_balance),
            _("Balance returned by Repanier (get_admin_balance). This value is authoritative."),
        ),
        (
            _("Difference"),
            difference if difference != 0 else "",
            _("Should be 0.00. If not, check the lines below and contact the group administrator."),
        ),
    ]
    for label, amount, explanation in recon_rows:
        safe_label = label
        if isinstance(label, str) and label[:1] in "=+-":
            safe_label = "\u200b" + label
        c1 = ws3.cell(row=row, column=1, value=safe_label)
        c1.font = Font(bold=True)
        ws3.cell(row=row, column=2, value=amount)
        ws3.cell(row=row, column=3, value=explanation)
        row += 1
    row += 1

    note = ws3.cell(
        row=row,
        column=1,
        value=_("Transparency note: all member bank movements are listed below. Movements linked to an accounted invoice are already reflected in the accounted balance; they are shown for traceability but must not be added again."),
    )
    note.alignment = Alignment(wrap_text=True, vertical="top")
    ws3.merge_cells(start_row=row, start_column=1, end_row=row, end_column=11)
    row += 2

    detail_header = [
        (_("Date"), 12),
        (_("Type"), 18),
        (_("Reference / description"), 38),
        (_("Permanence"), 24),
        (_("Invoice link"), 16),
        (_("Debit"), 12),
        (_("Credit"), 12),
        (_("Status"), 20),
        (_("Reason"), 20),
        (_("Comment"), 30),
        (_("Balance impact"), 18),
    ]
    row = _report_write_table_header(ws3, row, detail_header)

    detail_rows = []

    def _movement_reference(movement):
        if movement.operation_status == BankMovement.NOT_LATEST_TOTAL:
            return ""
        return str(movement.get_operation_status_display())

    # Bank movements not attached to an invoice (compose bank_not_invoiced)
    not_linked = BankAccount.objects.filter(
        customer_id=customer.id,
        customer_invoice__isnull=True,
    ).select_related("permanence", "producer", "customer_invoice").order_by("operation_date", "id")
    for movement in not_linked:
        permanence_label = str(movement.permanence) if movement.permanence_id else ""
        impact = (getattr(movement.bank_amount_in, "amount", movement.bank_amount_in) or 0) - (
            getattr(movement.bank_amount_out, "amount", movement.bank_amount_out) or 0
        )
        detail_rows.append(
            (
                movement.operation_date or datetime.date.min,
                movement.id,
                [
                    movement.operation_date,
                    _("Bank movement (not invoiced)"),
                    _movement_reference(movement),
                    permanence_label,
                    "",
                    _report_amount(movement.bank_amount_out),
                    _report_amount(movement.bank_amount_in),
                    str(_("Not accounted")),
                    str(movement.get_business_reason_display()) if movement.business_reason else "",
                    movement.operation_comment or "",
                    impact if impact != 0 else "",
                ],
            )
        )

    # Orders not invoiced (compose order_not_invoiced)
    not_invoiced_orders = CustomerInvoice.objects.filter(
        customer_id=customer.id,
        status__lte=SaleStatus.SEND,
        customer_charged_id=customer.id,
    ).select_related("permanence").order_by("permanence__permanence_date", "id")
    for inv in not_invoiced_orders:
        permanence_label = str(inv.permanence) if inv.permanence_id else ""
        inv_date = inv.date_balance or (inv.permanence.permanence_date if inv.permanence_id else "")
        try:
            base = inv.total_price_with_tax.amount
        except Exception:
            base = 0
        try:
            dp = inv.delta_price_with_tax.amount
        except Exception:
            dp = 0
        try:
            dt = inv.delta_transport.amount
        except Exception:
            dt = 0
        order_total = base + dp + dt
        sort_date = inv_date if isinstance(inv_date, datetime.date) else datetime.date.min
        detail_rows.append(
            (
                sort_date,
                inv.id,
                [
                    inv_date,
                    _("Order not invoiced"),
                    _("Invoice %(number)s") % {"number": inv.id},
                    permanence_label,
                    "",
                    order_total if order_total != 0 else "",
                    "",
                    str(inv.get_status_display()),
                    "",
                    "",
                    (-order_total) if order_total != 0 else "",
                ],
            )
        )

    # Bank movements attached to accounted invoices (transparency only)
    linked_movements = BankAccount.objects.filter(
        customer_id=customer.id,
        customer_invoice__isnull=False,
        customer_invoice__status__in=[SaleStatus.INVOICED, SaleStatus.ARCHIVED],
    ).select_related("permanence", "producer", "customer_invoice").order_by("operation_date", "id")
    for movement in linked_movements:
        permanence_label = str(movement.permanence) if movement.permanence_id else ""
        inv_label = _("Invoice %(number)s") % {"number": movement.customer_invoice_id}
        detail_rows.append(
            (
                movement.operation_date or datetime.date.min,
                movement.id,
                [
                    movement.operation_date,
                    _("Bank movement (linked to accounted invoice)"),
                    _movement_reference(movement),
                    permanence_label,
                    inv_label,
                    _report_amount(movement.bank_amount_out),
                    _report_amount(movement.bank_amount_in),
                    str(_("Accounted")),
                    str(movement.get_business_reason_display()) if movement.business_reason else "",
                    movement.operation_comment or "",
                    _("Included in accounted balance"),
                ],
            )
        )

    # Accounted invoices (included in accounted balance, for verification chain)
    accounted_invoices = CustomerInvoice.objects.filter(
        customer_id=customer.id,
        status__in=[SaleStatus.INVOICED, SaleStatus.ARCHIVED],
    ).select_related("permanence").order_by("permanence__permanence_date", "id")
    for inv in accounted_invoices:
        permanence_label = str(inv.permanence) if inv.permanence_id else ""
        inv_date = inv.date_balance or (inv.permanence.permanence_date if inv.permanence_id else "")
        sort_date = inv_date if isinstance(inv_date, datetime.date) else datetime.date.min
        total = inv.get_total_price_with_tax()
        total_amount = getattr(total, "amount", total) or 0
        detail_rows.append(
            (
                sort_date,
                inv.id,
                [
                    inv_date,
                    _("Accounted invoice"),
                    _("Invoice %(number)s") % {"number": inv.id},
                    permanence_label,
                    _("Invoice %(number)s") % {"number": inv.id},
                    total_amount if total_amount != 0 else "",
                    "",
                    str(inv.get_status_display()),
                    "",
                    "",
                    _("Included in accounted balance"),
                ],
            )
        )

    init_amount = getattr(customer.initial_balance, "amount", customer.initial_balance) or 0
    init_debit = abs(init_amount) if init_amount < 0 else ""
    init_credit = init_amount if init_amount >= 0 else ""
    detail_rows.append(
        (
            datetime.date.min,
            -1,
            [
                customer.date_balance or "",
                _("Initial balance"),
                _("Member initial balance recorded in Repanier."),
                "",
                "",
                init_debit,
                init_credit,
                "",
                "",
                "",
                "",
            ],
        )
    )

    row = _report_write_detail_rows(ws3, row, detail_rows)

    wb._sheets = [ws3, ws, ws2]
    return wb


def _producer_report_write_guide(ws, start_row):
    return _report_write_guide(
        ws,
        start_row,
        [
            _("How to read this document"),
            _("Sheet \"Accounted history\": only accounted producer invoices, their sale details, and bank movements attached to them. Use this sheet to verify that the account is correct."),
            _("Sheet \"In progress (not accounted)\": orders in progress or not yet invoiced, and bank movements not yet attached to an invoice. These amounts may change."),
            _("The current balance shown above reflects the producer's current accounting situation."),
        ],
    )


def export_producer_accounts(filters=None):
    filters = filters or AccountingExportFilters()
    if not AccountingPolicy.manage_accounting():
        return None

    producers_qs = Producer.objects.filter(is_active=True)
    if filters.producer_ids:
        producers_qs = producers_qs.filter(pk__in=filters.producer_ids)
    if producers_qs.count() != 1:
        return None
    producer = producers_qs.first()

    wb, ws = new_landscape_a4_sheet(
        None,
        _("Accounted history"),
        _("Producer report"),
        header=None,
        add_print_title=False,
    )

    row = 1
    title_cell = ws.cell(row=row, column=1, value=_("Producer report"))
    title_cell.font = Font(bold=True, size=14)
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=13)
    row += 2

    row = _report_write_info(ws, row, _("Producer"), producer.short_profile_name)
    row = _report_write_info(ws, row, _("Email"), producer.email or "")
    row = _report_write_info(ws, row, _("Report date"), timezone.localdate().strftime("%d/%m/%Y"))
    current_balance = producer.get_admin_balance() if hasattr(producer, "get_admin_balance") else producer.balance
    row = _report_write_info(ws, row, _("Current balance"), _report_amount(current_balance), bold=True)
    row += 1
    row = _producer_report_write_guide(ws, row)

    header = [
        (_("Date"), 12),
        (_("Type"), 16),
        (_("Level"), 14),
        (_("Permanence"), 24),
        (_("Reference / description"), 38),
        (_("Customer"), 20),
        (_("Qty"), 10),
        (_("Unit price"), 12),
        (_("Debit"), 12),
        (_("Credit"), 12),
        (_("Status"), 14),
        (_("Reason"), 20),
        (_("Comment"), 30),
    ]
    row = _report_write_table_header(ws, row, header)

    accounted_invoices = (
        ProducerInvoice.objects.filter(
            producer_id=producer.id,
            status__in=[SaleStatus.INVOICED, SaleStatus.ARCHIVED],
        )
        .select_related("permanence")
        .prefetch_related("bankaccount_set")
        .order_by("-permanence__permanence_date", "-invoice_sort_order", "-id")
    )

    for invoice in accounted_invoices:
        permanence_label = str(invoice.permanence) if invoice.permanence_id else ""
        invoice_date = invoice.date_balance or (
            invoice.permanence.permanence_date if invoice.permanence_id else ""
        )
        invoice_total = invoice.get_total_price_with_tax()
        ws.cell(row=row, column=1, value=invoice_date)
        ws.cell(row=row, column=2, value=_("Invoice"))
        ws.cell(row=row, column=3, value=_("Invoice"))
        ws.cell(row=row, column=4, value=permanence_label)
        ws.cell(row=row, column=5, value=_("Invoice %(number)s") % {"number": invoice.id})
        ws.cell(row=row, column=6, value="")
        ws.cell(row=row, column=7, value="")
        ws.cell(row=row, column=8, value="")
        ws.cell(row=row, column=9, value="")
        ws.cell(row=row, column=10, value=_report_amount(invoice_total))
        ws.cell(row=row, column=11, value=str(invoice.get_status_display()))
        ws.cell(row=row, column=12, value="")
        ws.cell(row=row, column=13, value=getattr(invoice, "invoice_reference", "") or "")
        for col in range(1, 14):
            ws.cell(row=row, column=col).font = Font(bold=True)
        row += 1

        purchases = (
            Purchase.objects.filter(producer_invoice_id=invoice.id)
            .select_related("customer", "offer_item")
            .order_by("customer__short_basket_name", "offer_item__long_name_v2", "id")
        )
        for purchase in purchases:
            unit_price = purchase.get_producer_unit_price()
            line_total = purchase.purchase_price
            ws.cell(row=row, column=1, value=invoice_date)
            ws.cell(row=row, column=2, value=_("Sale"))
            ws.cell(row=row, column=3, value=_("Detail"))
            ws.cell(row=row, column=4, value=permanence_label)
            ws.cell(row=row, column=5, value=str(purchase.offer_item) if purchase.offer_item_id else "")
            ws.cell(row=row, column=6, value=purchase.customer.short_basket_name if purchase.customer_id else "")
            ws.cell(row=row, column=7, value=_report_amount(purchase.quantity_invoiced))
            ws.cell(row=row, column=8, value=_report_amount(unit_price))
            ws.cell(row=row, column=9, value="")
            ws.cell(row=row, column=10, value=_report_amount(line_total))
            ws.cell(row=row, column=11, value=str(_("Accounted")))
            ws.cell(row=row, column=12, value="")
            ws.cell(row=row, column=13, value=purchase.comment or "")
            row += 1

        for movement in invoice.bankaccount_set.all().order_by("-operation_date", "-id"):
            ws.cell(row=row, column=1, value=movement.operation_date)
            ws.cell(row=row, column=2, value=_("Bank movement"))
            ws.cell(row=row, column=3, value=_("Movement"))
            ws.cell(row=row, column=4, value=permanence_label)
            ws.cell(row=row, column=5, value=str(movement.get_operation_status_display()))
            ws.cell(row=row, column=6, value=movement.customer.short_basket_name if movement.customer_id else "")
            ws.cell(row=row, column=7, value="")
            ws.cell(row=row, column=8, value="")
            ws.cell(row=row, column=9, value=_report_amount(movement.bank_amount_out))
            ws.cell(row=row, column=10, value=_report_amount(movement.bank_amount_in))
            ws.cell(row=row, column=11, value=str(_("Accounted")))
            ws.cell(row=row, column=12, value=str(movement.get_business_reason_display()) if movement.business_reason else "")
            ws.cell(row=row, column=13, value=movement.operation_comment or "")
            row += 1

    wb, ws2 = new_landscape_a4_sheet(
        wb,
        _("In progress (not accounted)"),
        _("Producer report"),
        header=None,
        add_print_title=False,
    )
    row = 1
    title2 = ws2.cell(row=row, column=1, value=_("In progress (not accounted)"))
    title2.font = Font(bold=True, size=14)
    ws2.merge_cells(start_row=row, start_column=1, end_row=row, end_column=13)
    row += 2
    info2 = ws2.cell(
        row=row,
        column=1,
        value=_("This sheet contains only items that are not yet accounted: orders in progress/not yet invoiced and bank movements not attached to an invoice. These amounts may change."),
    )
    info2.alignment = Alignment(wrap_text=True, vertical="top")
    ws2.merge_cells(start_row=row, start_column=1, end_row=row, end_column=13)
    row += 2

    row = _report_write_table_header(ws2, row, header)

    not_linked_movements = BankAccount.objects.filter(
        producer_id=producer.id,
        producer_invoice__isnull=True,
    ).select_related("permanence", "customer").order_by("operation_date", "id")
    for movement in not_linked_movements:
        permanence_label = str(movement.permanence) if movement.permanence_id else ""
        ws2.cell(row=row, column=1, value=movement.operation_date)
        ws2.cell(row=row, column=2, value=_("Bank movement"))
        ws2.cell(row=row, column=3, value=_("Movement"))
        ws2.cell(row=row, column=4, value=permanence_label)
        ws2.cell(row=row, column=5, value=str(movement.get_operation_status_display()))
        ws2.cell(row=row, column=6, value=movement.customer.short_basket_name if movement.customer_id else "")
        ws2.cell(row=row, column=7, value="")
        ws2.cell(row=row, column=8, value="")
        ws2.cell(row=row, column=9, value=_report_amount(movement.bank_amount_out))
        ws2.cell(row=row, column=10, value=_report_amount(movement.bank_amount_in))
        ws2.cell(row=row, column=11, value=str(_("Not accounted")))
        ws2.cell(row=row, column=12, value=str(movement.get_business_reason_display()) if movement.business_reason else "")
        ws2.cell(row=row, column=13, value=movement.operation_comment or "")
        row += 1

    in_progress_purchases = (
        Purchase.objects.filter(
            producer_id=producer.id,
            permanence__status__lte=SaleStatus.SEND,
        )
        .select_related("permanence", "customer", "offer_item")
        .order_by("permanence__permanence_date", "customer__short_basket_name", "offer_item__long_name_v2", "id")
    )
    for purchase in in_progress_purchases:
        permanence_label = str(purchase.permanence) if purchase.permanence_id else ""
        p_date = purchase.permanence.permanence_date if purchase.permanence_id else ""
        unit_price = purchase.get_producer_unit_price()
        line_total = purchase.purchase_price
        status_label = str(purchase.permanence.get_status_display()) if purchase.permanence_id else str(_("Not accounted"))
        ws2.cell(row=row, column=1, value=p_date)
        ws2.cell(row=row, column=2, value=_("Sale"))
        ws2.cell(row=row, column=3, value=_("Detail"))
        ws2.cell(row=row, column=4, value=permanence_label)
        ws2.cell(row=row, column=5, value=str(purchase.offer_item) if purchase.offer_item_id else "")
        ws2.cell(row=row, column=6, value=purchase.customer.short_basket_name if purchase.customer_id else "")
        ws2.cell(row=row, column=7, value=_report_amount(purchase.quantity_ordered))
        ws2.cell(row=row, column=8, value=_report_amount(unit_price))
        ws2.cell(row=row, column=9, value="")
        ws2.cell(row=row, column=10, value=_report_amount(line_total))
        ws2.cell(row=row, column=11, value=status_label)
        ws2.cell(row=row, column=12, value="")
        ws2.cell(row=row, column=13, value=purchase.comment or "")
        row += 1

    # Sheet 3: account verification / invoicing chain
    wb, ws3 = new_landscape_a4_sheet(
        wb,
        _("Account verification"),
        _("Producer report"),
        header=None,
        add_print_title=False,
    )
    row = 1
    title3 = ws3.cell(row=row, column=1, value=_("Account verification"))
    title3.font = Font(bold=True, size=14)
    ws3.merge_cells(start_row=row, start_column=1, end_row=row, end_column=11)
    row += 2

    row = _report_write_info(ws3, row, _("Producer"), producer.short_profile_name)
    row = _report_write_info(ws3, row, _("Email"), producer.email or "")
    row = _report_write_info(ws3, row, _("Report date"), timezone.localdate().strftime("%d/%m/%Y"))
    row += 1

    bank_not_invoiced = producer.get_bank_not_invoiced()
    order_not_invoiced = producer.get_order_not_invoiced()
    accounted_balance = producer.balance
    current_balance = producer.get_admin_balance() if hasattr(producer, "get_admin_balance") else producer.balance
    calculated_balance = accounted_balance - bank_not_invoiced + order_not_invoiced
    difference = (getattr(calculated_balance, "amount", calculated_balance) or 0) - (
        getattr(current_balance, "amount", current_balance) or 0
    )

    recon_header = [
        (_("Component"), 40),
        (_("Amount"), 15),
        (_("Explanation"), 70),
    ]
    for col, item in enumerate(recon_header, start=1):
        cell = ws3.cell(row=row, column=col, value=item[0])
        cell.font = Font(bold=True)
        ws3.column_dimensions[cell.column_letter].width = item[1]
    row += 1

    recon_rows = [
        (
            _("Accounted balance (producer balance)"),
            _report_amount(accounted_balance),
            _("Balance stored on the producer account; includes accounted invoices and accounting operations."),
        ),
        (
            _("- Bank movements not attached to an invoice"),
            _report_amount(bank_not_invoiced),
            _("Sum of bank exits minus bank entries for movements not linked to a producer invoice."),
        ),
        (
            _("+ Orders not invoiced"),
            _report_amount(order_not_invoiced),
            _("Orders in progress/not yet invoiced (status <= sent). They impact the current balance but are not yet accounted in invoices."),
        ),
        (
            _("= Calculated balance for verification"),
            _report_amount(calculated_balance),
            _("Accounted balance - bank movements not attached to an invoice + orders not invoiced."),
        ),
        (
            _("Current Repanier balance (authoritative)"),
            _report_amount(current_balance),
            _("Balance returned by Repanier (get_admin_balance). This value is authoritative."),
        ),
        (
            _("Difference"),
            difference if difference != 0 else "",
            _("Should be 0.00. If not, check the lines below and contact the group administrator."),
        ),
    ]
    for label, amount, explanation in recon_rows:
        safe_label = label
        if isinstance(label, str) and label[:1] in "=+-":
            safe_label = "\u200b" + label
        c1 = ws3.cell(row=row, column=1, value=safe_label)
        c1.font = Font(bold=True)
        ws3.cell(row=row, column=2, value=amount)
        ws3.cell(row=row, column=3, value=explanation)
        row += 1
    row += 1

    note = ws3.cell(
        row=row,
        column=1,
        value=_("Transparency note: all producer bank movements are listed below. Movements linked to an accounted invoice are already reflected in the accounted balance; they are shown for traceability but must not be added again."),
    )
    note.alignment = Alignment(wrap_text=True, vertical="top")
    ws3.merge_cells(start_row=row, start_column=1, end_row=row, end_column=11)
    row += 2

    detail_header = [
        (_("Date"), 12),
        (_("Type"), 18),
        (_("Reference / description"), 38),
        (_("Permanence"), 24),
        (_("Invoice link"), 16),
        (_("Debit"), 12),
        (_("Credit"), 12),
        (_("Status"), 20),
        (_("Reason"), 20),
        (_("Comment"), 30),
        (_("Balance impact"), 18),
    ]
    row = _report_write_table_header(ws3, row, detail_header)

    detail_rows = []

    def _producer_movement_reference(movement):
        if movement.operation_status == BankMovement.NOT_LATEST_TOTAL:
            return ""
        return str(movement.get_operation_status_display())

    not_linked = BankAccount.objects.filter(
        producer_id=producer.id,
        producer_invoice__isnull=True,
    ).select_related("permanence", "customer", "producer_invoice").order_by("operation_date", "id")
    for movement in not_linked:
        permanence_label = str(movement.permanence) if movement.permanence_id else ""
        impact = (getattr(movement.bank_amount_out, "amount", movement.bank_amount_out) or 0) - (
            getattr(movement.bank_amount_in, "amount", movement.bank_amount_in) or 0
        )
        detail_rows.append(
            (
                movement.operation_date or datetime.date.min,
                movement.id,
                [
                    movement.operation_date,
                    _("Bank movement (not invoiced)"),
                    _producer_movement_reference(movement),
                    permanence_label,
                    "",
                    _report_amount(movement.bank_amount_out),
                    _report_amount(movement.bank_amount_in),
                    str(_("Not accounted")),
                    str(movement.get_business_reason_display()) if movement.business_reason else "",
                    movement.operation_comment or "",
                    impact if impact != 0 else "",
                ],
            )
        )

    not_invoiced_orders = ProducerInvoice.objects.filter(
        producer_id=producer.id,
        status__gte=SaleStatus.OPENED,
        status__lte=SaleStatus.SEND,
    ).select_related("permanence").order_by("permanence__permanence_date", "id")
    for inv in not_invoiced_orders:
        permanence_label = str(inv.permanence) if inv.permanence_id else ""
        inv_date = inv.date_balance or (inv.permanence.permanence_date if inv.permanence_id else "")
        try:
            base = inv.get_total_price_with_tax().amount
        except Exception:
            base = 0
        try:
            dp = inv.delta_price_with_tax.amount
        except Exception:
            dp = 0
        try:
            dt = inv.delta_transport.amount
        except Exception:
            dt = 0
        order_total = base + dp + dt
        sort_date = inv_date if isinstance(inv_date, datetime.date) else datetime.date.min
        detail_rows.append(
            (
                sort_date,
                inv.id,
                [
                    inv_date,
                    _("Order not invoiced"),
                    _("Invoice %(number)s") % {"number": inv.id},
                    permanence_label,
                    "",
                    "",
                    order_total if order_total != 0 else "",
                    str(inv.get_status_display()),
                    "",
                    "",
                    order_total if order_total != 0 else "",
                ],
            )
        )

    linked_movements = BankAccount.objects.filter(
        producer_id=producer.id,
        producer_invoice__isnull=False,
        producer_invoice__status__in=[SaleStatus.INVOICED, SaleStatus.ARCHIVED],
    ).select_related("permanence", "customer", "producer_invoice").order_by("operation_date", "id")
    for movement in linked_movements:
        permanence_label = str(movement.permanence) if movement.permanence_id else ""
        inv_label = _("Invoice %(number)s") % {"number": movement.customer_invoice_id if movement.customer_invoice_id else movement.producer_invoice_id}
        detail_rows.append(
            (
                movement.operation_date or datetime.date.min,
                movement.id,
                [
                    movement.operation_date,
                    _("Bank movement (linked to accounted invoice)"),
                    _producer_movement_reference(movement),
                    permanence_label,
                    _("Invoice %(number)s") % {"number": movement.producer_invoice_id},
                    _report_amount(movement.bank_amount_out),
                    _report_amount(movement.bank_amount_in),
                    str(_("Accounted")),
                    str(movement.get_business_reason_display()) if movement.business_reason else "",
                    movement.operation_comment or "",
                    _("Included in accounted balance"),
                ],
            )
        )

    accounted_invoices_3 = ProducerInvoice.objects.filter(
        producer_id=producer.id,
        status__in=[SaleStatus.INVOICED, SaleStatus.ARCHIVED],
    ).select_related("permanence").order_by("permanence__permanence_date", "id")
    for inv in accounted_invoices_3:
        permanence_label = str(inv.permanence) if inv.permanence_id else ""
        inv_date = inv.date_balance or (inv.permanence.permanence_date if inv.permanence_id else "")
        sort_date = inv_date if isinstance(inv_date, datetime.date) else datetime.date.min
        total = inv.get_total_price_with_tax()
        total_amount = getattr(total, "amount", total) or 0
        detail_rows.append(
            (
                sort_date,
                inv.id,
                [
                    inv_date,
                    _("Accounted invoice"),
                    _("Invoice %(number)s") % {"number": inv.id},
                    permanence_label,
                    _("Invoice %(number)s") % {"number": inv.id},
                    "",
                    total_amount if total_amount != 0 else "",
                    str(inv.get_status_display()),
                    "",
                    "",
                    _("Included in accounted balance"),
                ],
            )
        )

    init_amount = getattr(producer.initial_balance, "amount", producer.initial_balance) or 0
    init_debit = abs(init_amount) if init_amount < 0 else ""
    init_credit = init_amount if init_amount >= 0 else ""
    detail_rows.append(
        (
            datetime.date.min,
            -1,
            [
                producer.date_balance or "",
                _("Initial balance"),
                _("Producer initial balance recorded in Repanier."),
                "",
                "",
                init_debit,
                init_credit,
                "",
                "",
                "",
                "",
            ],
        )
    )

    row = _report_write_detail_rows(ws3, row, detail_rows)

    wb._sheets = [ws3, ws, ws2]
    return wb


def export_producer_accounts_response(filters=None):
    wb = export_producer_accounts(filters)
    if wb is None:
        return None
    response = _http_response(wb, "producer-report")
    return response


def export_closing_producer_response(filters=None):
    wb = export_producer_closures(filters)
    if wb is None:
        return None
    response = _http_response(wb, "producer-closures")
    return response


def export_member_accounts_response(filters=None):
    wb = export_member_accounts(filters)
    if wb is None:
        return None
    response = _http_response(wb, "member-report")
    return response
