"""
Email content helpers for Repanier Configuration *_v2 fields.

Decision (2026-12-24, Patrick): configuration e-mails are stored and sent
as HTML Django templates directly (``Template(config.xxx_v2)`` at send time,
see repanier/email/email_offer.py and email_order.py) — no Markdown conversion
in the mail path anymore. This module only keeps the mailto: normalization
shared by Configuration.clean(), the config e-mail preview view and the
one-shot migration command.
"""
from __future__ import annotations

import re

MAILTO_HREF_RE = re.compile(r'(?P<prefix>href\s*=\s*["\'])(?P<href>mailto:[^"\']+)(?P<suffix>["\'])', re.IGNORECASE)
MAILTO_PLAIN_RE = re.compile(r"(?P<href>mailto:[^\s<>'\"]+)", re.IGNORECASE)


def _normalize_mailto_href(href: str) -> str:
    # Keep only scheme + address; drop ?subject=...&body=...
    value = (href or "").strip()
    if not value.lower().startswith("mailto:"):
        return value
    address = value[7:].split("?", 1)[0].split("&", 1)[0].strip()
    return "mailto:" + address


def normalize_mailto_links(text: str) -> str:
    """Remove query strings from mailto: links (HTML attributes and plain text)."""
    if not text:
        return ""

    def _attr_repl(m: re.Match[str]) -> str:
        return m.group("prefix") + _normalize_mailto_href(m.group("href")) + m.group("suffix")

    value = MAILTO_HREF_RE.sub(_attr_repl, text)
    # Plain mailto:... (not inside href quotes)
    value = MAILTO_PLAIN_RE.sub(lambda m: _normalize_mailto_href(m.group("href")), value)
    return value
