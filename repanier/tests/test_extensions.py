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


class CardHookTest(TestCase):
    """The card registry hook: extensions contribute cards (a map, a
    custom widget...) to the closed category taxonomy of the core,
    without imposing their placement."""

    def _patch_registry(self, *configs):
        return mock.patch(
            "django.apps.apps.get_app_configs", return_value=list(configs)
        )

    def _extension(self, name, **kwargs):
        return StubAppConfig(name=name, repanier_ready=lambda: None, **kwargs)

    def _card(self, id="card", kind="memo", category="alerts", renderer=None, order=100, screen="dashboard", permission=None):
        from repanier.extensions import Card

        return Card(
            id=id,
            kind=kind,
            category=category,
            renderer=renderer if renderer is not None else "my_extension/card.html",
            order=order,
            screen=screen,
            permission=permission,
        )

    def test_cards_are_collected_per_category_in_order(self):
        from repanier import extensions

        first = self._extension(
            "first",
            repanier_cards=[
                self._card(id="late", category="alerts", order=200),
                self._card(id="early", category="alerts", order=10),
                self._card(id="elsewhere", category="group"),
            ],
        )
        second = self._extension(
            "second",
            repanier_cards=[self._card(id="mid", category="alerts", order=100)],
        )
        without_cards = self._extension("third")
        with self._patch_registry(first, second, without_cards):
            collected = extensions.cards("dashboard", "alerts")
            self.assertEqual([card.id for card in collected], ["early", "mid", "late"])
            self.assertEqual(
                [card.id for card in extensions.cards("dashboard", "group")],
                ["elsewhere"],
            )
            self.assertEqual(extensions.cards("dashboard", "nowhere"), [])

    def test_a_none_cards_attribute_is_tolerated(self):
        config = self._extension("my_extension", repanier_cards=None)
        with self._patch_registry(config):
            from repanier import extensions

            self.assertEqual(extensions.cards("dashboard", "alerts"), [])

    def test_invalid_cards_are_logged_and_skipped(self):
        from repanier import extensions

        extension = self._extension(
            "messy",
            repanier_cards=[
                "not-a-card",
                self._card(id="bad-kind", kind="banner"),
                self._card(id="bad-category", category="sidebar"),
                self._card(id="bad-screen", screen="shop"),
                self._card(id="feature-on-reports", kind="feature", category="finance", screen="reports"),
                self._card(id="bad-renderer", renderer=42),
                self._card(id="good", category="alerts"),
            ],
        )
        with self._patch_registry(extension):
            with self.assertLogs("repanier.extensions", level="ERROR") as captured:
                collected = extensions.cards("dashboard", "alerts")
            self.assertEqual([card.id for card in collected], ["good"])
            self.assertEqual(len(captured.output), 6)
            # The reports rule: a feature card targeting screen="reports"
            # is rejected with an explicit log, memo cards are accepted.
            with self.assertLogs("repanier.extensions", level="ERROR"):
                self.assertEqual(extensions.cards("reports", "finance"), [])

    def test_a_memo_card_targeting_the_reports_screen_is_accepted(self):
        from repanier import extensions

        extension = self._extension(
            "report_extension",
            repanier_cards=[
                self._card(id="r", category="finance", screen="reports"),
                self._card(id="d", category="finance", screen="dashboard"),
            ],
        )
        with self._patch_registry(extension):
            self.assertEqual(
                [card.id for card in extensions.cards("reports", "finance")], ["r"]
            )
            self.assertEqual(
                [card.id for card in extensions.cards("dashboard", "finance")], ["d"]
            )

    def test_an_unknown_screen_is_logged_and_yields_nothing(self):
        from repanier import extensions

        with self.assertLogs("repanier.extensions", level="ERROR"):
            self.assertEqual(extensions.cards("shop", "finance"), [])

    def test_an_unknown_category_is_logged_and_yields_nothing(self):
        from repanier import extensions

        extension = self._extension(
            "my_extension", repanier_cards=[self._card(category="nowhere")]
        )
        with self._patch_registry(extension):
            with self.assertLogs("repanier.extensions", level="ERROR"):
                self.assertEqual(extensions.cards("dashboard", "nowhere"), [])

    def test_a_duplicate_card_id_is_logged_and_skipped(self):
        from repanier import extensions

        first = self._extension("first", repanier_cards=[self._card(id="dup")])
        second = self._extension("second", repanier_cards=[self._card(id="dup")])
        with self._patch_registry(first, second):
            with self.assertLogs("repanier.extensions", level="ERROR"):
                collected = extensions.cards("dashboard", "alerts")
        self.assertEqual([card.id for card in collected], ["dup"])

    def test_the_bare_tag_renders_only_the_cards_inside_a_section(self):
        from django.template import Context, Template

        def memo_card(request, context):
            return "<div class='ext-memo'>MEMO</div>"

        extension = self._extension(
            "card_extension",
            repanier_cards=[self._card(id="m", kind="memo", renderer=memo_card)],
        )
        with self._patch_registry(extension):
            out = Template(
                "{% load extension_tags %}<section>{% extension_cards 'alerts' %}</section>"
            ).render(Context({}))
        # No section heading of its own: the cards sit inside the caller's
        # section, wrapped only by the marker div.
        self.assertNotIn("<h2>", out)
        self.assertIn('data-card-category="alerts"', out)
        self.assertIn("MEMO", out)
        # An empty category renders nothing at all (no empty container).
        with self._patch_registry(self._extension("quiet", repanier_cards=[])):
            out = Template(
                "{% load extension_tags %}[{% extension_cards 'alerts' %}]"
            ).render(Context({}))
        self.assertEqual(out, "[]")

    def test_the_tag_renders_features_full_width_then_the_memo_grid(self):
        from django.template import Context, Template

        def feature_card(request, context):
            return "<div class='ext-feature'>FEATURE</div>"

        def memo_card(request, context):
            return "<div class='ext-memo'>MEMO</div>"

        extension = self._extension(
            "card_extension",
            repanier_cards=[
                self._card(id="m", kind="memo", renderer=memo_card),
                self._card(id="f", kind="feature", renderer=feature_card),
            ],
        )
        with self._patch_registry(extension):
            out = Template(
                "{% load extension_tags %}{% extension_card_section 'alerts' %}"
            ).render(Context({}))
        self.assertTrue(
            out.startswith(
                '<div class="dashboard-section" data-card-category="alerts" data-card-screen="dashboard"><h2>'
            )
        )
        self.assertIn("</h2>", out)
        # The feature card comes first, full width, then the memo grid.
        self.assertLess(out.index("FEATURE"), out.index("dashboard-grid"))
        self.assertLess(out.index("dashboard-grid"), out.index("MEMO"))

    def test_the_tag_renders_nothing_when_the_category_is_empty(self):
        from django.template import Context, Template

        extension = self._extension("quiet", repanier_cards=[])
        with self._patch_registry(extension):
            out = Template(
                "{% load extension_tags %}[{% extension_card_section 'alerts' %}]"
            ).render(Context({}))
        # No empty container: only the literal brackets remain.
        self.assertEqual(out, "[]")

    def test_a_broken_card_is_logged_and_skipped(self):
        from django.template import Context, Template

        def broken(request, context):
            raise RuntimeError("boom")

        def working(request, context):
            return "<div>WORKING</div>"

        extension = self._extension(
            "broken_extension",
            repanier_cards=[
                self._card(id="ko", renderer=broken),
                self._card(id="ok", renderer=working),
            ],
        )
        with self._patch_registry(extension):
            with self.assertLogs("repanier.templatetags.extension_tags", level="ERROR"):
                out = Template(
                    "{% load extension_tags %}{% extension_card_section 'alerts' %}"
                ).render(Context({}))
        self.assertIn("WORKING", out)
        self.assertNotIn("boom", out)

    def test_a_template_renderer_is_rendered_with_the_context(self):
        from django.template import Context, Template

        extension = self._extension(
            "tpl_extension",
            repanier_cards=[self._card(id="t", renderer="my_extension/card.html")],
        )
        with self._patch_registry(extension):
            with mock.patch(
                "repanier.templatetags.extension_tags.render_to_string",
                return_value="<div>TEMPLATE CARD</div>",
            ) as render:
                out = Template(
                    "{% load extension_tags %}{% extension_card_section 'alerts' %}"
                ).render(Context({}))
        self.assertIn("TEMPLATE CARD", out)
        render.assert_called_once()
        self.assertEqual(render.call_args[0][0], "my_extension/card.html")

    def test_a_card_with_a_refusing_permission_is_not_rendered(self):
        from types import SimpleNamespace

        from django.template import Context, Template

        def hidden(request, context):
            return "<div>HIDDEN</div>"

        def shown(request, context):
            return "<div>SHOWN</div>"

        extension = self._extension(
            "perm_extension",
            repanier_cards=[
                self._card(id="hidden", renderer=hidden, permission=lambda request: False),
                self._card(id="shown", renderer=shown, permission=lambda request: True),
            ],
        )
        request = SimpleNamespace(user=SimpleNamespace(is_staff=False))
        with self._patch_registry(extension):
            out = Template(
                "{% load extension_tags %}[{% extension_cards 'alerts' %}]"
            ).render(Context({"request": request}))
        self.assertIn("SHOWN", out)
        self.assertNotIn("HIDDEN", out)
        # When every card of the category is refused, nothing is
        # rendered at all - no empty container.
        with self._patch_registry(
            self._extension(
                "perm_extension",
                repanier_cards=[
                    self._card(id="hidden", renderer=hidden, permission=lambda request: False)
                ],
            )
        ):
            out = Template(
                "{% load extension_tags %}[{% extension_cards 'alerts' %}]"
            ).render(Context({"request": request}))
        self.assertEqual(out, "[]")

    def test_the_permission_hook_receives_the_request(self):
        from types import SimpleNamespace

        from django.template import Context, Template

        def memo(request, context):
            return "<div>MEMO</div>"

        # The hook decides per request: the same card is visible for
        # the staff, hidden for the ordinary member.
        permission = lambda request: bool(request.user.is_staff)
        extension = self._extension(
            "perm_extension",
            repanier_cards=[self._card(id="m", renderer=memo, permission=permission)],
        )
        template = Template("{% load extension_tags %}[{% extension_cards 'alerts' %}]")
        with self._patch_registry(extension):
            staff_out = template.render(
                Context({"request": SimpleNamespace(user=SimpleNamespace(is_staff=True))})
            )
            member_out = template.render(
                Context({"request": SimpleNamespace(user=SimpleNamespace(is_staff=False))})
            )
        self.assertIn("MEMO", staff_out)
        self.assertEqual(member_out, "[]")

    def test_a_broken_permission_hook_fails_closed(self):
        from types import SimpleNamespace

        from django.template import Context, Template

        def memo(request, context):
            return "<div>MEMO</div>"

        def broken_permission(request):
            raise RuntimeError("boom")

        extension = self._extension(
            "perm_extension",
            repanier_cards=[
                self._card(id="m", renderer=memo, permission=broken_permission)
            ],
        )
        with self._patch_registry(extension):
            with self.assertLogs("repanier.templatetags.extension_tags", level="ERROR"):
                out = Template(
                    "{% load extension_tags %}[{% extension_cards 'alerts' %}]"
                ).render(Context({"request": SimpleNamespace(user=None)}))
        self.assertEqual(out, "[]")

    def test_a_non_callable_permission_is_logged_and_skipped(self):
        from repanier import extensions

        extension = self._extension(
            "bad_perm_extension",
            repanier_cards=[self._card(id="m", permission="not-a-callable")],
        )
        with self._patch_registry(extension):
            with self.assertLogs("repanier.extensions", level="ERROR"):
                cards = extensions.cards("dashboard", "alerts")
        self.assertEqual(cards, [])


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


import unittest

from django.apps import apps as django_apps

TASKS_INSTALLED = django_apps.is_installed("tasks")

task_required = unittest.skipUnless(
    TASKS_INSTALLED, "repanier-tasks package not installed"
)


@task_required
class TaskItemSlotTest(TestCase):
    """The per-card slot: the task cards of the task screen render the
    panels of the task_item slot, with the role of the card in the
    context - the hook a tour-map extension uses to draw its button."""

    @classmethod
    def setUpTestData(cls):
        import datetime

        from repanier.const import SaleStatus
        from tasks.models_task import LUT_PermanenceRole
        from repanier.models.permanence import Permanence
        from tasks.models_task import PermanenceBoard

        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(), status=SaleStatus.OPENED
        )
        cls.board = PermanenceBoard.objects.create(
            permanence=cls.permanence,
            permanence_date=cls.permanence.permanence_date,
            permanence_role=LUT_PermanenceRole.objects.create(
                short_name_v2="Le Buisson & Peter"
            ),
        )

    def test_the_task_card_renders_the_task_item_panels(self):
        from django.template import Context, Template
        from django.test import RequestFactory


        def tour_button(request, context):
            role = context.get("role_name")
            return "TOUR-BUTTON:{}".format(role)

        extension = StubAppConfig(
            name="tour_extension",
            repanier_ready=lambda: None,
            repanier_panels={"task_item": [tour_button]},
        )
        request = RequestFactory().get("/dummy/")
        with mock.patch(
            "django.apps.apps.get_app_configs", return_value=[extension]
        ):
            html = Template(
                "{% load repanier_tags %}"
                "{% repanier_display_task task_id=board.id %}"
            ).render(Context({"request": request, "board": self.board}))
        self.assertIn("TOUR-BUTTON:Le Buisson & Peter", html)

    def test_without_panels_the_card_renders_the_role_only(self):
        from django.template import Context, Template
        from django.test import RequestFactory

        request = RequestFactory().get("/dummy/")
        html = Template(
            "{% load repanier_tags %}"
            "{% repanier_display_task task_id=board.id %}"
        ).render(Context({"request": request, "board": self.board}))
        self.assertIn("Le Buisson", html)
        self.assertNotIn("TOUR-BUTTON", html)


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

    def test_dashboard_renders_the_card_hook(self):
        # Hermetic: the ambient INSTALLED_APPS may hold a real extension
        # (e.g. the demo package CI). Mock the extension DISCOVERY (not
        # the app registry itself: the app_directories template loader
        # reads it too) to assert the "no extension" case.
        self.client.force_login(self.staff)
        with mock.patch("repanier.extensions.iter_extensions", return_value=[]):
            response = self.client.get(reverse("repanier:dashboard"))
        self.assertEqual(response.status_code, 200)
        # No extension installed: no category section, no empty container.
        self.assertNotIn("data-card-category", response.content.decode())

    def test_accounting_exports_renders_the_card_hook(self):
        self.client.force_login(self.staff)
        with mock.patch("repanier.extensions.iter_extensions", return_value=[]):
            response = self.client.get(reverse("repanier:accounting_exports"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("data-card-category", response.content.decode())

    def test_an_extension_card_appears_on_the_dashboard(self):
        from repanier.extensions import Card

        def map_card(request, context):  # pragma: no cover - trivial markup
            return "<div id='my-extension-map'>MAP</div>"

        extension = StubAppConfig(
            name="map_extension",
            repanier_ready=lambda: None,
            repanier_cards=[
                Card(
                    id="map",
                    kind="feature",
                    category="preparation",
                    renderer=map_card,
                )
            ],
        )
        self.client.force_login(self.staff)
        with mock.patch(
            "django.apps.apps.get_app_configs", return_value=[extension]
        ):
            response = self.client.get(reverse("repanier:dashboard"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("<div id='my-extension-map'>MAP</div>", html)
        self.assertIn('data-card-category="preparation"', html)
        # The extension card is framed like the core dashboard cards
        # (colored line included).
        self.assertIn('<div class="dashboard-card level-info">', html)
        # The card lands inside the matching core section of the dashboard
        # (the orders/preparation section comes after the alerts box).
        self.assertGreater(
            html.index('data-card-category="preparation"'),
            html.index("dashboard-alerts"),
        )

    def test_an_extension_memo_card_appears_on_the_reports_screen(self):
        from repanier.extensions import Card

        def report_card(request, context):  # pragma: no cover - trivial markup
            # An interactive memo card: form, selector, export button.
            return (
                "<form id='my-report-form'>"
                "<select name='period'><option>2026</option></select>"
                "<button name='download'>EXPORT</button></form>"
            )

        def bad_feature(request, context):  # pragma: no cover - must be rejected
            return "<div>SHOULD-NOT-RENDER</div>"

        extension = StubAppConfig(
            name="report_extension",
            repanier_ready=lambda: None,
            repanier_cards=[
                Card(
                    id="r",
                    kind="memo",
                    category="catalog",
                    screen="reports",
                    renderer=report_card,
                ),
                Card(
                    id="bad",
                    kind="feature",
                    category="catalog",
                    screen="reports",
                    renderer=bad_feature,
                ),
            ],
        )
        self.client.force_login(self.staff)
        with mock.patch(
            "django.apps.apps.get_app_configs", return_value=[extension]
        ):
            with self.assertLogs("repanier.extensions", level="ERROR"):
                response = self.client.get(reverse("repanier:accounting_exports"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        # The interactive memo card joins the existing cards of the matching
        # export section (catalog), inside the reports screen.
        self.assertIn("<form id='my-report-form'>", html)
        self.assertIn('data-card-screen="reports"', html)
        self.assertIn('data-card-category="catalog"', html)
        # The extension card is framed like the core reports panels.
        self.assertIn('<div class="ae-panel">', html)
        # The extension grid keeps the same gap as the core cards of the
        # section (the spacing rule ships inline with the screen).
        self.assertIn(".ae-section .extension-cards", html)
        self.assertGreater(
            html.index('data-card-category="catalog"'),
            html.index('<section class="ae-section">'),
        )
        # The feature card is rejected by the reports rule: logged, not rendered.
        self.assertNotIn("SHOULD-NOT-RENDER", html)


class MenuHookTest(TestCase):
    """The repanier_menu hook: an extension contributes (label, url)
    entries to the Manage menu of the toolbar."""

    def test_menu_items_are_collected_in_installed_order(self):
        requests_seen = []

        def menu_a(request):
            requests_seen.append(request)
            return [("Extension A", "/extension-a/")]

        def menu_b(request):
            return [("Extension B", "/extension-b/")]

        extension_a = StubAppConfig(
            name="extension_a", repanier_ready=lambda: None, repanier_menu=menu_a
        )
        extension_b = StubAppConfig(
            name="extension_b", repanier_ready=lambda: None, repanier_menu=menu_b
        )
        plain_app = StubAppConfig(name="django.contrib.admin")
        request = SimpleNamespace(user=None)
        with mock.patch(
            "django.apps.apps.get_app_configs",
            return_value=[plain_app, extension_a, extension_b],
        ):
            from repanier import extensions

            items = extensions.collect_menu_items(request)
        self.assertEqual(
            items,
            [("Extension A", "/extension-a/"), ("Extension B", "/extension-b/")],
        )
        self.assertEqual(requests_seen, [request])

    def test_no_repanier_menu_attribute_contributes_nothing(self):
        plain_extension = StubAppConfig(name="quiet", repanier_ready=lambda: None)
        with mock.patch(
            "django.apps.apps.get_app_configs", return_value=[plain_extension]
        ):
            from repanier import extensions

            self.assertEqual(extensions.collect_menu_items(None), [])

    def test_a_broken_menu_is_logged_and_skipped(self):
        def broken(request):
            raise RuntimeError("boom")

        working_extension = StubAppConfig(
            name="quiet",
            repanier_ready=lambda: None,
            repanier_menu=lambda request: [("Quiet", "/quiet/")],
        )
        broken_extension = StubAppConfig(
            name="broken", repanier_ready=lambda: None, repanier_menu=broken
        )
        with mock.patch(
            "django.apps.apps.get_app_configs",
            return_value=[broken_extension, working_extension],
        ):
            from repanier import extensions

            items = extensions.collect_menu_items(None)
        self.assertEqual(items, [("Quiet", "/quiet/")])


class GroupPermissionsHookTest(TestCase):
    """The repanier_group_permissions / repanier_permission_apps hooks:
    extensions contribute Django auth permissions to the core groups,
    fail-soft (a broken extension is logged and skipped)."""

    def _patch_registry(self, *configs):
        return mock.patch(
            "django.apps.apps.get_app_configs", return_value=list(configs)
        )

    def _some_permission(self):
        from django.contrib.auth.models import Permission

        return Permission.objects.filter(content_type__app_label="repanier").first()

    def test_no_extension_contributes_nothing(self):
        plain_app = StubAppConfig(name="django.contrib.admin")
        with self._patch_registry(plain_app):
            from repanier import extensions

            self.assertEqual(extensions.group_permissions("repanier"), [])

    def test_callable_hook_contributes_permissions_for_the_group(self):
        from django.contrib.auth.models import Permission

        perm = self._some_permission()
        seen_groups = []

        def hook(group_name):
            seen_groups.append(group_name)
            return Permission.objects.filter(pk=perm.pk)

        extension = StubAppConfig(
            name="my_extension",
            repanier_ready=lambda: None,
            repanier_group_permissions=hook,
        )
        with self._patch_registry(extension):
            from repanier import extensions

            collected = extensions.group_permissions("repanier")
        self.assertEqual(collected, [perm])
        self.assertEqual(seen_groups, ["repanier"])

    def test_callable_hook_may_return_none_for_an_unconcerned_group(self):
        extension = StubAppConfig(
            name="my_extension",
            repanier_ready=lambda: None,
            repanier_group_permissions=lambda group_name: None,
        )
        with self._patch_registry(extension):
            from repanier import extensions

            self.assertEqual(extensions.group_permissions("webmaster"), [])

    def test_app_scope_declaration_resolves_to_the_app_permissions(self):
        extension = StubAppConfig(
            name="my_extension",
            repanier_ready=lambda: None,
            repanier_permission_apps=("repanier",),
        )
        with self._patch_registry(extension):
            from repanier import extensions

            collected = extensions.group_permissions("repanier")
        self.assertTrue(collected)
        self.assertEqual(
            {p.content_type.app_label for p in collected}, {"repanier"}
        )

    def test_a_raising_hook_is_logged_and_does_not_block_the_others(self):
        perm = self._some_permission()

        def broken(group_name):
            raise RuntimeError("boom")

        broken_extension = StubAppConfig(
            name="broken",
            repanier_ready=lambda: None,
            repanier_group_permissions=broken,
        )
        working_extension = StubAppConfig(
            name="working",
            repanier_ready=lambda: None,
            repanier_group_permissions=lambda group_name: [perm],
        )
        with self._patch_registry(broken_extension, working_extension):
            with self.assertLogs("repanier.extensions", level="ERROR"):
                from repanier import extensions

                collected = extensions.group_permissions("repanier")
        self.assertEqual(collected, [perm])

    def test_an_invalid_return_value_is_logged_and_skipped(self):
        extension = StubAppConfig(
            name="my_extension",
            repanier_ready=lambda: None,
            repanier_group_permissions=lambda group_name: ["not-a-permission"],
        )
        with self._patch_registry(extension):
            with self.assertLogs("repanier.extensions", level="ERROR"):
                from repanier import extensions

                collected = extensions.group_permissions("repanier")
        self.assertEqual(collected, [])

    def test_contributions_are_deduplicated(self):
        perm = self._some_permission()
        first = StubAppConfig(
            name="first",
            repanier_ready=lambda: None,
            repanier_group_permissions=lambda group_name: [perm],
        )
        second = StubAppConfig(
            name="second",
            repanier_ready=lambda: None,
            repanier_permission_apps=("repanier",),
        )
        with self._patch_registry(first, second):
            from repanier import extensions

            collected = extensions.group_permissions("repanier")
        self.assertEqual(len(collected), len({p.id for p in collected}))
        self.assertIn(perm, collected)


class ParseExtensionAppsShortNameTest(TestCase):
    """parse_extension_apps accepts plain app names next to fully
    qualified app config paths, and raises an explicit ValueError when a
    short name is not importable or is ambiguous."""

    def _fake_app_module(self, name, config_classes):
        import sys
        import types


        module = types.ModuleType(name)
        apps_module = types.ModuleType(name + ".apps")
        for cls in config_classes:
            setattr(apps_module, cls.__name__, cls)
        module.apps = apps_module
        sys.modules[name] = module
        sys.modules[name + ".apps"] = apps_module
        self.addCleanup(sys.modules.pop, name, None)
        self.addCleanup(sys.modules.pop, name + ".apps", None)

    def test_fully_qualified_paths_are_kept_as_is(self):
        from repanier.extensions import parse_extension_apps

        self.assertEqual(
            parse_extension_apps("tasks.apps.TasksConfig"),
            ("tasks.apps.TasksConfig",),
        )

    def test_a_short_app_name_resolves_to_its_app_config(self):
        from repanier.extensions import parse_extension_apps

        # "repanier" is a real app of this project with a single
        # AppConfig (repanier.apps.RepanierConfig).
        self.assertEqual(
            parse_extension_apps("repanier"), ("repanier.apps.RepanierConfig",)
        )

    def test_an_unimportable_short_name_raises_a_clear_error(self):
        from repanier.extensions import parse_extension_apps

        with self.assertRaises(ValueError) as ctx:
            parse_extension_apps("no_such_extension_module_xyz")
        self.assertIn("no_such_extension_module_xyz", str(ctx.exception))

    def test_an_ambiguous_short_name_raises_a_clear_error(self):
        from django.apps import AppConfig

        from repanier.extensions import parse_extension_apps

        class FirstConfig(AppConfig):
            name = "fake_amb"

        class SecondConfig(AppConfig):
            name = "fake_amb"

        self._fake_app_module("fake_amb", (FirstConfig, SecondConfig))
        with self.assertRaises(ValueError) as ctx:
            parse_extension_apps("fake_amb")
        self.assertIn("ambiguous", str(ctx.exception))


class IniSettingTest(TestCase):
    """extensions.ini_setting reads the site .ini through the shared
    parser (settings.SITE_INI_CONFIG), falls back cleanly, and
    validate_ini_section warns on unknown keys of an extension section."""

    def _parser(self, section, values):
        import configparser

        parser = configparser.ConfigParser()
        parser.add_section(section)
        for key, value in values.items():
            parser.set(section, key, value)
        return parser

    def test_a_present_key_is_returned(self):
        from repanier import extensions

        parser = self._parser("MY_EXT", {"FEATURE_ON": "yes", "LIMIT": "5"})
        with override_settings(SITE_INI_CONFIG=parser):
            self.assertEqual(extensions.ini_setting("MY_EXT", "FEATURE_ON"), "yes")
            self.assertEqual(extensions.ini_setting("MY_EXT", "LIMIT"), "5")

    def test_a_missing_key_or_section_returns_the_fallback(self):
        from repanier import extensions

        parser = self._parser("MY_EXT", {"FEATURE_ON": "yes"})
        with override_settings(SITE_INI_CONFIG=parser):
            self.assertIsNone(extensions.ini_setting("MY_EXT", "NOPE"))
            self.assertEqual(
                extensions.ini_setting("MY_EXT", "NOPE", fallback="d"), "d"
            )
            self.assertEqual(
                extensions.ini_setting("NO_SECTION", "NOPE", fallback="d"), "d"
            )

    def test_an_empty_parser_returns_the_fallback(self):
        import configparser

        from repanier import extensions

        with override_settings(SITE_INI_CONFIG=configparser.ConfigParser()):
            self.assertEqual(extensions.ini_setting("X", "Y", fallback="d"), "d")

    def test_validate_ini_section_warns_on_unknown_keys(self):
        from repanier import extensions

        parser = self._parser(
            "MY_EXT", {"FEATURE_ON": "yes", "FEATURE_TYPO": "oops"}
        )
        with override_settings(SITE_INI_CONFIG=parser):
            with self.assertLogs("repanier.extensions", level="WARNING") as logs:
                extensions.validate_ini_section("MY_EXT", ("FEATURE_ON",))
        # ConfigParser lowercases the option names: compare case-insensitively.
        self.assertTrue(
            any("feature_typo" in line.lower() for line in logs.output)
        )

    def test_validate_ini_section_is_silent_when_all_keys_are_known(self):
        from repanier import extensions

        parser = self._parser("MY_EXT", {"FEATURE_ON": "yes"})
        with override_settings(SITE_INI_CONFIG=parser):
            # No warning: assertLogs would fail if nothing is logged.
            with self.assertNoLogs("repanier.extensions", level="WARNING"):
                extensions.validate_ini_section("MY_EXT", ("FEATURE_ON",))


class SystemChecksTest(TestCase):
    """The repanier.E001 / repanier.E002 system checks on
    DJANGO_SETTINGS_INSTALLED_EXTENSIONS entries."""

    def _fake_extension_module(self, name, with_ready=True):
        import sys
        import types

        from django.apps import AppConfig

        module = types.ModuleType(name)
        apps_module = types.ModuleType(name + ".apps")

        class FakeConfig(AppConfig):
            pass

        FakeConfig.name = name
        if with_ready:
            FakeConfig.repanier_ready = lambda self: None
        apps_module.FakeConfig = FakeConfig
        module.apps = apps_module
        sys.modules[name] = module
        sys.modules[name + ".apps"] = apps_module
        self.addCleanup(sys.modules.pop, name, None)
        self.addCleanup(sys.modules.pop, name + ".apps", None)
        return name + ".apps.FakeConfig"

    def test_an_unimportable_entry_is_an_E001_error(self):
        from repanier.checks import check_installed_extensions

        with override_settings(
            DJANGO_SETTINGS_INSTALLED_EXTENSIONS=("no_such_ext_xyz.apps.Nope",)
        ):
            errors = check_installed_extensions()
        self.assertEqual([e.id for e in errors], ["repanier.E001"])

    def test_an_entry_without_repanier_ready_is_an_E002_error(self):
        from repanier.checks import check_installed_extensions

        entry = self._fake_extension_module("fake_no_ready", with_ready=False)
        with override_settings(DJANGO_SETTINGS_INSTALLED_EXTENSIONS=(entry,)):
            errors = check_installed_extensions()
        self.assertEqual([e.id for e in errors], ["repanier.E002"])

    def test_a_proper_entry_yields_no_error(self):
        from repanier.checks import check_installed_extensions

        entry = self._fake_extension_module("fake_ok", with_ready=True)
        with override_settings(DJANGO_SETTINGS_INSTALLED_EXTENSIONS=(entry,)):
            self.assertEqual(check_installed_extensions(), [])

    def test_no_entry_yields_no_error(self):
        from repanier.checks import check_installed_extensions

        with override_settings(DJANGO_SETTINGS_INSTALLED_EXTENSIONS=()):
            self.assertEqual(check_installed_extensions(), [])


class RequiresCoreTest(TestCase):
    """The optional repanier_requires_core attribute, verified in
    extensions.ready(): fail-soft, the other extensions still boot."""

    def _patch_registry(self, *configs):
        return mock.patch(
            "django.apps.apps.get_app_configs", return_value=list(configs)
        )

    def test_a_satisfied_callable_requirement_initializes(self):
        extension = StubAppConfig(
            name="my_extension",
            repanier_ready=lambda: None,
            repanier_requires_core=lambda: True,
        )
        with self._patch_registry(extension):
            from repanier import extensions

            self.assertEqual(extensions.ready(), 1)

    def test_an_unsatisfied_callable_requirement_is_logged_and_skipped(self):
        extension = StubAppConfig(
            name="my_extension",
            repanier_ready=lambda: None,
            repanier_requires_core=lambda: False,
        )
        with self._patch_registry(extension):
            with self.assertLogs("repanier.extensions", level="ERROR"):
                from repanier import extensions

                self.assertEqual(extensions.ready(), 0)

    def test_a_version_spec_is_compared_with_the_core_version(self):
        import repanier

        ok = StubAppConfig(
            name="ok_ext",
            repanier_ready=lambda: None,
            repanier_requires_core=">=2.0.0",
        )
        ko = StubAppConfig(
            name="ko_ext",
            repanier_ready=lambda: None,
            repanier_requires_core=">=3.0.0",
        )
        with mock.patch.object(repanier, "__version__", "2.1.0", create=True):
            with self._patch_registry(ko, ok):
                with self.assertLogs("repanier.extensions", level="ERROR"):
                    from repanier import extensions

                    self.assertEqual(extensions.ready(), 1)

    def test_a_version_spec_without_core_version_warns_and_accepts(self):
        import repanier

        extension = StubAppConfig(
            name="my_extension",
            repanier_ready=lambda: None,
            repanier_requires_core=">=2.0.0",
        )
        with mock.patch.object(repanier, "__version__", None, create=True):
            with self._patch_registry(extension):
                with self.assertLogs("repanier.extensions", level="WARNING"):
                    from repanier import extensions

                    self.assertEqual(extensions.ready(), 1)
