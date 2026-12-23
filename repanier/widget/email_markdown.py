import json

from django.forms import Textarea
from django.urls import NoReverseMatch, reverse


EMAIL_FIELD_VARIABLES = {
    "offer_customer_mail_v2": [
        "permanence_link",
        "offer_description",
        "offer_detail",
        "offer_recent_detail",
        "offer_producer",
        "signature",
    ],
    "order_customer_mail_v2": [
        "name",
        "long_basket_name",
        "short_basket_name",
        "permanence_link",
        "last_balance",
        "order_amount",
        "on_hold_movement",
        "payment_needed",
        "signature",
    ],
    "order_staff_mail_v2": [
        "permanence_link",
        "board_composition",
        "board_composition_and_description",
        "signature",
    ],
    "order_producer_mail_v2": [
        "name",
        "long_profile_name",
        "permanence_link",
        "signature",
    ],
}


class EmailMarkdownWidget(Textarea):
    class Media:
        css = {"all": ("repanier/css/email_markdown_admin.css",)}
        js = ("repanier/js/email_markdown_admin.js",)

    def __init__(self, *args, field_name="", **kwargs):
        attrs = kwargs.setdefault("attrs", {})
        attrs.setdefault("class", "vLargeTextField repanier-email-md")
        attrs.setdefault("rows", 18)
        attrs.setdefault("spellcheck", "false")
        self.field_name = field_name
        super().__init__(*args, **kwargs)

    def get_context(self, name, value, attrs):
        attrs = dict(attrs or {})
        try:
            preview_url = reverse("repanier:config_email_preview")
        except NoReverseMatch:
            preview_url = ""
        attrs["data-preview-url"] = preview_url
        attrs["data-field-name"] = self.field_name or name
        attrs["data-variables"] = json.dumps(EMAIL_FIELD_VARIABLES.get(self.field_name or name, []), ensure_ascii=False)
        context = super().get_context(name, value, attrs)
        return context
