import os
import re

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _

from repanier.models.customer import Customer
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.services.tasks import get_task_service
from repanier.xlsx.export_file import (
    EXPORT_AVAILABLE_STATUSES,
    export_available,
    make_producer_order_token,
    permanence_export_download_url,
    resolve_export_token,
    resolve_producer_order_token,
)


def _member_has_task(request, permanence):
    """Same audience as the xlsx button in the task mails: members with a
    task on this permanence, plus the staff."""
    if request.user.is_staff:
        return True
    customer = Customer.objects.filter(user_id=request.user.id).only("id").first()
    if customer is None:
        return False
    return get_task_service().has_task(customer.id, permanence.id)


def _preparation_contacts(permanence, viewer_customer_id):
    task_service = get_task_service()
    roles_map = task_service.roles_by_customer(permanence.id) or {}
    links_map = task_service.task_links_by_customer(permanence.id) or {}
    contacts = []
    seen = set()
    for customer in task_service.board_customers(permanence.id):
        if customer.id in seen:
            continue
        seen.add(customer.id)
        is_self = customer.id == viewer_customer_id
        if is_self:
            name = _("(Yourself)")
        else:
            name = (customer.long_basket_name or "").strip()
        phone = (customer.phone1 or "").strip() or (customer.phone2 or "").strip()
        contacts.append(
            {
                "name": name,
                "phone": phone,
                # tel: URIs forbid whitespace; keep the display value as-is.
                "phone_uri": re.sub(r"\s+", "", phone),
                "is_self": is_self,
                "roles": ", ".join(roles_map.get(customer.id, [])),
                "role_links": links_map.get(customer.id, []),
            }
        )
    return contacts


@login_required
def permanence_exports_view(request, permanence_id):
    permanence = get_object_or_404(Permanence, id=permanence_id)
    if not _member_has_task(request, permanence):
        # The signed download link (30 days, no login) must not be handed
        # to any connected member: only the preparation team may see it.
        # A friendly in-app page explains it - without revealing whether
        # an order list exists.
        return render(
            request,
            "repanier/permanence_exports.html",
            {
                "permanence": permanence,
                "not_on_duty": True,
                "has_export": False,
                "download_url": "",
            },
            status=403,
        )
    has_export = export_available(permanence)
    customer = Customer.objects.filter(user_id=request.user.id).only("id").first()
    customer_id = customer.id if customer is not None else None
    task_service = get_task_service()
    tour_url_getter = getattr(task_service, "member_tour_url", None)
    task_tour_url = (
        tour_url_getter(customer_id, permanence.id)
        if callable(tour_url_getter)
        else ""
    )
    return render(
        request,
        "repanier/permanence_exports.html",
        {
            "permanence": permanence,
            "has_export": has_export,
            "download_url": (
                permanence_export_download_url(permanence) if has_export else ""
            ),
            "closure_deadline": permanence.get_automatic_closing_datetime(),
            "task_tour_url": task_tour_url,
            "preparation_contacts": _preparation_contacts(permanence, customer_id),
        },
    )


def permanence_export_download(request, permanence_id, token):
    resolved_id = resolve_export_token(token)
    if resolved_id is None or resolved_id != permanence_id:
        raise Http404(_("Invalid or expired export link."))
    permanence = get_object_or_404(Permanence, id=permanence_id)
    if not export_available(permanence):
        # Reopened or cancelled permanence: the stored export is stale,
        # the signed link (30 days, no login) must not serve it.
        raise Http404(_("No export available for this order."))
    path = os.path.join(settings.MEDIA_ROOT, permanence.export_xlsx)
    if not os.path.isfile(path):
        raise Http404(_("Export file not found."))
    return FileResponse(
        open(path, "rb"),
        as_attachment=True,
        filename=os.path.basename(path),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def producer_order_download(request, permanence_id, producer_id, token):
    """Login-free, signed download of one producer order workbook.

    Used by the manual-resend workflow when the mail provider throttles:
    the link is handed to the producer (in the mailto: body) or downloaded
    by the responsible preparing the mail. Regenerated on the fly, so the
    workbook always reflects the closed order.
    """
    from io import BytesIO

    from repanier.xlsx.xlsx_order import generate_producer_xlsx

    resolved = resolve_producer_order_token(token)
    if resolved is None or resolved != (permanence_id, producer_id):
        raise Http404(_("Invalid or expired export link."))
    permanence = get_object_or_404(Permanence, id=permanence_id)
    # Same guard as the stored export: a reopened or cancelled permanence
    # must not serve an order sheet through the signed link.
    if permanence.status not in EXPORT_AVAILABLE_STATUSES:
        raise Http404(_("No export available for this order."))
    producer = get_object_or_404(
        Producer, id=producer_id, permanence=permanence
    )
    wb = generate_producer_xlsx(permanence=permanence, producer=producer, wb=None)
    if wb is None:
        raise Http404(_("No export available for this order."))
    # Acknowledgment trail: each successful download tells the
    # preparation team the producer took his order into account
    # (green dot in the offers in preparation screen) and feeds the
    # dashboard heatmap of the download moments.
    from repanier.models.producer_download import ProducerDownloadEvent

    ProducerDownloadEvent.objects.create(
        permanence=permanence, producer=producer
    )
    filename = "{}-{}-{}.xlsx".format(
        _("Order"), permanence, producer.short_profile_name
    )
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return FileResponse(
        buffer,
        as_attachment=True,
        filename=filename,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
