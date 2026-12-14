"""The extension boundary contract (repanier.extensions).

An extension is an installed app whose AppConfig exposes a callable
``repanier_ready``. These tests pin the discovery rules, the error
containment, the url aggregation and the backward-compatible import
of the pilot service extracted to repanier.services.
"""
import importlib
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import path, reverse


class StubAppConfig(SimpleNamespace):
    """Minimal AppConfig look-alike for the discovery contract."""

    def __init__(self, name, **kwargs):
        super().__init__(name=name, **kwargs)


class ExtensionDiscoveryTest(TestCase):
    def _patch_registry(self, *configs):
        return mock.patch(
            "django.apps.apps.get_app_configs", return_value=list(configs)
        )

    def test_only_apps_with_repanier_ready_are_extensions(self):
        extension = StubAppConfig(
            name="my_extension",
            repanier_ready=lambda: None,
        )
        plain_app = StubAppConfig(name="django.contrib.admin")
        with self._patch_registry(extension, plain_app):
            from repanier import extensions

            discovered = [config.name for config in extensions.iter_extensions()]
        self.assertEqual(discovered, ["my_extension"])

    def test_the_core_app_is_never_an_extension(self):
        core = StubAppConfig(
            name="repanier",
            repanier_ready=lambda: None,
        )
        with self._patch_registry(core):
            from repanier import extensions

            self.assertEqual(list(extensions.iter_extensions()), [])

    def test_a_non_callable_ready_attribute_is_ignored(self):
        config = StubAppConfig(name="my_extension", repanier_ready="not callable")
        with self._patch_registry(config):
            from repanier import extensions

            self.assertEqual(list(extensions.iter_extensions()), [])

    def test_ready_calls_every_extension_and_contains_a_broken_one(self):
        calls = []

        def working():
            calls.append("working")

        def broken():
            raise RuntimeError("boom")

        ok = StubAppConfig(name="ok", repanier_ready=working)
        ko = StubAppConfig(name="ko", repanier_ready=broken)
        with self._patch_registry(ko, ok):
            with self.assertLogs("repanier.extensions", level="ERROR"):
                from repanier import extensions

                initialized = extensions.ready()
        # The broken extension is logged and skipped, the next one still
        # initializes.
        self.assertEqual(initialized, 1)
        self.assertEqual(calls, ["working"])

    def test_collect_urlpatterns_concatenates_in_installed_order(self):
        def view(request):  # pragma: no cover - never called
            return None

        first = StubAppConfig(
            name="first",
            repanier_ready=lambda: None,
            repanier_urlpatterns=[path("first/", view)],
        )
        second = StubAppConfig(
            name="second",
            repanier_ready=lambda: None,
            repanier_urlpatterns=[path("second/", view)],
        )
        without_urls = StubAppConfig(name="third", repanier_ready=lambda: None)
        with self._patch_registry(first, second, without_urls):
            from repanier import extensions

            patterns = extensions.collect_urlpatterns()
        self.assertEqual(
            [str(pattern.pattern) for pattern in patterns], ["first/", "second/"]
        )

    def test_a_none_urlpatterns_attribute_is_tolerated(self):
        config = StubAppConfig(
            name="my_extension", repanier_ready=lambda: None, repanier_urlpatterns=None
        )
        with self._patch_registry(config):
            from repanier import extensions

            self.assertEqual(extensions.collect_urlpatterns(), [])


class UrlConfWiringTest(TestCase):
    def test_extension_patterns_are_appended_to_the_core_urlconf(self):
        def view(request):  # pragma: no cover - never called
            return None

        with mock.patch(
            "repanier.extensions.collect_urlpatterns",
            return_value=[path("extension-wiring-test/", view)],
        ):
            import repanier.urls as repanier_urls

            reloaded = importlib.reload(repanier_urls)
        try:
            self.assertTrue(
                any(
                    str(pattern.pattern) == "extension-wiring-test/"
                    for pattern in reloaded.urlpatterns
                )
            )
        finally:
            # Restore the real urlconf without the patched patterns.
            importlib.reload(repanier_urls)


class PilotServiceExtractionTest(TestCase):
    def test_the_reservation_service_is_reachable_from_its_new_home(self):
        from repanier.services import reservations

        self.assertTrue(callable(reservations.get_expired_reservations))
        self.assertTrue(callable(reservations.get_request_expired_reservations))
        self.assertTrue(callable(reservations.start_reservation_deadline))

    def test_the_historical_tools_imports_keep_working(self):
        # Backward compatibility: the existing callers import the
        # reservation helpers from repanier.tools.
        import repanier.tools as tools
        from repanier.services import reservations

        self.assertIs(
            tools.get_expired_reservations, reservations.get_expired_reservations
        )
        self.assertIs(
            tools.get_request_expired_reservations,
            reservations.get_request_expired_reservations,
        )
        self.assertIs(
            tools.start_reservation_deadline,
            reservations.start_reservation_deadline,
        )


class PanelHookTest(TestCase):
    """The UI slot hook: extensions contribute panels (a map, a custom
    widget...) to the core screens without touching their views or
    templates."""

    def _patch_registry(self, *configs):
        return mock.patch(
            "django.apps.apps.get_app_configs", return_value=list(configs)
        )

    def _extension(self, name, **kwargs):
        return StubAppConfig(name=name, repanier_ready=lambda: None, **kwargs)

    def test_panels_are_collected_per_slot_in_installed_order(self):
        first = self._extension(
            "first", repanier_panels={"dashboard": ["first/map.html"]}
        )
        second = self._extension(
            "second",
            repanier_panels={
                "dashboard": ["second/map.html"],
                "accounting_exports": ["second/panel.html"],
            },
        )
        without_panels = self._extension("third")
        with self._patch_registry(first, second, without_panels):
            from repanier import extensions

            self.assertEqual(
                extensions.panels("dashboard"),
                ["first/map.html", "second/map.html"],
            )
            self.assertEqual(
                extensions.panels("accounting_exports"), ["second/panel.html"]
            )
            self.assertEqual(extensions.panels("nowhere"), [])

    def test_a_none_panels_attribute_is_tolerated(self):
        config = self._extension("my_extension", repanier_panels=None)
        with self._patch_registry(config):
            from repanier import extensions

            self.assertEqual(extensions.panels("dashboard"), [])

    def test_the_tag_renders_callable_and_template_panels(self):
        from django.template import Context, Template

        def map_panel(request, context):
            return "<div id='my-map'>MAP</div>"

        extension = self._extension(
            "map_extension",
            repanier_panels={"dashboard": ["my_extension/map.html", map_panel]},
        )
        with self._patch_registry(extension):
            with mock.patch(
                "repanier.templatetags.extension_tags.render_to_string",
                return_value="<div>TEMPLATE PANEL</div>",
            ) as render:
                out = Template(
                    "{% load extension_tags %}{% extension_panels 'dashboard' %}"
                ).render(Context({}))
        self.assertIn("TEMPLATE PANEL", out)
        self.assertIn("<div id='my-map'>MAP</div>", out)
        # The template panel is rendered with the flattened context.
        render.assert_called_once()
        self.assertEqual(render.call_args[0][0], "my_extension/map.html")

    def test_a_broken_panel_is_logged_and_skipped(self):
        from django.template import Context, Template

        def broken(request, context):
            raise RuntimeError("boom")

        def working(request, context):
            return "<div>WORKING</div>"

        extension = self._extension(
            "broken_extension", repanier_panels={"dashboard": [broken, working]}
        )
        with self._patch_registry(extension):
            with self.assertLogs("repanier.templatetags.extension_tags", level="ERROR"):
                out = Template(
                    "{% load extension_tags %}{% extension_panels 'dashboard' %}"
                ).render(Context({}))
        self.assertIn("WORKING", out)


class IniActivationTest(TestCase):
    """The per-site activation plumbing: the comma-separated
    DJANGO_SETTINGS_INSTALLED_EXTENSIONS key of the site .ini feeds
    INSTALLED_APPS after the core apps, before django.forms."""

    def test_the_parser_accepts_single_and_multiple_entries(self):
        from repanier.extensions import parse_extension_apps

        self.assertEqual(parse_extension_apps(""), ())
        self.assertEqual(parse_extension_apps(None), ())
        self.assertEqual(
            parse_extension_apps("demo_panel.apps.DemoPanelConfig"),
            ("demo_panel.apps.DemoPanelConfig",),
        )
        self.assertEqual(
            parse_extension_apps(" a.apps.A , b.apps.B ,c.apps.C "),
            ("a.apps.A", "b.apps.B", "c.apps.C"),
        )

    def test_the_parser_tolerates_empty_and_trailing_entries(self):
        from repanier.extensions import parse_extension_apps

        self.assertEqual(parse_extension_apps(",,"), ())
        self.assertEqual(parse_extension_apps(" a.apps.A ,,"), ("a.apps.A",))

    def test_the_activated_extensions_land_in_installed_apps(self):
        from django.conf import settings

        activated = settings.DJANGO_SETTINGS_INSTALLED_EXTENSIONS
        # The shipped inis activate nothing by default: the tuple is
        # empty and the core list is untouched.
        self.assertIsInstance(activated, tuple)
        installed = settings.INSTALLED_APPS
        self.assertIn("django.forms", installed)
        for app in activated:
            self.assertIn(app, installed)
            # An extension may never displace django.forms, which must
            # stay last for the FORM_RENDERER setting.
            self.assertLess(installed.index(app), installed.index("django.forms"))


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class ScreenWiringTest(TestCase):
    """End-to-end: the core screens render the panel hook without a
    regression and an installed extension panel (a map, a widget...)
    actually appears in the served HTML."""

    @classmethod
    def setUpTestData(cls):
        from repanier.tests.test_exports_access import create_staff_member

        cls.staff = create_staff_member(
            "extension-staff@example.com",
            "extension-staff@example.com",
        )

    def test_dashboard_renders_the_panel_hook(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("repanier:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("dashboard-section", response.content.decode())

    def test_accounting_exports_renders_the_panel_hook(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("repanier:accounting_exports"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("accounting-exports-section", response.content.decode())

    def test_an_extension_panel_appears_on_the_dashboard(self):
        def map_panel(request, context):  # pragma: no cover - trivial markup
            return "<div id='my-extension-map'>MAP</div>"

        extension = StubAppConfig(
            name="map_extension",
            repanier_ready=lambda: None,
            repanier_panels={"dashboard": [map_panel]},
        )
        self.client.force_login(self.staff)
        with mock.patch(
            "django.apps.apps.get_app_configs", return_value=[extension]
        ):
            response = self.client.get(reverse("repanier:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "<div id='my-extension-map'>MAP</div>", response.content.decode()
        )
