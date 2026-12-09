from urllib.parse import quote

from django.conf import settings
from django.contrib import admin
from django.urls import reverse
from django.utils import translation
from django.utils.html import format_html
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from repanier.const import SaleStatus
from repanier.models.emaillog import EmailLog
from repanier.xlsx.export_file import make_producer_order_token


class PermanenceMailFilter(admin.RelatedFieldListFilter):
    """Limit the permanence facet to the mail workflow window: orders
    opened, being closed, or closed. The full history would make the
    facet slow to build and unreadable."""

    def field_choices(self, field, request, model_admin):
        return field.get_choices(
            include_blank=False,
            limit_choices_to={
                "status__in": (
                    SaleStatus.OPENED,
                    SaleStatus.WAIT_FOR_CLOSED,
                    SaleStatus.CLOSED,
                    SaleStatus.WAIT_FOR_SEND,
                    SaleStatus.SEND,
                )
            },
        )


def _manual_resend_mailto(email_log):
    """Build the mailto: link of the manual-resend workflow: when the mail
    provider throttles, the responsible sends the producer his order sheet
    from his own mailbox. mailto: cannot carry attachments (RFC 6068), so
    the body holds the signed, login-free download link instead (30 days).
    """
    from repanier.models.staff import Staff
    from repanier.xlsx.export_file import producer_order_download_url

    permanence = email_log.permanence
    producer = email_log.producer
    # Speak the producer's language, like the closing mail does.
    with translation.override(producer.language):
        subject = "{} - {} - {}".format(
            settings.REPANIER_SETTINGS_GROUP_NAME,
            permanence,
            _("Your order sheet (sent ahead of time)"),
        )
        download_link = "{}{}".format(
            f"https://{settings.ALLOWED_HOSTS[0]}",
            producer_order_download_url(permanence.id, producer.id),
        )
        body = _(
            "Hello {long_profile_name},\n"
            "\n"
            "The group {group_name} is sending you this message ahead of time: "
            "due to a temporary limitation of our mail delivery service, the "
            "message containing your order sheet may not reach you in time. "
            "It is kept but delivered with an unpredictable delay, sometimes "
            "several days.\n"
            "\n"
            "So that you can prepare the market day without waiting, we are "
            "sending it to you now via the responsible's mailbox.\n"
            "\n"
            "Your order sheet for {permanence} is available here:\n"
            "{download_link}\n"
            "\n"
            "This link is valid for 30 days. If you later receive the original, "
            "identical message, you can simply ignore it: only this document "
            "counts.\n"
            "\n"
            "If you have any questions, reply to this mail or contact your "
            "usual contacts:\n"
            "\n"
            "{signature}\n"
            "\n"
            "Thank you for your cooperation!"
        ).format(
            long_profile_name=producer.long_profile_name
            if producer.long_profile_name is not None
            else producer.short_profile_name,
            group_name=settings.REPANIER_SETTINGS_GROUP_NAME,
            permanence=permanence,
            download_link=download_link,
            signature=Staff.get_or_create_order_responsible()["signature"],
        )
    return "mailto:{}?subject={}&body={}".format(
        email_log.recipient_email, quote(subject), quote(body)
    )


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = (
        "recipient_email",
        "recipient",
        "permanence",
        "nature",
        "status",
        "updated_at",
        "manual_resend",
    )
    list_filter = (
        "nature",
        "status",
        ("producer", admin.EmptyFieldListFilter),
        ("permanence", PermanenceMailFilter),
    )
    search_fields = (
        "recipient_email",
        "customer__short_basket_name",
        "customer__user__email",
        "producer__short_profile_name",
    )
    readonly_fields = (
        "customer",
        "producer",
        "recipient_email",
        "permanence",
        "nature",
        "status",
        "reason",
        "updated_at",
    )
    date_hierarchy = "updated_at"
    ordering = ("-updated_at",)

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("customer", "producer", "permanence")
        )

    @admin.display(
        description=gettext_lazy("Recipient"),
    )
    def recipient(self, obj):
        # The mail is either addressed to a member or to a producer,
        # never to both: one merged column instead of two half-empty
        # ones.
        if obj.customer_id is not None:
            return obj.customer.short_basket_name
        if obj.producer_id is not None:
            return obj.producer.short_profile_name
        return "-"

    @admin.display(
        description=gettext_lazy("Manual resend"),
    )
    def manual_resend(self, obj):
        if obj.producer_id is None or obj.permanence_id is None:
            return "-"
        download_url = "{}{}".format(
            f"https://{settings.ALLOWED_HOSTS[0]}",
            reverse(
                "repanier:producer_order_download",
                args=(
                    obj.permanence_id,
                    obj.producer_id,
                    make_producer_order_token(obj.permanence_id, obj.producer_id),
                ),
            ),
        )
        # Same icon buttons as the permanence rows; the tooltips stay
        # terse (at most three words).
        return format_html(
            '<div class="repanier-button-row">'
            '<a class="repanier-a-tooltip repanier-a-info" href="{}" '
            'data-repanier-tooltip="{}"><i class="fas fa-envelope"></i></a> '
            '<a class="repanier-a-tooltip repanier-a-info" href="{}" '
            'target="_blank" data-repanier-tooltip="{}">'
            '<i class="fas fa-download"></i></a>'
            "</div>",
            _manual_resend_mailto(obj),
            gettext_lazy("Open my mailbox"),
            download_url,
            gettext_lazy("Download the xlsx"),
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
