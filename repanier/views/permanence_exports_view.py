import os

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _

from repanier.models.customer import Customer
from repanier.models.permanence import Permanence
from repanier.models.permanenceboard import PermanenceBoard
from repanier.xlsx.export_file import (
    export_available,
    permanence_export_download_url,
    resolve_export_token,
)


def _member_has_task(request, permanence):
    """Same audience as the xlsx button in the task mails: members with a
    task on this permanence, plus the staff."""
    if request.user.is_staff:
        return True
    customer = Customer.objects.filter(user_id=request.user.id).only("id").first()
    if customer is None:
        return False
    return PermanenceBoard.objects.filter(
        permanence=permanence,
        customer_id=customer.id,
    ).exists()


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
    return render(
        request,
        "repanier/permanence_exports.html",
        {
            "permanence": permanence,
            "has_export": has_export,
            "download_url": (
                permanence_export_download_url(permanence) if has_export else ""
            ),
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
