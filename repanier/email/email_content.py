"""
Markdown email content rendering for Repanier Configuration *_v2 fields.

Decisions (fixed):
- All 6 configuration email fields are stored as Markdown (no html/markdown branch).
- mailto: links are normalized by stripping query strings (?subject=... etc.).
- Rendering pipeline:
  1) protect Django template tokens ({{ ... }}, {% ... %}) so Markdown doesn't break them
  2) convert Markdown to HTML
  3) restore protected tokens
  4) render with Django Template using the caller context

Assumption (explicit): Markdown converter.
Repanier does not currently expose a project-wide markdown converter.
We use the Python `markdown` package with the same conservative extensions as
repanier-md-html when available.
"""
from __future__ import annotations

import html
import re
from typing import Any, Mapping

from django.template import Context, Template
from django.utils.safestring import mark_safe

# Markdown renderer seam.
# Default backend: Python-Markdown ("markdown" package).
# To switch backend later, change only render_markdown() (keep signature/HTML output).
try:
    import markdown as _markdown
except Exception:  # pragma: no cover - dependency missing in runtime
    _markdown = None


def render_markdown(text: str) -> str:
    """Render Markdown to HTML (single seam)."""
    if _markdown is not None:
        return _markdown.markdown(
            text or "",
            extensions=["extra", "sane_lists", "nl2br"],
            output_format="html5",
        )

    # Minimal fallback: preserve paragraphs/line breaks and basic inline markdown.
    escaped = html.escape(text or "")
    blocks = []
    for raw in re.split(r"\n\s*\n", escaped):
        block = raw.strip()
        if not block:
            continue
        block = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", block)
        block = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", block)
        block = re.sub(r"`([^`]+?)`", r"<code>\1</code>", block)
        block = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', block)
        lines = block.split("\n")
        if all(re.match(r"^\s*[-*]\s+", ln) for ln in lines if ln.strip()):
            items = [re.sub(r"^\s*[-*]\s+", "", ln).strip() for ln in lines if ln.strip()]
            blocks.append("<ul>" + "".join(f"<li>{it}</li>" for it in items) + "</ul>")
        else:
            blocks.append("<p>" + "<br>\n".join(lines) + "</p>")
    return "".join(blocks)


# Backward-compatible alias.
MARKDOWN_RENDERER = render_markdown


DJANGO_TOKEN_RE = re.compile(r"(\{\{.*?\}\}|\{%.*?%\})", re.DOTALL)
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


def protect_django_tokens(text: str) -> tuple[str, dict[str, str]]:
    """Replace Django template tokens by inert placeholders before Markdown rendering."""
    replacements: dict[str, str] = {}
    if not text:
        return "", replacements

    def _repl(m: re.Match[str]) -> str:
        key = f"DJANGOTOKEN{len(replacements)}ENDTOKEN"
        replacements[key] = m.group(0)
        return key

    return DJANGO_TOKEN_RE.sub(_repl, text), replacements


def restore_django_tokens(text: str, replacements: Mapping[str, str]) -> str:
    result = text or ""
    for key, token in replacements.items():
        result = result.replace(key, token)
    # Also handle cases where markdown/escaping touched the placeholder oddly.
    for key, token in replacements.items():
        html_key = html.escape(key)
        if html_key != key:
            result = result.replace(html_key, token)
    return result


def normalize_markdown_source(source: str) -> str:
    """Normalize email markdown source for Repanier constraints."""
    if not source:
        return ""
    s = source.replace("\r\n", "\n").replace("\r", "\n")
    # Titles don't render well in email templates; keep text, drop heading markers.
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", s)
    return s


def compile_markdown_email_source(source: str) -> str:
    """Compile Markdown source (with protected Django tokens) to HTML template source."""
    source = normalize_markdown_source(normalize_mailto_links(source or ""))
    protected, replacements = protect_django_tokens(source)
    rendered = render_markdown(protected)
    return restore_django_tokens(rendered, replacements)


def render_config_email(source: str, context: Mapping[str, Any] | None = None) -> str:
    """
    Render a Configuration email field.

    The source is Markdown. It may contain Django template tokens/variables.
    We convert Markdown to HTML first (while protecting tokens), then render the
    Django template so existing variables/conditions still work.
    """
    template = Template(compile_markdown_email_source(source))
    return template.render(Context(dict(context or {})))


def render_config_html(source: str, context: Mapping[str, Any] | None = None) -> str:
    """Alias for non-email HTML contexts (e.g. how_to_register display)."""
    return render_config_email(source, context=context)
