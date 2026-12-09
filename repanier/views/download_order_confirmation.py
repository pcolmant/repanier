from django.conf import settings
from django.http import Http404
from django.http import HttpResponse
from django.utils import timezone, translation
from django.utils.formats import date_format
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from repanier.models.invoice import CustomerInvoice
from repanier.models.order_confirmation import OrderConfirmation
from repanier.xlsx.xlsx_order import generate_customer_xlsx
from repanier.xlsx.xlsx_order_confirmation import export_confirmation_from_snapshot


@never_cache
@require_GET
def download_order_confirmation(request, customer_invoice_id):
    """Download the confirmed order, i.e. the same workbook as the one
    attached to the confirmation email.

    Owner or staff only, and only while the document still reflects the
    sealed snapshot: no seal, or a booked / archived invoice, is a 404.
    """
    user = request.user
    if not user.is_authenticated:
        raise Http404
    if user.is_repanier_staff:
        customer_invoice = CustomerInvoice.objects.filter(
            id=customer_invoice_id
        ).first()
    else:
        customer_invoice = CustomerInvoice.objects.filter(
            customer__user_id=user.id, id=customer_invoice_id
        ).first()
    if customer_invoice is None:
        raise Http404
    if not customer_invoice.may_download_order_confirmation:
        raise Http404
    wb = generate_customer_xlsx(
        permanence=customer_invoice.permanence, customer_invoice=customer_invoice
    )[0]
    if wb is None:
        raise Http404
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = "attachment; filename={0}-{1}-{2}.xlsx".format(
        _("Order confirmation"),
        settings.REPANIER_SETTINGS_GROUP_NAME,
        customer_invoice.permanence,
    )
    wb.save(response)
    return response


@never_cache
@require_GET
def download_order_confirmation_entry(request, customer_invoice_id):
    """Download the last confirmation recorded in the journal: the
    exact sealed snapshot, even if the order has since been modified,
    re-signed or closed. Owner or staff only."""
    user = request.user
    if not user.is_authenticated:
        raise Http404
    if user.is_repanier_staff:
        customer_invoice = CustomerInvoice.objects.filter(
            id=customer_invoice_id
        ).first()
    else:
        customer_invoice = CustomerInvoice.objects.filter(
            customer__user_id=user.id, id=customer_invoice_id
        ).first()
    if customer_invoice is None:
        raise Http404
    # The journal ordering puts the last confirmation first.
    entry = OrderConfirmation.objects.filter(
        customer_invoice_id=customer_invoice.id
    ).first()
    if entry is None:
        raise Http404
    translation.activate(customer_invoice.customer.language)
    confirmed_at_display = date_format(
        timezone.localtime(entry.confirmed_at), "DATETIME_FORMAT"
    )
    wb = export_confirmation_from_snapshot(
        entry.snapshot, confirmed_at_display=confirmed_at_display
    )
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = "attachment; filename={0}-{1}-{2}.xlsx".format(
        _("Order confirmation"),
        settings.REPANIER_SETTINGS_GROUP_NAME,
        customer_invoice.permanence,
    )
    wb.save(response)
    return response
