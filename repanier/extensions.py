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

``repanier_root_urlpatterns`` / ``repanier_i18n_urlpatterns``
    ``path()`` entries appended to the UNPREFIXED root urlconf
    (``mysite/urls.py`` - e.g. a ``.well-known`` document) and to the
    language-prefixed block (``i18n_patterns``, before the CMS
    catch-all), respectively.

``repanier_middleware``
    A dotted path (or iterable of dotted paths) to middleware classes
    (``MiddlewareMixin`` style). They are chained by the generic
    ``repanier.middleware.extension_middleware``, one entry of the
    core ``MIDDLEWARE`` setting.

``repanier_login_context``
    A callable ``(request) -> dict`` merged into the context of the
    core sign-in screen; the core template renders the generic
    ``login_extra_links`` list.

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

``repanier_group_permissions(group_name)`` / ``repanier_permission_apps``
    The Django auth permissions the extension contributes to the core
    groups (``"repanier"`` / ``"webmaster"``), consumed by
    ``Configuration.init_repanier_group`` / ``init_webmaster_group``.
    Either a callable ``(group_name) -> iterable of Permission | None``
    for fine-grained control, or an iterable of app labels whose whole
    permission set is contributed to each core-managed group. Fail-soft:
    a broken extension is logged and skipped (see ``group_permissions``).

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
EXTENSION_ROOT_URLS_ATTR = "repanier_root_urlpatterns"
EXTENSION_I18N_URLS_ATTR = "repanier_i18n_urlpatterns"
EXTENSION_MIDDLEWARE_ATTR = "repanier_middleware"
EXTENSION_LOGIN_CONTEXT_ATTR = "repanier_login_context"
EXTENSION_CARDS_ATTR = "repanier_cards"
EXTENSION_PANELS_ATTR = "repanier_panels"  # per-task-card hook only (task_item slot)
EXTENSION_MENU_ATTR = "repanier_menu"
EXTENSION_GROUP_PERMISSIONS_ATTR = "repanier_group_permissions"
EXTENSION_PERMISSION_APPS_ATTR = "repanier_permission_apps"
EXTENSION_REQUIRES_CORE_ATTR = "repanier_requires_core"
EXTENSION_GROUP_ADMIN_FIELDS_ATTR = "repanier_group_admin_form_fields"
EXTENSION_GROUP_ADMIN_FORM_CLASS_FIELDS_ATTR = "repanier_group_admin_form_class_fields"
EXTENSION_GROUP_ADMIN_FIELDSETS_ATTR = "repanier_group_admin_fieldsets"
EXTENSION_GROUP_ADMIN_SAVE_ATTR = "repanier_group_admin_save"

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

    ``permission`` is an optional ``callable(request) -> bool``: when
    it returns False for the current request, the core skips the card
    entirely (it is not rendered, not even an empty frame). A broken
    permission callable fails closed: the card is skipped. Use it
    whenever the renderer shows data the current user must not see;
    the renderer itself must still scope its own queries - the hook
    decides whether the card exists, the renderer decides what it
    shows.
    """

    id: str
    kind: str
    category: str
    renderer: object
    order: int = 100
    screen: str = SCREEN_DASHBOARD
    permission: object = None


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
    if entry.permission is not None and not callable(entry.permission):
        logger.error(
            "The card %r of the extension %s has a permission that is not a callable, skipped",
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
    Empty entries and surrounding whitespace are tolerated.

    Each entry is either a fully qualified app config path
    (``tasks.apps.TasksConfig`` - kept as is, full backward
    compatibility) or a plain app name (``tasks``), resolved to the
    single ``AppConfig`` of that app. A short name that cannot be
    imported, or that matches several ``AppConfig`` classes, raises a
    ``ValueError`` with an explicit message: a typo in the site .ini
    must be visible immediately, not silently ignored."""
    if not raw:
        return ()
    return tuple(
        _resolve_extension_app(app.strip())
        for app in raw.split(",")
        if app.strip()
    )


def _resolve_extension_app(entry):
    """Resolve one DJANGO_SETTINGS_INSTALLED_EXTENSIONS entry to an app
    config path. Entries containing a dot are assumed fully qualified
    and returned unchanged."""
    if "." in entry:
        return entry
    import importlib
    import inspect

    from django.apps import AppConfig

    try:
        importlib.import_module(entry)
    except ImportError as exc:
        raise ValueError(
            "DJANGO_SETTINGS_INSTALLED_EXTENSIONS: the extension %r cannot "
            "be imported (%s). Use the fully qualified app config path, "
            "e.g. '%s.apps.<AppConfig>'." % (entry, exc, entry)
        ) from exc
    try:
        apps_module = importlib.import_module(entry + ".apps")
    except ImportError:
        apps_module = None
    configs = []
    if apps_module is not None:
        for _, obj in inspect.getmembers(apps_module, inspect.isclass):
            if (
                issubclass(obj, AppConfig)
                and obj is not AppConfig
                and getattr(obj, "name", None) == entry
            ):
                configs.append(obj)
    if len(configs) > 1:
        raise ValueError(
            "DJANGO_SETTINGS_INSTALLED_EXTENSIONS: the extension name %r is "
            "ambiguous, several AppConfig classes match: %s. Use the fully "
            "qualified path of one of them."
            % (entry, ", ".join("%s.%s" % (c.__module__, c.__name__) for c in configs))
        )
    if len(configs) == 1:
        config = configs[0]
        return "%s.%s" % (config.__module__, config.__name__)
    # No apps module or no AppConfig: the plain app name is still valid
    # for Django (default AppConfig); the system check flags it when it
    # lacks repanier_ready.
    return entry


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
            _check_core_requirement(config)
            getattr(config, EXTENSION_READY_ATTR)()
            initialized += 1
        except Exception:
            logger.exception(
                "The repanier extension %s failed to initialize", config.name
            )
    return initialized


def _check_core_requirement(config):
    """Verify the optional ``repanier_requires_core`` attribute of an
    extension: either a callable returning a bool, or a string spec
    (">=x.y", ">x.y", "==x.y", ...) compared with the core
    ``__version__`` when the core exposes one. An unsatisfied or
    unverifiable requirement raises (caught by ``ready()``: the
    extension is skipped, the boot of the others continues)."""
    requirement = getattr(config, EXTENSION_REQUIRES_CORE_ATTR, None)
    if requirement is None:
        return
    if callable(requirement):
        satisfied = bool(requirement())
    elif isinstance(requirement, str):
        import repanier

        core_version = getattr(repanier, "__version__", None)
        if core_version is None:
            logger.warning(
                "The extension %s requires core %r but the core exposes no "
                "__version__: requirement not verifiable, accepted",
                config.name,
                requirement,
            )
            return
        satisfied = _version_satisfies(core_version, requirement)
    else:
        raise TypeError(
            "repanier_requires_core of %s must be a callable or a version "
            "spec string, got %r" % (config.name, requirement)
        )
    if not satisfied:
        raise RuntimeError(
            "The extension %s requires core %r, the core does not satisfy "
            "it: the extension is not initialized" % (config.name, requirement)
        )


def _version_satisfies(version, spec):
    """Minimal "<op><version>" check (ops: >=, >, ==, <=, <), versions
    compared as integer tuples ("2.0.1" -> (2, 0, 1))."""
    import re

    match = re.match(r"^(>=|<=|==|>|<)?\s*([0-9]+(?:\.[0-9]+)*)$", spec.strip())
    if not match:
        raise ValueError("Invalid core version spec %r" % spec)
    op = match.group(1) or "=="
    expected = tuple(int(p) for p in match.group(2).split("."))
    current = tuple(int(p) for p in version.split("."))
    pad = max(len(current), len(expected))
    current += (0,) * (pad - len(current))
    expected += (0,) * (pad - len(expected))
    return {
        ">=": current >= expected,
        ">": current > expected,
        "==": current == expected,
        "<=": current <= expected,
        "<": current < expected,
    }[op]


def ini_setting(section, key, fallback=None):
    """One key of a section of the site ``.ini``, read through the
    parser already loaded by the settings module
    (``settings.SITE_INI_CONFIG``). When that parser is absent (tests,
    alternative settings modules), the site ``.ini`` is read directly
    from ``settings.PROJECT_DIR``. Any problem falls back to
    ``fallback`` - an extension never breaks on a missing key or file.
    """
    from django.conf import settings

    parser = getattr(settings, "SITE_INI_CONFIG", None)
    if parser is None:
        import configparser

        parser = configparser.ConfigParser()
        try:
            parser.read(
                settings.PROJECT_DIR
                / (settings.DJANGO_SETTINGS_SITE_NAME + ".ini"),
                encoding="utf-8",
            )
        except Exception:  # noqa: BLE001 - any ini problem -> fallback
            return fallback
    try:
        if parser.has_option(section, key):
            return parser.get(section, key)
    except Exception:  # noqa: BLE001 - defensive: parser without the section
        pass
    return fallback


def validate_ini_section(section, known_keys):
    """Typo guard: log a warning for every key of the ini ``section``
    that is not in ``known_keys`` (compared case-insensitively, like
    ConfigParser). Call it once at extension import, never per request.
    """
    from django.conf import settings

    parser = getattr(settings, "SITE_INI_CONFIG", None)
    if parser is None or not parser.has_section(section):
        return
    known = {k.lower() for k in known_keys}
    for key in parser[section]:
        if key.lower() not in known:
            logger.warning(
                "The ini section [%s] of the site contains the unknown key "
                "%r (known keys: %s) - typo?",
                section,
                key,
                ", ".join(sorted(known_keys)),
            )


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


def collect_root_urlpatterns():
    """The url patterns contributed by the extensions to the UNPREFIXED
    root urlconf (``mysite/urls.py``), e.g. a ``.well-known`` document.
    Concatenated in INSTALLED_APPS order; a root pattern of an extension
    can only match a path no core route claims."""
    patterns = []
    for config in iter_extensions():
        patterns.extend(getattr(config, EXTENSION_ROOT_URLS_ATTR, ()) or ())
    return patterns


def collect_i18n_urlpatterns():
    """The url patterns contributed by the extensions to the
    language-prefixed side of the root urlconf (the ``i18n_patterns``
    block of ``mysite/urls.py``), appended BEFORE the CMS catch-all
    so an extension route is reachable at ``/<lang>/<path>``."""
    patterns = []
    for config in iter_extensions():
        patterns.extend(getattr(config, EXTENSION_I18N_URLS_ATTR, ()) or ())
    return patterns


def extension_middlewares():
    """The middleware CLASSES contributed by the extensions
    (``repanier_middleware``: a dotted path or an iterable of dotted
    paths, ``MiddlewareMixin`` style - ``__init__(get_response)`` then
    ``__call__(request)``). They are chained by
    ``repanier.middleware.extension_middleware`` in INSTALLED_APPS
    order. Fail-soft: a path that does not import is logged and skipped."""
    from django.utils.module_loading import import_string

    classes = []
    for config in iter_extensions():
        declared = getattr(config, EXTENSION_MIDDLEWARE_ATTR, None) or ()
        if isinstance(declared, str):
            declared = (declared,)
        for dotted in declared:
            try:
                middleware_class = import_string(dotted)
            except Exception:
                logger.exception(
                    "The middleware %r of the extension %s could not be imported, skipped",
                    dotted,
                    config.name,
                )
                continue
            if callable(middleware_class):
                classes.append(middleware_class)
            else:
                logger.error(
                    "The extension %s contributed %r to repanier_middleware: not a class, skipped",
                    config.name,
                    dotted,
                )
    return classes


def login_context(request):
    """The extra context entries contributed by the extensions to the
    sign-in screen (``repanier_login_context(request) -> dict``), merged
    in INSTALLED_APPS order. The core template renders the generic
    ``login_extra_links`` list (``label``/``url`` dicts); an extension
    owns entirely when its entries appear. Fail-soft, like every hook."""
    context = {}
    for config in iter_extensions():
        hook = getattr(config, EXTENSION_LOGIN_CONTEXT_ATTR, None)
        if not callable(hook):
            continue
        try:
            contributed = hook(request) or {}
            if isinstance(contributed, dict):
                context.update(contributed)
            else:
                logger.error(
                    "The login context hook of the extension %s returned %r: not a dict, skipped",
                    config.name,
                    contributed,
                )
        except Exception:
            logger.exception(
                "The login context hook of the extension %s failed", config.name
            )
    return context


def group_admin_form_class_fields(form_class, group=None):
    """Let extensions DECLARE extra fields on the group admin form CLASS
    (``form_class.base_fields``), before the admin validates the fieldsets
    against the form class.

    Hook: ``repanier_group_admin_form_class_fields(form_class, group)``.
    Fail-soft, like every hook."""
    for config in iter_extensions():
        hook = getattr(config, EXTENSION_GROUP_ADMIN_FORM_CLASS_FIELDS_ATTR, None)
        if not callable(hook):
            continue
        try:
            hook(form_class, group)
        except Exception:
            logger.exception(
                "The group admin form class fields hook of the extension %s failed",
                config.name,
            )


def group_admin_form_fields(form, group=None):
    """Let extensions configure extra fields on a group admin form
    INSTANCE (choices, initial...).

    Hook: ``repanier_group_admin_form_fields(form, group)`` on the
    extension AppConfig. Fail-soft, like every hook."""
    for config in iter_extensions():
        hook = getattr(config, EXTENSION_GROUP_ADMIN_FIELDS_ATTR, None)
        if not callable(hook):
            continue
        try:
            hook(form, group)
        except Exception:
            logger.exception(
                "The group admin form fields hook of the extension %s failed",
                config.name,
            )


def group_admin_fieldsets(request, fields, group=None):
    """Let extensions append their extra field names to the basic
    fieldset of the group admin (``repanier_group_admin_fieldsets(request,
    fields, group)`` - ``fields`` is the mutable list). Fail-soft."""
    for config in iter_extensions():
        hook = getattr(config, EXTENSION_GROUP_ADMIN_FIELDSETS_ATTR, None)
        if not callable(hook):
            continue
        try:
            hook(request, fields, group)
        except Exception:
            logger.exception(
                "The group admin fieldsets hook of the extension %s failed",
                config.name,
            )


def group_admin_save(request, group, form, change):
    """Let extensions persist their extra group admin fields
    (``repanier_group_admin_save(request, group, form, change)``).
    Fail-soft."""
    for config in iter_extensions():
        hook = getattr(config, EXTENSION_GROUP_ADMIN_SAVE_ATTR, None)
        if not callable(hook):
            continue
        try:
            hook(request, group, form, change)
        except Exception:
            logger.exception(
                "The group admin save hook of the extension %s failed", config.name
            )


def group_permissions(group_name):
    """The ``Permission`` objects contributed by the extensions for the
    auth ``group_name`` (``"repanier"`` / ``"webmaster"``), in
    INSTALLED_APPS order, deduplicated by id.

    Two declaration styles, per extension:

    - ``repanier_group_permissions(group_name)``: a callable returning a
      ``QuerySet`` or any iterable of ``Permission`` (or ``None`` when the
      group does not concern the extension). Fine-grained: the extension
      sees the group name and decides.
    - ``repanier_permission_apps``: an iterable of app labels; the core
      resolves it to every ``Permission`` of those apps and contributes
      them to each core-managed group. Coarse but sufficient for the
      common case "my models' permissions belong to the management team".

    Fail-soft, like every other hook: a raising callable, an invalid
    return value or a not-yet-migrated database is logged and skipped -
    one broken extension never blocks the group initialization of the
    core or of the other extensions.
    """
    from django.contrib.auth.models import Permission
    from django.db import DatabaseError

    collected = []
    seen_ids = set()

    def _add(permission, extension_name):
        if not isinstance(permission, Permission):
            logger.error(
                "The extension %s contributed %r to the permissions of the group %r: not a Permission, skipped",
                extension_name,
                permission,
                group_name,
            )
            return
        if permission.id in seen_ids:
            return
        seen_ids.add(permission.id)
        collected.append(permission)

    for config in iter_extensions():
        hook = getattr(config, EXTENSION_GROUP_PERMISSIONS_ATTR, None)
        try:
            if callable(hook):
                contributed = hook(group_name)
                if contributed is None:
                    continue
                for permission in contributed:
                    _add(permission, config.name)
                continue
            app_labels = getattr(config, EXTENSION_PERMISSION_APPS_ATTR, None) or ()
            for permission in Permission.objects.filter(
                content_type__app_label__in=list(app_labels)
            ):
                _add(permission, config.name)
        except DatabaseError:
            # Fresh install / migrate in progress: the auth tables may not
            # exist yet. The groups are re-initialized at the next boot.
            logger.warning(
                "The permissions of the group %r could not be collected from the extension %s: database not ready",
                group_name,
                config.name,
            )
        except Exception:
            logger.exception(
                "The permission hook of the extension %s failed for the group %r",
                config.name,
                group_name,
            )
    return collected
