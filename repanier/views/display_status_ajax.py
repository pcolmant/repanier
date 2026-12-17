import logging

from django.http import Http404
from django.http import HttpResponse
from django.views.decorators.http import require_GET

from repanier.models.permanence import Permanence

logger = logging.getLogger(__name__)


@require_GET
def display_status(request, permanence_id):
    if request.user.is_staff:
        permanence = Permanence.objects.filter(id=permanence_id).first()
        if permanence is None:
            logger.warning("display_status: permanence %s not found", permanence_id)
            raise Http404
        try:
            html = permanence.get_html_status_display(force_refresh=False)
        except Exception:
            logger.exception("display_status: failed for permanence %s (status=%s)", permanence_id, permanence.status)
            raise
        logger.debug(
            "display_status: permanence=%s status=%s need_refresh=%s",
            permanence_id,
            permanence.status,
            "id_get_status_" in html,
        )
        return HttpResponse(html)
    raise Http404
