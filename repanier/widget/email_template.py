import json

from django.forms import Textarea
from django.urls import NoReverseMatch, reverse

from repanier.email.tags import EMAIL_TAGS, required_tags, variable_names


def variables_for(field):
    """Insertable variable names for an e-mail field, from the tag registry
    (canonical names first, then deprecated aliases)."""
    return variable_names(field) if field in EMAIL_TAGS else []


def required_variables_for(field):
    """Required tags of an e-mail field: the widget marks them as
    non-removable (they are re-inserted automatically at send time)."""
    return [t.name for t in required_tags(field)] if field in EMAIL_TAGS else []


class EmailTemplateWidget(Textarea):
    class Media:
        css = {"all": ("repanier/css/email_template_admin.css",)}
        js = ("repanier/js/email_template_admin.js",)

    def __init__(self, *args, field_name="", **kwargs):
        attrs = kwargs.setdefault("attrs", {})
        attrs.setdefault("class", "vLargeTextField repanier-email-tpl")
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
        field = self.field_name or name
        attrs["data-field-name"] = field
        attrs["data-variables"] = json.dumps(variables_for(field), ensure_ascii=False)
        attrs["data-required-variables"] = json.dumps(
            required_variables_for(field), ensure_ascii=False
        )
        context = super().get_context(name, value, attrs)
        return context
