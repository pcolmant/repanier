import json

from django.forms import Textarea
from django.urls import NoReverseMatch, reverse


class SimpleHTMLWidget(Textarea):
    class Media:
        css = {"all": ("repanier/css/simple_html_admin.css",)}
        js = ("repanier/js/simple_html_admin.js",)

    def __init__(self, *args, field_name="", variables=None, required_variables=None, preview_url_name=None, **kwargs):
        attrs = kwargs.setdefault("attrs", {})
        attrs.setdefault("class", "vLargeTextField repanier-simple-html")
        attrs.setdefault("rows", 18)
        self.field_name = field_name
        self.variables = list(variables or [])
        self.required_variables = list(required_variables or [])
        self.preview_url_name = preview_url_name
        super().__init__(*args, **kwargs)

    def get_context(self, name, value, attrs):
        attrs = dict(attrs or {})
        attrs["data-simple-html"] = "1"
        attrs["data-field-name"] = self.field_name or name
        attrs["data-variables"] = json.dumps(self.variables, ensure_ascii=False)
        attrs["data-required-variables"] = json.dumps(self.required_variables, ensure_ascii=False)
        preview_url = ""
        if self.preview_url_name:
            try:
                preview_url = reverse(self.preview_url_name)
            except NoReverseMatch:
                try:
                    preview_url = reverse("repanier:" + self.preview_url_name)
                except NoReverseMatch:
                    preview_url = ""
        attrs["data-preview-url"] = preview_url
        return super().get_context(name, value, attrs)
