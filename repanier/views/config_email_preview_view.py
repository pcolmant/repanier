from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.template import Context, Template
from django.utils import translation
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from repanier.email.email_content import normalize_mailto_links
from repanier.email.tags import (
    EMAIL_TAGS,
    TOLERATED_EMPTY_TAGS,
    canonical_name,
    canonicalize_source,
    tags_for,
    tags_in_source,
    variable_names,
)

# Safe sample context for preview (no DB side effects), canonical tag names
# only. Token-bearing links keep example.test URLs: no real token is leaked
# in a preview. Tags missing here fall back to their localized description
# (see _context_for).
SAMPLE_CONTEXT = {
    "name": "Dupont Marie",
    "basket_name": "Marie",
    "permanence": "Permanence du 01/01/2026",
    "permanence_link": mark_safe(
        '<a href="https://example.test/permanence/">Permanence du 01/01/2026</a>'
    ),
    "offer_description": "<p>Offre de test</p>",
    "offer_detail": "<ul><li>Ferme du Test, Produit A</li></ul>",
    "offer_recent_detail": "<ul><li>Ferme du Test, Nouveau produit</li></ul>",
    "offer_producer": "Ferme du Test",
    "closing_datetime": "mardi 20:00",
    "exports_link": mark_safe(
        '<a href="https://example.test/exports/">Accéder aux listes de préparation</a>'
    ),
    "reminder_link": mark_safe(
        '<a href="https://example.test/reminder/">Être rappelé avant la clôture</a>'
    ),
    "order_download_link": mark_safe(
        '<a href="https://example.test/bon-de-commande.xlsx">Télécharger le bon de commande (xlsx)</a>'
    ),
    "last_balance_link": mark_safe(
        '<a href="https://example.test/historique/">Historique du panier</a>'
    ),
    "order_amount": "25,00 €",
    "delivery_point": "Point de livraison du centre",
    "board_composition": "<p><strong>Équipe de permanence</strong></p>",
    "permanence_board_reminder": "<p>Vous êtes inscrit(e) à une tâche de permanence.</p>",
    "signature": mark_safe("<p>L'équipe Repanier</p>"),
    "order_empty": False,
    "duplicate": False,
}


def _preview_language(user):
    """Language of the connected staff member's customer, else default."""
    try:
        from repanier.models.customer import Customer

        customer = Customer.objects.filter(user=user).first()
        if customer is not None and customer.language:
            return customer.language
    except Exception:
        pass
    return settings.LANGUAGE_CODE


def _latest_context(user):
    """Best-effort real values from the latest permanence and the connected
    staff member's own customer. Anything that cannot be computed is left
    out: the tag then falls back to its localized description."""
    ctx = {}
    try:
        from repanier.models.permanence import Permanence

        permanence = Permanence.objects.order_by("-id").first()
        if permanence is not None:
            base_url = "https://{}".format(settings.ALLOWED_HOSTS[0])
            ctx["permanence"] = str(permanence)
            try:
                ctx["permanence_link"] = mark_safe(
                    '<a href="{}{}">{}</a>'.format(
                        base_url, permanence.get_order_url(), permanence
                    )
                )
            except Exception:
                pass
            try:
                from repanier.email.email_offer import _permanence_offer_context

                offer = _permanence_offer_context(permanence, base_url)
                ctx["offer_description"] = offer["offer_description"]
                ctx["offer_producer"] = offer["offer_producer"]
                ctx["offer_detail"] = offer["offer_detail"]
                ctx["closing_datetime"] = offer["closing_label"]
            except Exception:
                pass
            try:
                ctx["offer_recent_detail"] = mark_safe(permanence.get_new_products)
            except Exception:
                pass
            try:
                ctx["board_composition"] = permanence.get_html_board_composition()
            except Exception:
                pass
    except Exception:
        pass
    try:
        from repanier.models.customer import Customer

        customer = Customer.objects.filter(user=user).select_related("user").first()
        if customer is not None:
            ctx["name"] = customer.long_basket_name or str(customer)
            ctx["basket_name"] = customer.short_basket_name or str(customer)
    except Exception:
        pass
    try:
        from repanier.models.staff import Staff

        ctx["signature"] = Staff.get_or_create_order_responsible()["html_signature"]
    except Exception:
        pass
    return ctx


# Tags whose value is HTML: it must render as markup in the preview, not be
# escaped into visible "<p>...</p>" text. Plain-text tags (name, basket_name,
# permanence, order_amount, delivery_point, closing_datetime, ...) stay
# escaped on purpose.
HTML_TAG_VALUES = frozenset(
    {
        "permanence_link",
        "exports_link",
        "reminder_link",
        "order_download_link",
        "last_balance_link",
        "offer_description",
        "offer_detail",
        "offer_recent_detail",
        "board_composition",
        "permanence_board_reminder",
        "signature",
    }
)


def _context_for(mail_type, mode, user):
    ctx = dict(SAMPLE_CONTEXT)
    if mode == "latest":
        ctx.update(_latest_context(user))
    # Any registry tag without a value falls back to its localized
    # description ("what will replace this tag in the final mail").
    mail_types = [mail_type] if mail_type in EMAIL_TAGS else list(EMAIL_TAGS)
    for mt in mail_types:
        for tag in tags_for(mt):
            ctx.setdefault(tag.name, tag.description)
    for key in HTML_TAG_VALUES:
        value = ctx.get(key)
        if value is not None and not isinstance(value, SafeString):
            ctx[key] = mark_safe(value)
    return ctx


def _warnings_for(source, mail_type):
    """Warnings for tags that will render empty. Deprecated aliases are NOT
    reported: they are silently and permanently canonicalized."""
    if mail_type in EMAIL_TAGS:
        known = set(variable_names(mail_type))
    else:
        known = set()
        for mt in EMAIL_TAGS:
            known |= set(variable_names(mt))
    warnings = []
    for name in tags_in_source(source):
        if name in TOLERATED_EMPTY_TAGS:
            warnings.append(
                {
                    "tag": name,
                    "kind": "removed",
                    "message": _("{{ %(tag)s }}: removed variable, rendered empty.")
                    % {"tag": name},
                }
            )
        elif mail_type in EMAIL_TAGS and canonical_name(name, mail_type) is None and name not in known:
            warnings.append(
                {
                    "tag": name,
                    "kind": "unknown",
                    "message": _("{{ %(tag)s }}: unknown variable, rendered empty.")
                    % {"tag": name},
                }
            )
        elif not mail_type and name not in known and name not in TOLERATED_EMPTY_TAGS:
            warnings.append(
                {
                    "tag": name,
                    "kind": "unknown",
                    "message": _("{{ %(tag)s }}: unknown variable, rendered empty.")
                    % {"tag": name},
                }
            )
    return warnings


def _persist_canonical(mail_type):
    """Permanently rewrite deprecated aliases to their canonical tag in the
    stored configuration template (no user action needed)."""
    if mail_type not in EMAIL_TAGS:
        return
    from repanier.models.configuration import Configuration

    config = Configuration.objects.order_by("pk").first()
    if config is None:
        return
    stored = getattr(config, mail_type, "") or ""
    canonical = canonicalize_source(stored, mail_type)
    if canonical != stored:
        setattr(config, mail_type, canonical)
        config.save(update_fields=[mail_type])


@staff_member_required
@require_POST
def config_email_preview_view(request):
    raw = normalize_mailto_links(request.POST.get("body") or "")
    mode = (request.POST.get("context_mode") or "sample").strip().lower()
    mail_type = (request.POST.get("field") or "").strip()
    if mail_type not in EMAIL_TAGS:
        mail_type = ""
    try:
        language = _preview_language(request.user)
        with translation.override(language):
            warnings = _warnings_for(raw, mail_type)
            if mail_type:
                _persist_canonical(mail_type)
                body = canonicalize_source(raw, mail_type)
            else:
                body = raw
            context = _context_for(mail_type, mode, request.user)
            rendered = Template(body).render(Context(context))
        payload = {"ok": True, "html": rendered, "context_mode": mode, "warnings": warnings}
        if mail_type and body != raw:
            payload["canonical_body"] = body
        return JsonResponse(payload)
    except Exception as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
