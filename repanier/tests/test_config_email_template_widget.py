import json

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import NoReverseMatch, reverse

from repanier.widget.email_template import EmailTemplateWidget


def _rev(name):
    for candidate in (f"repanier:{name}", name):
        try:
            return reverse(candidate)
        except NoReverseMatch:
            continue
    raise NoReverseMatch(name)


class EmailTemplateWidgetTests(TestCase):
    def test_widget_attrs_media_and_variables(self):
        w = EmailTemplateWidget(field_name="order_customer_mail_v2")
        ctx = w.get_context("order_customer_mail_v2", "hello", {})
        attrs = ctx["widget"]["attrs"]
        self.assertEqual(attrs["data-field-name"], "order_customer_mail_v2")
        self.assertIn("data-preview-url", attrs)
        vars_ = json.loads(attrs["data-variables"])
        self.assertIn("long_basket_name", vars_)
        self.assertIn("permanence_link", vars_)
        self.assertNotIn("offer_producer", vars_)

        media = str(w.media)
        # ManifestStaticFilesStorage (prod/dev sites) renders hashed names
        # like email_template_admin.b5c501805707.js — assert the base name.
        self.assertRegex(media, r"email_template_admin(\.[0-9a-f]+)?\.js")
        self.assertRegex(media, r"email_template_admin(\.[0-9a-f]+)?\.css")

    def test_how_to_register_has_no_variables_removed(self):
        # how_to_register_v2 is now HTML (SimpleHTMLWidget), not a markdown email field.
        from repanier.widget.simple_html import SimpleHTMLWidget
        w = SimpleHTMLWidget()
        ctx = w.get_context("how_to_register_v2", "<p>x</p>", {})
        self.assertEqual(ctx["widget"]["attrs"].get("data-simple-html"), "1")


class ConfirmOrderConfigTests(TestCase):
    """customer_must_confirm_order / order_confirmation_grace_minutes are
    editable in the configuration screen and synced to the django settings
    consumed by the order flow."""

    def setUp(self):
        from django.conf import settings

        self._must_confirm = settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
        self._grace = settings.REPANIER_ORDER_CONFIRMATION_GRACE
        self.addCleanup(self._restore)

    def _restore(self):
        from django.conf import settings

        settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER = self._must_confirm
        settings.REPANIER_ORDER_CONFIRMATION_GRACE = self._grace

    def test_fields_on_model_and_admin_form(self):
        from repanier.admin.configuration import ConfigurationDataForm
        from repanier.models.configuration import Configuration

        field_names = [f.name for f in Configuration._meta.get_fields()]
        self.assertIn("customer_must_confirm_order", field_names)
        self.assertIn("order_confirmation_grace_minutes", field_names)
        self.assertIn("customer_must_confirm_order", ConfigurationDataForm.base_fields)
        self.assertIn(
            "order_confirmation_grace_minutes", ConfigurationDataForm.base_fields
        )

    def test_save_syncs_django_settings(self):
        import datetime

        from django.conf import settings

        from repanier.const import order_confirmation_grace
        from repanier.models.configuration import Configuration

        config = Configuration.objects.create(
            group_name="Test", name="100",
            customer_must_confirm_order=True,
            order_confirmation_grace_minutes=45,
        )
        config.refresh_from_db()
        self.assertTrue(settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER)
        self.assertEqual(
            settings.REPANIER_ORDER_CONFIRMATION_GRACE, datetime.timedelta(minutes=45)
        )
        self.assertEqual(order_confirmation_grace(), datetime.timedelta(minutes=45))

    def test_grace_below_30_minutes_is_rejected(self):
        from django.core.exceptions import ValidationError

        from repanier.models.configuration import Configuration

        config = Configuration(
            group_name="Test", name="100", order_confirmation_grace_minutes=29
        )
        with self.assertRaises(ValidationError):
            config.full_clean()
        config.order_confirmation_grace_minutes = 30
        config.full_clean()  # 30 is allowed


@override_settings(SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class ConfigurationSideframeCloseTests(TestCase):
    """The configuration admin (usually opened in the CMS sideframe) closes
    the overlay after a successful save."""

    def test_change_form_and_changelist_carry_the_sideframe_close_script(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from repanier.models.configuration import Configuration
        from repanier.tests.test_admin_permissions import create_staff_member

        config = Configuration.objects.create(group_name="Test", name="100")
        create_staff_member("cfg-admin@example.com", is_repanier_admin=True)
        self.client.force_login(
            get_user_model().objects.get(username="cfg-admin@example.com")
        )
        # Do not hardcode pk=1: the sqlite sequence is not reset between
        # tests, an earlier test class may already have consumed id 1.
        change_url = reverse("admin:repanier_configuration_change", args=[config.pk])
        changelist_url = reverse("admin:repanier_configuration_changelist")
        for url in (change_url, changelist_url):
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertIn("CMS.API.Sideframe.close()", resp.content.decode())


class HomeSiteRemovedTests(TestCase):
    """The "Home site" configuration field was unused (no template consumed
    REPANIER_HOME_SITE): the field, the form field and the context variable
    are gone."""

    def test_home_site_is_gone_from_model_and_admin_form(self):
        from repanier.admin.configuration import ConfigurationDataForm
        from repanier.models.configuration import Configuration

        self.assertNotIn(
            "home_site", [f.name for f in Configuration._meta.get_fields()]
        )
        self.assertNotIn("home_site", ConfigurationDataForm.base_fields)

    def test_home_site_is_gone_from_the_context_processors(self):
        from repanier import apps
        from repanier.context_processors import repanier_settings

        self.assertFalse(hasattr(apps, "REPANIER_SETTINGS_HOME_SITE"))
        self.assertNotIn(
            "REPANIER_HOME_SITE", repanier_settings.__code__.co_consts
        )


# CI runs with SECURE_SSL_REDIRECT=True (common_settings fallback): the test
# client must not get 301 where the app answers 302/200/400.
@override_settings(SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class ConfigEmailPreviewViewTests(TestCase):
    def setUp(self):
        # RepanierAuthBackend only opens a session for real coordination
        # accounts (Customer carrying an active Staff), not bare Django staff.
        from repanier.models.customer import Customer
        from repanier.models.staff import Staff

        User = get_user_model()
        self.staff = User.objects.create_user(
            username="staff_cfg_preview", email="staff-cfg-preview@example.com", password="pass", is_staff=True
        )
        customer = Customer.objects.create(
            user=self.staff, short_basket_name="Staff Preview", may_order=True
        )
        staff = Staff.objects.create(
            customer_responsible=customer, is_active=True, long_name_v2="Coordination"
        )
        customer.as_staff = staff
        customer.save(update_fields=["as_staff"])

    def test_preview_requires_staff(self):
        resp = self.client.post(_rev("config_email_preview"), {"body": "**x**"})
        self.assertEqual(resp.status_code, 302)

    def test_preview_renders_html_and_sample_variables(self):
        self.client.force_login(self.staff)
        resp = self.client.post(
            _rev("config_email_preview"),
            {
                "body": "<p>Bonjour {{ long_basket_name }}</p><p><strong>gras</strong></p>{% if order_empty %}vide{% else %}ok{% endif %}",
                "field": "order_customer_mail_v2",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("Dupont Marie", data["html"])
        self.assertIn("<strong>gras</strong>", data["html"])
        self.assertIn("ok", data["html"])
        self.assertNotIn("vide", data["html"])
        # The deprecated alias is canonicalized and handed back to the editor.
        self.assertIn("{{ name }}", data["canonical_body"])
        self.assertNotIn("long_basket_name", data["canonical_body"])

    def test_preview_persists_canonical_aliases_in_config(self):
        # A stored template still using {{ long_profile_name }} is rewritten
        # permanently (deprecated alias -> canonical tag) at preview time.
        from repanier.models.configuration import Configuration

        config = Configuration.objects.create(
            group_name="Test",
            name="100",
            order_producer_mail_v2="Cher {{ long_profile_name }},<br>{{ signature }}",
        )
        self.client.force_login(self.staff)
        resp = self.client.post(
            _rev("config_email_preview"),
            {
                "body": "Cher {{ long_profile_name }},<br>{{ signature }}",
                "field": "order_producer_mail_v2",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["canonical_body"], "Cher {{ name }},<br>{{ signature }}")
        config.refresh_from_db()
        self.assertEqual(
            config.order_producer_mail_v2, "Cher {{ name }},<br>{{ signature }}"
        )

    def test_preview_warns_removed_and_unknown_tags(self):
        self.client.force_login(self.staff)
        resp = self.client.post(
            _rev("config_email_preview"),
            {
                "body": "Solde: {{ last_balance }} Mystère: {{ foobar }}",
                "field": "order_customer_mail_v2",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        kinds = {w["kind"]: w["tag"] for w in data["warnings"]}
        self.assertEqual(kinds.get("removed"), "last_balance")
        self.assertEqual(kinds.get("unknown"), "foobar")
        # Removed / unknown tags render empty, never as a literal tag.
        self.assertNotIn("{{", data["html"])

    def test_legacy_template_with_old_tags_still_renders(self):
        # Compatibility lock: a template full of abandoned/aliased tags must
        # keep rendering (aliases canonicalized, removed tags empty).
        self.client.force_login(self.staff)
        resp = self.client.post(
            _rev("config_email_preview"),
            {
                "body": (
                    "Bonjour {{ long_basket_name }} ({{ short_basket_name }}),"
                    "{{ last_balance }}{{ on_hold_movement }}{{ payment_needed }}"
                    "{{ signature }}"
                ),
                "field": "order_customer_mail_v2",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("Dupont Marie", data["html"])
        self.assertIn("Marie", data["html"])

    def test_preview_returns_error_for_invalid_template(self):
        self.client.force_login(self.staff)
        resp = self.client.post(_rev("config_email_preview"), {"body": "{% if x %}oops"})
        self.assertEqual(resp.status_code, 400)
        data = resp.json()
        self.assertFalse(data["ok"])
        self.assertIn("error", data)

    def test_preview_renders_html_sample_values_as_markup(self):
        # Sample values that are HTML (offer_description, signature, ...)
        # must render as markup in the preview, not as escaped literal tags.
        self.client.force_login(self.staff)
        resp = self.client.post(
            _rev("config_email_preview"),
            {
                "body": "{{ offer_description }} {{ signature }} {{ permanence_link }}",
                "field": "offer_customer_mail_v2",
            },
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.json()["html"]
        self.assertIn("<p>Offre de test</p>", html)
        self.assertIn("<p>L'équipe Repanier</p>", html)
        self.assertIn('<a href="https://example.test/permanence/">', html)
        self.assertNotIn("&lt;p&gt;", html)

    def test_preview_accepts_latest_context_mode(self):
        from django.utils import timezone

        from repanier.models.permanence import Permanence

        permanence = Permanence.objects.create(
            permanence_date=timezone.now().date()
        )
        self.client.force_login(self.staff)
        resp = self.client.post(
            _rev("config_email_preview"),
            {
                "body": "{{ permanence }} — Bonjour {{ name }}",
                "context_mode": "latest",
                "field": "order_customer_mail_v2",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data.get("context_mode"), "latest")
        # Latest mode reuses the real permanence and the staff member's data.
        self.assertIn(str(permanence), data["html"])
        self.assertIn("Staff Preview", data["html"])
