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

``repanier_panels``
    A dict of UI-slot -> panels contributed to a core screen, rendered
    by the ``{% extension_panels "slot" %}`` template tag (see
    ``repanier/templatetags/extension_tags.py``). A panel is a template
    name or a ``callable(request, context)`` returning safe html.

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

from django.apps import apps as django_apps

logger = logging.getLogger(__name__)

EXTENSION_READY_ATTR = "repanier_ready"
EXTENSION_URLS_ATTR = "repanier_urlpatterns"
EXTENSION_PANELS_ATTR = "repanier_panels"
EXTENSION_MENU_ATTR = "repanier_menu"

CORE_APP_NAME = "repanier"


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
    core (``"dashboard"``, ``"accounting_exports"``).

    An extension declares them in its AppConfig::

        repanier_panels = {
            "dashboard": [
                "my_extension/map.html",          # a template name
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
