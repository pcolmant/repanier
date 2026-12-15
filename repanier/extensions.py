"""The extension boundary of Repanier.

An extension is a regular Django app - possibly a separate, private
package - listed in ``INSTALLED_APPS`` (per-site, through the ``.ini``
settings). The AppConfig of an extension declares itself by exposing
two optional attributes:

``repanier_ready()``
    Called once by ``RepanierConfig.ready()``, after the core signals
    are registered and the database is up. Register signal receivers,
    schedules or side features here. The call runs on every management
    command too (migrate, collectstatic...): it must be idempotent and
    must not fail when the tables of the extension are not there yet.

``repanier_urlpatterns``
    A sequence of ``path()`` entries, appended at the end of the
    repanier urlconf - after every core route, so an extension can
    never shadow the core. Give the extension its own namespace with
    ``include((...), namespace=...)`` when it needs reverse() names.

``repanier_cards``
    A sequence of ``repanier.extensions.Card`` entries contributed to
    the core screens. The core owns the placement: cards are grouped by
    their ``screen`` (``"dashboard"`` or ``"reports"``) and their
    ``category`` (a closed taxonomy, see ``CARD_CATEGORIES``), and
    rendered by the ``{% extension_cards "..." %}`` /
    ``{% extension_card_section "..." %}`` template tags (see
    ``repanier/templatetags/extension_tags.py``). A card declares no
    placement itself, only a ``kind`` (``"feature"`` full width or
    ``"memo"`` compact - on the reports screen only ``"memo"`` cards,
    possibly interactive, are accepted), a renderer (a template name or
    a ``callable(request, context)`` returning safe html) and an
    ``order``.

``repanier_menu(request)``
    An optional callable returning a list of ``(label, url)`` entries
    appended to the "Manage" menu of the django CMS toolbar, before the
    user settings. The extension owns the visibility logic: return an
    empty list when the current user must not see the entries.

Extensions never edit the core modules (models/, admin/, task/, xlsx/,
tools.py). They may read the core models, listen to the Django model
signals, and ask for a new hook when a flow needs one. New core
business logic lands in ``repanier/services/`` instead of the big
modules.

This module holds no mutable global state: the installed apps registry
is the single source of truth, and every function re-reads it.
"""
import logging
from dataclasses import dataclass

from django.apps import apps as django_apps

logger = logging.getLogger(__name__)

EXTENSION_READY_ATTR = "repanier_ready"
EXTENSION_URLS_ATTR = "repanier_urlpatterns"
EXTENSION_CARDS_ATTR = "repanier_cards"
EXTENSION_PANELS_ATTR = "repanier_panels"  # per-task-card hook only (task_item slot)
EXTENSION_MENU_ATTR = "repanier_menu"

CORE_APP_NAME = "repanier"

# The closed card taxonomy, owned by the core. Extensions pick a screen
# and a business category, never a placement.
CARD_KIND_FEATURE = "feature"  # full-width card
CARD_KIND_MEMO = "memo"  # compact card, grid (the only kind on reports)
CARD_KINDS = (CARD_KIND_FEATURE, CARD_KIND_MEMO)

SCREEN_DASHBOARD = "dashboard"
SCREEN_REPORTS = "reports"
CARD_SCREENS = (SCREEN_DASHBOARD, SCREEN_REPORTS)

CARD_CATEGORIES = (
    "alerts",
    "catalog",
    "preparation",
    "finance",
    "analysis",
    "members",
    "group",
)


@dataclass(frozen=True)
class Card:
    """An immutable card contributed by an extension.

    ``screen`` targets a core screen (``"dashboard"`` by default,
    ``"reports"`` for the reports / lists screen). ``category`` is one
    of the closed ``CARD_CATEGORIES``. ``renderer`` is a template name
    (rendered with the screen context, the template ships in the
    extension) or a ``callable(request, context)`` returning
    already-safe html - on the reports screen the memo card may carry
    full interactive html (forms, selectors, export buttons).
    ``order`` sorts the cards of a category (default 100, ties broken
    by ``id``).
    """

    id: str
    kind: str
    category: str
    renderer: object
    order: int = 100
    screen: str = SCREEN_DASHBOARD


def _validate_card(entry, extension_name):
    """Return the Card when valid, None (and log an error) otherwise:
    an invalid card never breaks the screen of the core."""
    if not isinstance(entry, Card):
        logger.error(
            "The extension %s contributed %r to repanier_cards: not a Card, skipped",
            extension_name,
            entry,
        )
        return None
    if entry.kind not in CARD_KINDS:
        logger.error(
            "The card %r of the extension %s has an unknown kind %r (expected one of %s), skipped",
            entry.id,
            extension_name,
            entry.kind,
            ", ".join(CARD_KINDS),
        )
        return None
    if entry.category not in CARD_CATEGORIES:
        logger.error(
            "The card %r of the extension %s has an unknown category %r (expected one of %s), skipped",
            entry.id,
            extension_name,
            entry.category,
            ", ".join(CARD_CATEGORIES),
        )
        return None
    if entry.screen not in CARD_SCREENS:
        logger.error(
            "The card %r of the extension %s has an unknown screen %r (expected one of %s), skipped",
            entry.id,
            extension_name,
            entry.screen,
            ", ".join(CARD_SCREENS),
        )
        return None
    if entry.screen == SCREEN_REPORTS and entry.kind != CARD_KIND_MEMO:
        logger.error(
            "The card %r of the extension %s targets the reports screen with kind %r: only %r cards are allowed there, skipped",
            entry.id,
            extension_name,
            entry.kind,
            CARD_KIND_MEMO,
        )
        return None
    if not callable(entry.renderer) and not isinstance(entry.renderer, str):
        logger.error(
            "The card %r of the extension %s has a renderer that is neither a template name nor a callable, skipped",
            entry.id,
            extension_name,
        )
        return None
    return entry


def cards(screen, category):
    """The validated cards contributed by the extensions for a category
    of a screen (``screen`` in ``CARD_SCREENS``, ``category`` in
    ``CARD_CATEGORIES``), sorted by (order, id), in INSTALLED_APPS
    order for equal keys. An unknown screen or category is logged and
    yields no card; invalid or duplicate cards are logged and skipped."""
    if screen not in CARD_SCREENS:
        logger.error(
            "Unknown repanier card screen %r (expected one of %s)",
            screen,
            ", ".join(CARD_SCREENS),
        )
        return []
    if category not in CARD_CATEGORIES:
        logger.error(
            "Unknown repanier card category %r (expected one of %s)",
            category,
            ", ".join(CARD_CATEGORIES),
        )
        return []
    collected = []
    seen_ids = set()
    for config in iter_extensions():
        contributed = getattr(config, EXTENSION_CARDS_ATTR, None) or ()
        for entry in contributed:
            card = _validate_card(entry, config.name)
            if card is None or card.screen != screen or card.category != category:
                continue
            if card.id in seen_ids:
                logger.error(
                    "The card id %r is contributed twice for the screen %s / category %s (extension %s), the duplicate is skipped",
                    card.id,
                    screen,
                    category,
                    config.name,
                )
                continue
            seen_ids.add(card.id)
            collected.append(card)
    return sorted(collected, key=lambda card: (card.order, card.id))


def parse_extension_apps(raw):
    """Parse the comma-separated DJANGO_SETTINGS_INSTALLED_EXTENSIONS
    value of the site ``.ini`` into a tuple of app config paths.
    Empty entries and surrounding whitespace are tolerated."""
    if not raw:
        return ()
    return tuple(app.strip() for app in raw.split(",") if app.strip())


def iter_extensions():
    """Yield the AppConfig of every installed Repanier extension.

    Discovery is by convention: an installed app is an extension when
    its AppConfig exposes a callable ``repanier_ready``. The core app
    itself is never an extension.
    """
    for config in django_apps.get_app_configs():
        if config.name == CORE_APP_NAME:
            continue
        if callable(getattr(config, EXTENSION_READY_ATTR, None)):
            yield config


def panels(slot):
    """The panels contributed by the extensions for a UI slot of the
    core. Only the per-task-card slot ``"task_item"`` is wired today
    (``repanier/display_task.html``): the dashboard and reports screens
    use the closed card taxonomy (``cards()``) instead.

    An extension declares them in its AppConfig::

        repanier_panels = {
            "task_item": [
                "my_extension/button.html",      # a template name
                my_callable,                      # (request, context) -> safe html
            ],
        }

    Returns the entries of every extension in INSTALLED_APPS order.
    """
    collected = []
    for config in iter_extensions():
        contributed = getattr(config, EXTENSION_PANELS_ATTR, None) or {}
        collected.extend(contributed.get(slot, ()) or ())
    return collected


def ready():
    """Initialize the extensions, one broken extension never blocking
    the boot of the core. Returns the number of initialized extensions.
    """
    initialized = 0
    for config in iter_extensions():
        try:
            getattr(config, EXTENSION_READY_ATTR)()
            initialized += 1
        except Exception:
            logger.exception(
                "The repanier extension %s failed to initialize", config.name
            )
    return initialized


def collect_menu_items(request):
    """The (label, url) entries contributed by the extensions to the
    "Manage" menu of the toolbar, in the order of INSTALLED_APPS. A
    broken extension is logged and skipped: one broken extension never
    breaking the toolbar."""
    items = []
    for config in iter_extensions():
        menu = getattr(config, EXTENSION_MENU_ATTR, None)
        if menu is None:
            continue
        try:
            items.extend(menu(request) or ())
        except Exception:
            logger.exception(
                "The repanier menu of the extension %s failed", config.name
            )
    return items


def collect_urlpatterns():
    """The url patterns contributed by the extensions, concatenated in
    the order of INSTALLED_APPS. Kept after the core routes."""
    patterns = []
    for config in iter_extensions():
        patterns.extend(getattr(config, EXTENSION_URLS_ATTR, ()) or ())
    return patterns
