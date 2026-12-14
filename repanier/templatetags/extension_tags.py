"""The UI panel hook of the extension boundary.

``{% extension_panels "dashboard" %}`` renders the panels the
extensions contribute to a core screen slot (see
``repanier.extensions.panels``). A panel is either:

- a template name, rendered with the current context (the extension
  ships the template in its own app templates directory), or
- a ``callable(request, context)`` returning already-safe html.

A panel that raises is logged and skipped: a broken extension never
breaks the core screen.
"""
import logging

from django import template
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

from repanier import extensions

register = template.Library()

logger = logging.getLogger(__name__)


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
