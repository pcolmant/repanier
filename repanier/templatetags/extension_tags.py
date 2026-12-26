"""The UI hooks of the extension boundary.

``{% extension_cards "category" %}`` renders the cards the extensions
contribute to a category of the closed taxonomy (see
``repanier.extensions.cards``) without any section wrapper: the
``feature`` cards full width, then the ``memo`` cards in a grid. The
dashboard places it inside the core section matching the category;
an empty category renders nothing at all (no empty container).

``{% extension_card_section "category" %}`` adds the section heading
and wrapper around ``{% extension_cards %}``: it is used where the
core screen has no matching section of its own (the reports screen).

A card that raises is logged and skipped: a broken extension never
breaks the core screen.

``{% extension_panels "slot" %}`` is the per-task-card hook only
(``"task_item"``, rendered by ``repanier/display_task.html``).
"""
import logging

from django import template
from django.template.loader import render_to_string
from django.utils.html import escape
from django.utils.safestring import mark_safe
from django.utils.translation import gettext

from repanier import extensions

register = template.Library()

logger = logging.getLogger(__name__)

CATEGORY_TITLES = {
    "alerts": lambda: gettext("Priority alerts"),
    "catalog": lambda: gettext("Catalog & offer"),
    "preparation": lambda: gettext("Orders & preparation"),
    "finance": lambda: gettext("Finance & invoicing"),
    "analysis": lambda: gettext("Analysis & audit"),
    "members": lambda: gettext("Group members"),
    "group": lambda: gettext("Group dynamics"),
}


def _render_card(card, request, context):
    """The safe html of a card: its renderer is a template name (rendered
    with the current context) or a callable(request, context)."""
    if callable(card.renderer):
        return card.renderer(request, context)
    return render_to_string(card.renderer, context.flatten())


def _card_frame(screen):
    """The frame the core puts around every extension card, identical to
    the frame of its own cards on that screen: on the dashboard a
    ``dashboard-card`` with a neutral colored line (``level-info``), on
    the reports screen an ``ae-panel``. The extension only provides the
    inner content."""
    if screen == extensions.SCREEN_REPORTS:
        return '<div class="ae-panel">', "</div>"
    return '<div class="dashboard-card level-info">', "</div>"


def _card_allowed(card, request):
    """The card's permission hook: no permission declared means the
    card is for every viewer of the screen; a declared permission
    that refuses - or raises - hides the card entirely (fail closed)."""
    permission = card.permission
    if permission is None:
        return True
    try:
        return bool(permission(request))
    except Exception:
        logger.exception(
            "The permission hook of the repanier card %r failed, the card is skipped",
            card.id,
        )
        return False


def _allowed_cards(cards, request):
    """The cards of a category the current request may see: a card
    whose permission hook refuses - or raises - is dropped here, so a
    fully refused category renders nothing at all (no empty marker)."""
    return [card for card in cards if _card_allowed(card, request)]


def _render_cards(cards, request, context, screen, category, grid_class):
    """The html of the cards of one category on one screen: the
    ``feature`` cards full width, then the ``memo`` cards in a grid,
    each wrapped in the core frame of the screen, inside a marker div
    so the screen/category stay identifiable in the served page."""
    features = [card for card in cards if card.kind == extensions.CARD_KIND_FEATURE]
    memos = [card for card in cards if card.kind == extensions.CARD_KIND_MEMO]
    frame_open, frame_close = _card_frame(screen)
    parts = [
        '<div class="extension-cards" data-card-screen="%s" data-card-category="%s">'
        % (escape(screen), escape(category))
    ]
    for card in features:
        try:
            parts.append(frame_open + str(_render_card(card, request, context)) + frame_close)
        except Exception:
            logger.exception(
                "The repanier card %r of the category %s failed to render",
                card.id,
                category,
            )
    if memos:
        parts.append('<div class="%s">' % escape(grid_class))
        for card in memos:
            try:
                parts.append(frame_open + str(_render_card(card, request, context)) + frame_close)
            except Exception:
                logger.exception(
                    "The repanier card %r of the category %s failed to render",
                    card.id,
                    category,
                )
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


@register.simple_tag(takes_context=True)
def extension_cards(context, category, screen=extensions.SCREEN_DASHBOARD, grid_class="dashboard-grid"):
    """The cards of a category on a screen, without any section wrapper:
    meant to be placed inside the matching core section. Returns an
    empty string when no valid card is contributed, so no empty
    container is ever rendered."""
    cards = _allowed_cards(extensions.cards(screen, category), context.get("request"))
    if not cards:
        return ""
    return mark_safe(
        _render_cards(cards, context.get("request"), context, screen, category, grid_class)
    )


@register.simple_tag(takes_context=True)
def extension_card_section(
    context,
    category,
    screen=extensions.SCREEN_DASHBOARD,
    wrapper_class="dashboard-section",
    grid_class="dashboard-grid",
):
    """One standalone section of extension cards: heading + the cards.
    Used where the core screen has no matching section of its own (the
    reports screen groups its extension cards by category with this
    tag). Returns an empty string when no valid card is contributed."""
    cards = _allowed_cards(extensions.cards(screen, category), context.get("request"))
    if not cards:
        return ""
    title = CATEGORY_TITLES.get(category, lambda: category)()
    parts = [
        '<div class="%s" data-card-category="%s" data-card-screen="%s">'
        % (escape(wrapper_class), escape(category), escape(screen)),
        "<h2>%s</h2>" % escape(title),
        _render_cards(cards, context.get("request"), context, screen, category, grid_class),
        "</div>",
    ]
    return mark_safe("".join(parts))


@register.simple_tag(takes_context=True)
def extension_panels(context, slot):
    html = []
    for panel in extensions.panels(slot):
        try:
            if callable(panel):
                html.append(panel(context.get("request"), context))
            else:
                html.append(render_to_string(panel, context.flatten()))
        except Exception:
            logger.exception(
                "The repanier panel %r of the slot %s failed to render",
                panel,
                slot,
            )
    return mark_safe("".join(str(fragment) for fragment in html))
