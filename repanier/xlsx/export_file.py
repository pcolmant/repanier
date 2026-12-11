import os

from django.conf import settings
from django.core import signing
from django.urls import reverse

from repanier.const import SaleStatus

EXPORT_TOKEN_SALT = "repanier-permanence-export"
EXPORT_TOKEN_MAX_AGE = 30 * 24 * 3600  # 30 days, in seconds
EXPORT_DIR = "exports"
# The order list is generated once at closing time: it stays downloadable
# while the permanence lives its post-closing life, and disappears as soon
# as the orders reopen (reopened permanences must not serve a stale list).
EXPORT_AVAILABLE_STATUSES = (
    SaleStatus.SEND,
    SaleStatus.WAIT_FOR_INVOICED,
    SaleStatus.INVOICED,
    SaleStatus.ARCHIVED,
)


def export_available(permanence):
    return bool(permanence.export_xlsx) and (
        permanence.status in EXPORT_AVAILABLE_STATUSES
    )


def export_storage_dir(permanence_id):
    return os.path.join(settings.MEDIA_ROOT, EXPORT_DIR, str(permanence_id))


def sanitize_filename(filename):
    """File names embed the permanence name, which may carry slashes
    (a date like 12/12/2026) or other characters a filesystem refuses:
    turn them into dashes."""
    forbidden = '\\/:*?"<>|'
    return "".join("-" if ch in forbidden else ch for ch in filename)


def save_permanence_export(permanence, wb, filename):
    """Persist the order xlsx once at closing time. Returns the stored path
    relative to MEDIA_ROOT (what Permanence.export_xlsx keeps)."""
    from django.utils import timezone

    directory = export_storage_dir(permanence.id)
    os.makedirs(directory, exist_ok=True)
    filename = sanitize_filename(filename)
    path = os.path.join(directory, filename)
    wb.save(path)
    relative = os.path.join(EXPORT_DIR, str(permanence.id), filename)
    permanence.export_xlsx = relative
    permanence.export_generated_on = timezone.now()
    permanence.save(update_fields=["export_xlsx", "export_generated_on"])
    return relative


def make_export_token(permanence):
    signer = signing.TimestampSigner(salt=EXPORT_TOKEN_SALT)
    return signer.sign(str(permanence.id))


def resolve_export_token(token):
    """Return the permanence id carried by a valid, non-expired token."""
    signer = signing.TimestampSigner(salt=EXPORT_TOKEN_SALT)
    try:
        raw = signer.unsign(token, max_age=EXPORT_TOKEN_MAX_AGE)
        return int(raw)
    except (signing.BadSignature, signing.SignatureExpired, ValueError):
        return None


# Signed, login-free download of a producer order workbook, used by the
# manual-resend workflow when the mail provider throttles: the producer
# (or the responsible preparing the mail) downloads his own order sheet.
PRODUCER_ORDER_TOKEN_SALT = "repanier-producer-order"
PRODUCER_ORDER_TOKEN_MAX_AGE = EXPORT_TOKEN_MAX_AGE


def make_producer_order_token(permanence_id, producer_id):
    signer = signing.TimestampSigner(salt=PRODUCER_ORDER_TOKEN_SALT)
    return signer.sign("{}:{}".format(permanence_id, producer_id))


def resolve_producer_order_token(token):
    """Return (permanence_id, producer_id) carried by a valid token."""
    signer = signing.TimestampSigner(salt=PRODUCER_ORDER_TOKEN_SALT)
    try:
        raw = signer.unsign(token, max_age=PRODUCER_ORDER_TOKEN_MAX_AGE)
        permanence_id, producer_id = raw.split(":")
        return int(permanence_id), int(producer_id)
    except (signing.BadSignature, signing.SignatureExpired, ValueError):
        return None


def producer_order_download_url(permanence_id, producer_id):
    return reverse(
        "repanier:producer_order_download",
        args=(
            permanence_id,
            producer_id,
            make_producer_order_token(permanence_id, producer_id),
        ),
    )


def permanence_exports_url(permanence):
    return reverse("repanier:permanence_exports", args=(permanence.id,))


def permanence_export_download_url(permanence):
    return reverse(
        "repanier:permanence_export_download",
        args=(permanence.id, make_export_token(permanence)),
    )


def html_button(url, label, tone="primary"):
    from django.utils.html import format_html
    from django.utils.safestring import mark_safe

    if tone == "primary":
        background_color, text_color = "#0d6efd", "#ffffff"
    else:
        # Tonalités ambrées du bloc « tâche » (fond #fff3cd, bordure #ffc107)
        background_color, text_color = "#ffc107", "#664d03"
    return mark_safe(
        format_html(
            '<a href="{}" style="display: inline-block; padding: 9px 16px; '
            "background-color: {bg}; color: {fg}; text-decoration: none; "
            'border-radius: 4px; font-weight: bold;">{}</a>',
            url,
            label,
            bg=background_color,
            fg=text_color,
        )
    )


def exports_link_html(permanence, base_url, label, tone="amber"):
    return html_button(
        "{}{}".format(base_url, permanence_exports_url(permanence)),
        label,
        tone=tone,
    )


def producer_order_button_html(permanence, producer, base_url, label):
    """The signed, login-free button of the producer closing mail: it
    replaces the xlsx attachment. The workbook is regenerated on the
    fly by the download view (30-day token)."""
    return html_button(
        "{}{}".format(
            base_url,
            producer_order_download_url(permanence.id, producer.id),
        ),
        label,
        tone="primary",
    )
