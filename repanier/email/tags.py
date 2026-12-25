"""Single source of truth for the e-mail template tags (``{{ ... }}``).

Tag NAMES are always English snake_case and are never translated; only the
rendered VALUES are localized per recipient (``translation.override`` at
send time; staff language for the admin preview).

This registry feeds, from one place:
- the send-time contexts (email_offer / email_order),
- the admin preview (sample and "latest permanence" modes),
- the admin widget variable list (``data-variables``),
- the admin guides (docs/admin-guide/*.md, via generate_email_tag_docs).

Tag classification:
- ``required=True``: structural tags (download buttons, reminder block,
  signature). If a configured template lacks one, it is re-inserted at its
  ``ensure`` position by :func:`ensure_required_placeholders`, so a template
  can never break the mail. The admin widget marks them as non-removable.
- ``deprecated_alias_of``: old names kept working, mapped to the canonical
  tag (e.g. ``long_basket_name`` -> ``name``).
- :data:`TOLERATED_EMPTY_TAGS`: removed tags still accepted in existing
  configs; they render as an empty string and produce a warning in the
  preview. Never add new tags here.
"""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

import re

OFFER_CUSTOMER_MAIL = "offer_customer_mail_v2"
ORDER_CUSTOMER_MAIL = "order_customer_mail_v2"
ORDER_STAFF_MAIL = "order_staff_mail_v2"
ORDER_PRODUCER_MAIL = "order_producer_mail_v2"

ENSURE_PREPEND = "prepend"
ENSURE_BEFORE_SIGNATURE = "before_signature"
ENSURE_APPEND = "append"


@dataclass(frozen=True, slots=True)
class EmailTag:
    name: str  # English, stable, never translated
    description: str  # gettext_lazy; guides + preview fallback
    example: str = ""  # gettext_lazy; usage example shown in the guides
    required: bool = False
    ensure: str = ENSURE_BEFORE_SIGNATURE  # only meaningful when required=True
    deprecated_alias_of: str = ""  # canonical tag name this one is an alias of


EMAIL_TAGS = {
    OFFER_CUSTOMER_MAIL: [
        EmailTag("permanence_link", _("Clickable link to the permanence / order."), _("\"Orders for {{ permanence_link }} are open.\"")),
        EmailTag("offer_description", _("Offer description/message of the permanence."), _("Display a special message: \"Attention, distribution postponed.\"")),
        EmailTag("offer_detail", _("Detail of offered products."), _("Add the product list under the opening message.")),
        EmailTag("offer_recent_detail", _("New products or recent items."), _("\"New: {{ offer_recent_detail }}\".")),
        EmailTag("offer_producer", _("List of producers present in the offer."), _("\"This week: {{ offer_producer }}.\"")),
        EmailTag("closing_datetime", _("Automatic closing date and time, if configured."), _("\"Order before {{ closing_datetime }}.\"")),
        EmailTag("exports_link", _("Button to access the preparation lists (xlsx)."), _("Access the preparation lists: {{ exports_link }}."), required=True, ensure=ENSURE_BEFORE_SIGNATURE),
        EmailTag("reminder_link", _("Link to activate a reminder, if reminder feature is active."), _("\"Need a reminder? {{ reminder_link }}\"."), required=True, ensure=ENSURE_BEFORE_SIGNATURE),
        EmailTag("permanence_board_reminder", _("Reminder of tasks/permanences the member is registered for."), _("Automatically display \"You are registered for reception\"."), required=True, ensure=ENSURE_PREPEND),
        EmailTag("signature", _("Configured team/coordinator signature."), _("End the mail with {{ signature }}."), required=True, ensure=ENSURE_APPEND),
    ],
    ORDER_CUSTOMER_MAIL: [
        EmailTag("name", _("Member name / long basket name."), _("\"Hello {{ name }},\"")),
        EmailTag("basket_name", _("Short basket name."), _("\"Your basket {{ basket_name }} is recorded.\"")),
        EmailTag("permanence_link", _("Link to the concerned permanence."), _("\"Your order for {{ permanence_link }}.\"")),
        EmailTag("last_balance_link", _("Link to member history/balance."), _("\"See detail: {{ last_balance_link }}.\"")),
        EmailTag("order_amount", _("Order amount."), _("\"Order amount: {{ order_amount }}.\"")),
        EmailTag("delivery_point", _("Delivery point, if used."), _("\"Pickup: {{ delivery_point }}.\"")),
        EmailTag("signature", _("Team signature."), _("End the mail with {{ signature }}."), required=True, ensure=ENSURE_APPEND),
    ],
    ORDER_PRODUCER_MAIL: [
        EmailTag("name", _("Producer name."), _("\"Hello {{ name }},\"")),
        EmailTag("permanence", _("Permanence name."), _("\"For {{ permanence }}...\"")),
        EmailTag("permanence_link", _("Clickable link to the permanence."), _("\"Order for {{ permanence_link }}.\"")),
        EmailTag("order_empty", _("True if no order was placed for this producer."), _("Condition: show \"No order this week\" if empty.")),
        EmailTag("duplicate", _("True if the order is provided in duplicate (two copies)."), _("Condition: warn that a duplicate is attached.")),
        EmailTag("order_download_link", _("Button to download the producer's order sheet (xlsx)."), _("Download your order sheet: {{ order_download_link }}."), required=True, ensure=ENSURE_PREPEND),
        EmailTag("signature", _("Team signature."), _("End the mail with {{ signature }}."), required=True, ensure=ENSURE_APPEND),
    ],
    ORDER_STAFF_MAIL: [
        EmailTag("permanence_link", _("Link to the concerned permanence."), _("\"Preparation for {{ permanence_link }}.\"")),
        EmailTag("board_composition", _("Composition of the registered team."), _("\"Team: {{ board_composition }}.\"")),
        EmailTag("permanence_board_reminder", _("Reminder of tasks/permanences the member is registered for."), _("Automatically display \"You are registered for reception\"."), required=True, ensure=ENSURE_PREPEND),
        EmailTag("signature", _("Team signature."), _("End the mail with {{ signature }}."), required=True, ensure=ENSURE_APPEND),
    ],
}

# Old tag names kept working (mapped to the canonical tag), shown as
# deprecated in the admin widget. Rendering is identical.
DEPRECATED_ALIASES = {
    "long_basket_name": "name",
    "short_basket_name": "basket_name",
    "board_composition_and_description": "board_composition",
    "long_profile_name": "name",
}

# Removed tags still accepted in existing configs: they render as an empty
# string and are reported as warnings in the preview. Do not add new ones.
# (last_balance / on_hold_movement / payment_needed were only ever filled
# in admin previews; at send time the order mail goes to the group with
# those tags empty.)
TOLERATED_EMPTY_TAGS = frozenset(
    {
        "last_balance",
        "on_hold_movement",
        "payment_needed",
    }
)

_TAG_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def tags_for(mail_type):
    """Canonical tags of a mail type, in documentation order."""
    return list(EMAIL_TAGS[mail_type])


def variable_names(mail_type):
    """All usable variable names for a mail type, canonical names first,
    then deprecated aliases (kept for existing configs)."""
    names = [t.name for t in tags_for(mail_type)]
    names += [a for a, target in DEPRECATED_ALIASES.items() if target in names]
    return names


def required_tags(mail_type):
    return [t for t in tags_for(mail_type) if t.required]


def tags_in_source(source):
    """Variable names actually used in a template source (may include
    deprecated aliases and tolerated-empty tags)."""
    return _TAG_RE.findall(source or "")


def unknown_tags(source, mail_type):
    """Tags used in the source but not in the registry and not deprecated /
    tolerated: candidates for a warning in the preview."""
    known = set(variable_names(mail_type)) | set(TOLERATED_EMPTY_TAGS)
    return sorted({n for n in tags_in_source(source) if n not in known})


def _has_placeholder(source, name):
    return re.search(r"\{\{\s*%s\s*\}\}" % re.escape(name), source or "") is not None


def ensure_required_placeholders(source, mail_type):
    """Re-insert required tags missing from a configured template, at their
    documented position, so the rendered mail can never lose a structural
    element (download button, reminder block, signature)."""
    for tag in required_tags(mail_type):
        if _has_placeholder(source, tag.name):
            continue
        placeholder = "{{ %s }}" % tag.name
        if tag.ensure == ENSURE_PREPEND:
            source = placeholder + "\n" + (source or "")
        elif tag.ensure == ENSURE_BEFORE_SIGNATURE and _has_placeholder(source, "signature"):
            source = re.sub(
                r"\{\{\s*signature\s*\}\}", placeholder + "\n{{ signature }}", source, count=1
            )
        else:  # ENSURE_APPEND
            source = (source or "") + "\n" + placeholder
    return source


def canonical_name(name, mail_type):
    """Map a (possibly deprecated) tag name to its canonical name for the
    given mail type, or None if unknown."""
    if name in {t.name for t in tags_for(mail_type)}:
        return name
    target = DEPRECATED_ALIASES.get(name)
    if target in {t.name for t in tags_for(mail_type)}:
        return target
    return None


def canonicalize_source(source, mail_type):
    """Rewrite deprecated alias placeholders to their canonical tag, so context
    builders only need to provide canonical names."""
    def repl(match):
        name = match.group(1)
        canon = canonical_name(name, mail_type)
        return "{{ %s }}" % (canon if canon else name)

    return _TAG_RE.sub(repl, source or "")
