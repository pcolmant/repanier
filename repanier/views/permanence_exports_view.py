import os

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _

from repanier.models.permanence import Permanence
from repanier.xlsx.export_file import (
    permanence_export_download_url,
    resolve_export_token,
)


@login_required
def permanence_exports_view(request, permanence_id):
    permanence = get_object_or_404(Permanence, id=permanence_id)
    has_export = bool(permanence.export_xlsx)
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
    if not permanence.export_xlsx:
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
