from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.template import Context, Template
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from repanier.email.email_content import normalize_mailto_links

# Safe sample context for preview (no DB side effects).
# Aligned with permanence_in_preparation open_order/close_order admin previews.
SAMPLE_CONTEXT = {
    "name": "Dupont Marie",
    "long_basket_name": "Dupont Marie",
    "short_basket_name": "Marie",
    "basket_name": "Marie",
    "long_profile_name": "Ferme du Test",
    "offer_description": "<p>Offre de test</p>",
    "offer_detail": "<ul><li>Ferme du Test, Produit A</li></ul>",
    "offer_recent_detail": "<ul><li>Ferme du Test, Nouveau produit</li></ul>",
    "offer_producer": "Ferme du Test",
    "permanence": "Permanence du 01/01/2026",
    "permanence_link": mark_safe('<a href="https://example.test/permanence/">Permanence du 01/01/2026</a>'),
    "reminder_link": mark_safe('<a href="https://example.test/reminder/">Rappel</a>'),
    "signature": mark_safe("<p>L'équipe Repanier</p>"),
    "board_composition": "<p><strong>Équipe</strong></p>",
    "board_composition_and_description": "<p><strong>Équipe</strong></p>",
    "last_balance": mark_safe('<a href="#">Le solde de votre compte au 01/01/2026 est de 12,50 €.</a>'),
    "order_amount": "25,00",
    "on_hold_movement": "0,00",
    "payment_needed": "12,50",
    "delivery_point": "POINT DE LIVRAISON",
    "order_empty": False,
    "duplicate": False,
}


def _build_real_context():
    """Best-effort real context from latest permanence (read-only)."""
    ctx = dict(SAMPLE_CONTEXT)
    try:
        from repanier.models.permanence import Permanence
        p = Permanence.objects.order_by("-id").first()
        if not p:
            return ctx
        ctx["permanence"] = str(p)
        try:
            ctx["permanence_link"] = mark_safe(f'<a href="{p.get_order_url()}">{p}</a>')
        except Exception:
            pass
        try:
            ctx["board_composition"] = p.get_html_board_composition() or ctx["board_composition"]
            ctx["board_composition_and_description"] = ctx["board_composition"]
        except Exception:
            pass
    except Exception:
        pass
    return ctx


@staff_member_required
@require_POST
def config_email_preview_view(request):
    source = request.POST.get("body") or ""
    mode = (request.POST.get("context_mode") or "sample").strip().lower()
    try:
        source = normalize_mailto_links(source)
        context = _build_real_context() if mode == "latest" else SAMPLE_CONTEXT
        rendered = Template(source).render(Context(context))
    except Exception as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    return JsonResponse({"ok": True, "html": rendered, "context_mode": mode})
