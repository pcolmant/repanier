"""Generate the e-mail tag tables of the admin guides from the tag registry.

Single source of truth: ``repanier.email.tags.EMAIL_TAGS``. The management
command ``generate_email_tag_docs`` rewrites the marked block of each
``docs/admin-guide/<lang>.md`` with :func:`render_tag_docs` rendered in that
language. Tag NAMES stay English; descriptions are gettext msgids and are
translated per guide language.
"""

from django.utils.translation import gettext as _

from repanier.email.tags import (
    DEPRECATED_ALIASES,
    OFFER_CUSTOMER_MAIL,
    ORDER_CUSTOMER_MAIL,
    ORDER_PRODUCER_MAIL,
    ORDER_STAFF_MAIL,
    TOLERATED_EMPTY_TAGS,
    required_tags,
    tags_for,
)

BEGIN_MARKER = "<!-- email-tag-docs:begin -->"
END_MARKER = "<!-- email-tag-docs:end -->"

# Same order as the historical guide sections.
DOCS_ORDER = [
    OFFER_CUSTOMER_MAIL,
    ORDER_CUSTOMER_MAIL,
    ORDER_PRODUCER_MAIL,
    ORDER_STAFF_MAIL,
]


def _mail_title(mail_type):
    if mail_type == OFFER_CUSTOMER_MAIL:
        return _("Order opening mail")
    if mail_type == ORDER_CUSTOMER_MAIL:
        return _("Order / order cancellation mail to member")
    if mail_type == ORDER_PRODUCER_MAIL:
        return _("Mail to producer")
    return _("Mail to preparation team")


def render_tag_docs():
    """Markdown block for the marked section of a guide.

    Must be called inside ``translation.override(<lang>)`` so that the
    gettext msgids render in the guide language.
    """
    lines = []
    for mail_type in DOCS_ORDER:
        lines.append("#### {}".format(_mail_title(mail_type)))
        lines.append("")
        lines.append(
            "| {} | {} | {} |".format(_("Tag"), _("What it displays"), _("Usage example"))
        )
        lines.append("| --- | --- | --- |")
        for tag in tags_for(mail_type):
            description = str(tag.description)
            if tag.required:
                description += " — " + _("required: automatically re-inserted if missing")
            lines.append(
                "| `{{{{ {} }}}}` | {} | {} |".format(
                    tag.name, description, str(tag.example)
                )
            )
        required = required_tags(mail_type)
        if required:
            lines.append("")
            lines.append(
                "*{}: {}.*".format(
                    _("Required tags"),
                    ", ".join("`{{{{ {} }}}}`".format(t.name) for t in required),
                )
            )
        lines.append("")
    aliases = [
        "`{{{{ {} }}}}` → `{{{{ {} }}}}`".format(alias, target)
        for alias, target in DEPRECATED_ALIASES.items()
    ]
    if aliases:
        lines.append(
            "**{}**: {}. {}".format(
                _("Deprecated aliases"),
                ", ".join(aliases),
                _("still work and are rewritten to the canonical tag at send time"),
            )
        )
        lines.append("")
    if TOLERATED_EMPTY_TAGS:
        lines.append(
            "**{}**: {}. {}".format(
                _("Removed tags"),
                ", ".join("`{{{{ {} }}}}`".format(t) for t in sorted(TOLERATED_EMPTY_TAGS)),
                _("still accepted in existing templates but rendered empty; a warning is shown in the admin preview"),
            )
        )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def replace_marked_block(content, block):
    """Replace the text between BEGIN_MARKER and END_MARKER in a guide."""
    begin = content.find(BEGIN_MARKER)
    end = content.find(END_MARKER)
    if begin == -1 or end == -1 or end < begin:
        raise ValueError("email-tag-docs markers not found or misordered")
    return (
        content[: begin + len(BEGIN_MARKER)]
        + "\n"
        + block.rstrip("\n")
        + "\n"
        + content[end:]
    )


def extract_marked_block(content):
    begin = content.find(BEGIN_MARKER)
    end = content.find(END_MARKER)
    if begin == -1 or end == -1 or end < begin:
        raise ValueError("email-tag-docs markers not found or misordered")
    return content[begin + len(BEGIN_MARKER) : end].strip("\n") + "\n"
