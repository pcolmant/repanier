import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from repanier.widget.email_markdown import EmailMarkdownWidget


def _rev(name):
    for candidate in (f"repanier:{name}", name):
        try:
            return reverse(candidate)
        except NoReverseMatch:
            continue
    raise NoReverseMatch(name)


class EmailMarkdownWidgetTests(TestCase):
    def test_widget_attrs_media_and_variables(self):
        w = EmailMarkdownWidget(field_name="order_customer_mail_v2")
        ctx = w.get_context("order_customer_mail_v2", "hello", {})
        attrs = ctx["widget"]["attrs"]
        self.assertEqual(attrs["data-field-name"], "order_customer_mail_v2")
        self.assertIn("data-preview-url", attrs)
        vars_ = json.loads(attrs["data-variables"])
        self.assertIn("long_basket_name", vars_)
        self.assertIn("permanence_link", vars_)
        self.assertNotIn("offer_producer", vars_)

        media = str(w.media)
        self.assertIn("email_markdown_admin.js", media)
        self.assertIn("email_markdown_admin.css", media)

    def test_how_to_register_has_no_variables_removed(self):
        # how_to_register_v2 is now HTML (SimpleHTMLWidget), not a markdown email field.
        from repanier.widget.simple_html import SimpleHTMLWidget
        w = SimpleHTMLWidget()
        ctx = w.get_context("how_to_register_v2", "<p>x</p>", {})
        self.assertEqual(ctx["widget"]["attrs"].get("data-simple-html"), "1")


class ConfigEmailPreviewViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user(
            username="staff_cfg_preview", email="staff-cfg-preview@example.com", password="pass", is_staff=True
        )

    def test_preview_requires_staff(self):
        resp = self.client.post(_rev("config_email_preview"), {"body": "**x**"})
        self.assertEqual(resp.status_code, 302)

    def test_preview_renders_html_and_sample_variables(self):
        self.client.force_login(self.staff)
        resp = self.client.post(
            _rev("config_email_preview"),
            {"body": "<p>Bonjour {{ long_basket_name }}</p><p><strong>gras</strong></p>{% if order_empty %}vide{% else %}ok{% endif %}"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("Dupont Marie", data["html"])
        self.assertIn("<strong>gras</strong>", data["html"])
        self.assertIn("ok", data["html"])
        self.assertNotIn("vide", data["html"])

    def test_preview_returns_error_for_invalid_template(self):
        self.client.force_login(self.staff)
        resp = self.client.post(_rev("config_email_preview"), {"body": "{% if x %}oops"})
        self.assertEqual(resp.status_code, 400)
        data = resp.json()
        self.assertFalse(data["ok"])
        self.assertIn("error", data)

    def test_preview_accepts_latest_context_mode(self):
        self.client.force_login(self.staff)
        resp = self.client.post(
            _rev("config_email_preview"),
            {"body": "Bonjour {{ long_basket_name }}", "context_mode": "latest"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data.get("context_mode"), "latest")
