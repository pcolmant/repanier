# Repanier extension boundary

This note is the architecture rule for adding features to Repanier
without growing the big core files. It applies to contributors of the
open-source core and to private per-site extensions alike.

## What must stay stable (the protected core)

The flows below are tested and in production. Do not extend them by
editing their files; change them only for a fix, with tests:

| Zone | Files |
|---|---|
| Permanence and order cycle | `models/permanence.py`, `task/task_order.py`, `admin/permanence_in_preparation.py` |
| Cash register and invoicing | `admin/permanence_done.py`, `models/invoice.py`, `accounting_closing.py` |
| Catalogue | `models/product.py`, `admin/product.py`, `product_matching.py` |
| Orders | `models/offeritem.py`, `models/purchase.py`, `views/order_*.py` |
| Exports | `xlsx/` (all modules write through `export_tools.set_cell_value`) |
| Toolbox | `tools.py` (frozen: new helpers go to `repanier/services/`) |

The stable read-only contracts an extension may rely on:

- the models and their Django signals (`pre_save`, `post_save`,
  `post_delete`...) — see `repanier/signals/` for the receiver style;
- `AccountingPolicy` (`accounting_policy.py`): `accounting_mode()`,
  `use_groups()`, `use_invoice_by_basket()`, `use_deposits()`,
  `use_mobile_preparation()`, `manage_accounting()` — how a feature
  adapts to the site configuration, never the mutable
  `repanier.apps.REPANIER_SETTINGS_*` globals;
- the urlconf of the core (`repanier/urls.py`, namespace `repanier`);
- the template tags of `repanier_tags.py` and the `repanier_settings`
  context processor.

## What an extension is

An extension is a regular Django app — a directory inside the project
or a separate installable package, possibly private — listed in
`INSTALLED_APPS`. `INSTALLED_APPS` is driven by the per-site `.ini`
settings, so enabling an extension per site is a settings change, not
a code change.

The `AppConfig` of the app declares itself a Repanier extension by
exposing a callable `repanier_ready` (that callable alone is the
discovery convention — see `repanier/extensions.py:iter_extensions`),
plus these optional members:

```python
# my_extension/apps.py
from django.apps import AppConfig


class MyExtensionConfig(AppConfig):
    name = "my_extension"
    verbose_name = "My extension"

    def repanier_ready(self):
        # Called once at start-up, after the core signals are
        # registered and the database is up. Idempotent, and it must
        # not fail when the tables are not migrated yet: it runs on
        # every management command too (migrate, collectstatic...).
        from django.db.models.signals import post_save
        from repanier.models.permanence import Permanence

        post_save.connect(self.on_permanence_saved, sender=Permanence)

    def on_permanence_saved(self, sender, instance, **kwargs):
        ...

    repanier_urlpatterns = (
        # Appended AFTER the core routes: an extension can never
        # shadow a core url. Give the extension its own namespace
        # with include((...), namespace=...) when it needs names.
    )

    repanier_root_urlpatterns = (
        # Appended to the UNPREFIXED root urlconf (mysite/urls.py),
        # e.g. a .well-known document: path(".well-known/x.json", ...).
    )

    repanier_i18n_urlpatterns = (
        # Appended to the language-prefixed block (i18n_patterns of
        # mysite/urls.py), BEFORE the CMS catch-all: the extension
        # routes are reachable at /<lang>/<path>.
    )

    repanier_middleware = (
        # Dotted paths to MiddlewareMixin-style classes, chained by
        # the core dispatcher repanier.middleware.extension_middleware
        # (the single core MIDDLEWARE entry the extensions share).
        "my_extension.middleware.MyMiddleware",
    )

    def repanier_login_context(self, request):
        # Extra context of the core sign-in screen, merged in
        # INSTALLED_APPS order; the core template renders the generic
        # login_extra_links list ({label, url} dicts).
        return {"login_extra_links": []}

    repanier_cards = (
        # Cards contributed to the closed taxonomy of the core, rendered
        # by {% extension_cards "..." %} / {% extension_card_section "..." %}.
        # The core owns the placement: a card declares its target screen
        # (screen="dashboard" by default, or "reports" for the reports /
        # lists screen) and its business category, never a placement.
        # The renderer is a template name (rendered with the screen
        # context, the template ships in the extension) or a callable
        # (request, context) returning safe html. On screen="reports"
        # only kind="memo" cards are accepted, and they may carry full
        # interactive html (forms, selectors, export buttons).
        Card(
            id="tour-map",
            kind="feature",
            category="preparation",
            renderer="my_extension/map.html",
            order=100,
            screen="dashboard",  # default
        ),
        Card(
            id="quick-export",
            kind="memo",
            category="finance",
            renderer="my_extension/quick_export.html",
            screen="reports",
        ),
    )

    repanier_panels = {
        # Per-task-card hook only: the "task_item" slot is rendered by
        # {% extension_panels "task_item" %} in repanier/display_task.html.
        # An entry is a template name or a callable (request, context) -> safe html.
        "task_item": ["my_extension/task_button.html"],
    }

    def repanier_menu(self, request):
        # Optional (label, url) entries appended to the "Manage" menu of the
        # CMS toolbar (before the user settings). The extension owns the
        # visibility logic: return [] when the current user must not see
        # the entries. A broken extension is logged and skipped.
        if not request.user.is_staff:
            return []
        return [(_("My feature"), reverse("my_extension:home"))]

    repanier_permission_apps = ("my_extension",)
    # Coarse declaration: every permission of the app is contributed to
    # the webmaster, repanier and repanier_admin groups (never to
    # repanier_products). For fine-grained control, expose a callable:
    #
    # def repanier_group_permissions(self, group_name):
    #     from django.contrib.auth.models import Permission
    #     if group_name in ("repanier", "repanier_admin"):
    #         return Permission.objects.filter(
    #             content_type__app_label="my_extension")
    #     return None  # this group does not concern the extension

    # Optional: refuse to initialize on an incompatible core
    # (fail-soft: logged, the other extensions still boot).
    repanier_requires_core = ">=2.0.0"  # or a callable -> bool
```

## The card taxonomy, in plain terms

Think of it as a **grid: two screens (rows) × seven business categories
(columns)**. A card picks one cell of that grid — that is all. It never
picks a position inside the cell; the core owns the layout.

```python
# The closed taxonomy (repanier.extensions):
CARD_SCREENS    = ("dashboard", "reports")
CARD_CATEGORIES = ("alerts", "catalog", "preparation", "finance",
                   "analysis", "members", "group")
# Rule: screen="reports" accepts kind="memo" only.
```

### The final mapping (which cells exist today)

Not every cell of the grid has a place in the core screens yet. The rule
is simple: **a card is rendered only in a cell that exists today** — the
core never creates an empty section just to host extension cards.

| Category (id — title)        | Dashboard section                     | Reports section          |
|------------------------------|---------------------------------------|--------------------------|
| `alerts` — Priority alerts   | the priority-alerts box               | — (not rendered)         |
| `catalog` — Catalog & offer  | — (not rendered)                      | `_catalogue_section`     |
| `preparation` — Orders & preparation | Orders (`order_cards`)        | `_orders_section`        |
| `finance` — Finance & invoicing | Finances (`finance_cards`)       | `_invoicing_section`     |
| `analysis` — Analysis & audit | — (not rendered)                     | `_analysis_section`      |
| `members` — Group members    | Members (`member_cards`)              | — (not rendered)         |
| `group` — Group dynamics     | Group dynamics (`dynamic_cards`)      | — (not rendered)         |

### How each screen renders its cells

- **Dashboard** (`/repanier/dashboard/`): inside the matching core
  section, `{% extension_cards "category" %}` renders the `feature` cards
  full width, then the `memo` cards in a grid, right after the core's own
  cards. An empty category renders nothing at all (no empty container).
  Exception: when the core has no card of its own for a category (e.g. no
  finance card on a site without accounting), the extension cards get a
  standalone `{% extension_card_section "finance" %}` so they are not
  lost.
- **Reports** (`/repanier/admin/accounting-exports/`): each export
  section carries the taxonomy id of its category and renders
  `{% extension_cards section.id screen="reports" %}` after its own
  export cards, so extension cards sit alongside the core export cards
  of the same category.

### Intent

One vocabulary for the whole back-office: the same seven business
categories, with the same ids and titles, on both screens. An extension
thinks in business terms (« this is a finance thing ») instead of layout
terms (« put this widget at the bottom of the page »). The core keeps
full control of the placement, so screens stay consistent as the core
evolves.

### Consequences and limits

- **A card in a cell that does not exist is valid but invisible.** E.g.
  `category="catalog", screen="dashboard"` passes validation yet renders
  nowhere today. Choose the cell that exists: `catalog` belongs to the
  reports screen, `members`/`group`/`alerts` to the dashboard.
- **`reports` accepts `memo` cards only** (compact cards, possibly
  interactive: forms, selectors, export buttons). A `feature` card
  targeting `screen="reports"` is rejected with an explicit error log —
  the reports screen is a list of exports, not a place for full-width
  widgets.
- **Validation is fail-soft**: an invalid card (unknown screen, kind or
  category, duplicate id, bad renderer) is logged and skipped, and a card
  that raises while rendering is logged and skipped. One broken extension
  never breaks a core screen.
- **Adding a new cell is a core change**: create the section in the core
  template/view with the taxonomy id, and cards of that category/screen
  start rendering — no extension change needed.

What Django already gives the extension, with no further plumbing:

- its own models and migrations, its own admin
  (`admin.site.register` on its own models), templates,
  static files, management commands, scheduled jobs;
- every Django signal of the core models, to react to the business
  events (a purchase created, a permanence closed...) without touching
  the core code.

## Access rights and the card grid

Access rights are a separate axis from the card taxonomy: the
`AccountingMode` of the site decides **which data** is shown, the staff
roles decide **which screens and actions** are open. The two combine
into the visibility matrix below.

Four roles are offered in the staff form:

| Role (staff flag) | Effect | Can be combined with |
|---|---|---|
| Member | no management access | — (default) |
| Order manager (`is_order_manager`) | offers in preparation, orders, LUTs, dashboard + reports (catalog/preparation/analysis) | invoice manager |
| Invoice manager (`is_invoice_manager`) | + cash desk, dashboard finance cell, reports finance | order manager |
| Repanier administrator (`is_repanier_admin`) | implies both managers, + staff management, site configuration | — (covers all) |

Every member of the management team also gets **CMS access** (pages,
menus, content): there is no separate webmaster role anymore. The
Django superuser stays above all of this. In `SIMPLE_ORDERS` mode the
invoice-manager choice is not offered (no accounting to manage).

A staff user keeps **all member functions** (ordering, task
registration, logout) in the same session, even with the CMS toolbar
visible. The "sign in as which role" chooser only appears when a
member holds several staff rows.

Visibility matrix (which role sees which cell of the grid):

| Category | Dashboard | Reports | Order mgr | Invoice mgr | Admin | Superuser |
|---|---|---|---|---|---|---|
| `alerts` | alerts box | — | ✓ | ✓ | ✓ | ✓ |
| `catalog` | — | `_catalogue_section` | ✓ | ✓ | ✓ | ✓ |
| `preparation` | Orders | `_orders_section` | ✓ | ✓ | ✓ | ✓ |
| `finance` | Finances | `_invoicing_section` | — | ✓ | ✓ | ✓ |
| `analysis` | — | `_analysis_section` | ✓ | ✓ | ✓ | ✓ |
| `members` | Members | — | ✓ | ✓ | ✓ | ✓ |
| `group` | Group dynamics | — | ✓ | ✓ | ✓ | ✓ |

### Granting Django permissions to the core groups

The core manages the **webmaster** group (CMS access, every permission
except a small blacklist of core/admin apps) and three role-derived
management groups: **repanier** (coordination managers), **repanier_admin**
(Repanier administrators) and **repanier_products** (product encoding
managers — catalog models only). An extension whose models live in their
own app label must be able to add their permissions to these groups
**without the core knowing the extension by name** — the core never
hardcodes an extension app label. Extension permissions are contributed
to **webmaster**, **repanier** and **repanier_admin** — never to
**repanier_products**.

That is the `repanier_group_permissions` / `repanier_permission_apps`
hook, consumed by `Configuration.init_repanier_group()` /
`init_webmaster_group()` through
`repanier.extensions.group_permissions(group_name)`:

- `repanier_permission_apps = ("my_extension",)` — coarse: every
  `Permission` of the listed apps is contributed to the webmaster,
  repanier and repanier_admin groups.
- `def repanier_group_permissions(self, group_name)` — fine-grained: a
  callable returning a `QuerySet` or iterable of `Permission`, or `None`
  when the group does not concern the extension.

The hook is **fail-soft**, like every other extension hook: a raising
callable, an invalid return value (non-`Permission` entries) or a
database that is not migrated yet (initial `migrate`, system `check`)
is logged and skipped — one broken extension never blocks the group
initialization of the core or of the other extensions. Contributions
are deduplicated by permission id, in `INSTALLED_APPS` order. Groups
are re-initialized at every boot (`init_repanier`), so permissions
missing during an initial `migrate` appear at the next start.

## Models, migrations and the database

One instance, one database. An extension never gets its own database:
its tables are created by its migrations in the same PostgreSQL database
as `cms_*`, `filer_*` and `repanier_*`, prefixed by its app label
(`poll_*`, `my_extension_*`...). A database has no license — private
tables living in the database of an open-source instance is the normal
operation of a level-1 extension.

The migration rules of an extension:

- **Its migrations live in its own package** (`my_extension/migrations/`),
  shipped with the extension and shared by every instance. They are NOT
  remapped by `MIGRATION_MODULES`: that setting only remaps the
  per-site migrations of the `repanier` core
  (`repanier/migrations/<site>/`). An extension therefore has one
  migration chain, not one per site.
- **Foreign keys point core-ward only**, referenced as strings
  (`models.ForeignKey("repanier.Customer", ...)`): no circular import,
  and the core stays unaware of the extension. A core model may never
  reference an extension model.
- **Migration dependencies anchor on the whole core chain**: because
  the core migration chains differ per site, depend on
  `("repanier", "__latest__")` rather than on a specific core migration
  name. On a fresh instance this guarantees the core tables exist
  before the extension tables; on an existing instance the dependency
  only keeps the migration graph coherent.
- **A new model is a normal `CreateModel`.** The `SeparateDatabaseAndState`
  wrapper is reserved for *adopting* tables that already exist — e.g.
  when a feature is extracted from the core into an extension: the core
  drops the model from its migration *state* only (the tables and data
  are untouched), and the extension's initial migration re-declares the
  models in state with `Meta.db_table` preserved, so zero bytes move in
  the database and every existing instance keeps its data. This is an
  advanced, carefully planned manoeuvre: back up first, then verify on
  each instance (`showmigrations`, `makemigrations --check --dry-run`)
  before moving to the next one.
- **Deactivating an extension leaves its tables in place** (remove the
  app from `INSTALLED_APPS`): the data survives, the extension can be
  reactivated at any time. Dropping the tables is an explicit decision,
  never a side effect.

## Domain services: the task-domain boundary (`repanier/services/tasks.py`)

Some domains are *activatable*: the core must work with or without them.
The pattern is a **domain service**: the core exposes a lazy-resolved
adapter (`get_task_service()`), the extension registers the real
implementation, and when no extension is installed the core falls back
to a neutral no-op (`NullTaskService`).

Registration (from the extension's `repanier_ready()`, idempotent):

```python
# my_tasks_extension/apps.py
class MyTasksConfig(AppConfig):
    def repanier_ready(self):
        from repanier.services.tasks import register_task_service
        from my_tasks_extension.services import MyTasksService
        register_task_service(MyTasksService())
```

The adapter implements the whole contract of `NullTaskService` in
`repanier/services/tasks.py`: data access (`has_task`,
`roles_by_customer`, `participation_counter`, `dashboard_task_stats`,
`coordinator_boards`, `xlsx_boards`, board duplication/deletion/date
update...), screen entry points (`task_view`, `task_history_view`,
`task_form_ajax` — the core urlconf keeps the URL names and delegates
through `repanier/views/task_dispatch.py`), template renderers
(`render_task_select`, `render_task_display`) and admin hooks
(`task_inline_classes`).

The degradation contract when the domain is inactive: screens 404,
permanence exports stay staff-only, the opening-mail reader filter
loses the "registered for a task" criterion, participation counters and
task summaries return neutral values (`0` / `""` / empty). The core
tests cover both sides: with the extension installed the real adapter
runs, without it the neutral fallback runs (task tests are skipped via
`apps.is_installed(...)`).

The pilot of this pattern is `repanier-tasks` (private package), which
owns `LUT_PermanenceRole` / `PermanenceBoard` (historical `db_table`
preserved — see the adoption rule above), the task screens, the role
admin (with the `WaypointInline` editing the round waypoints directly
on the role detail page — there is no standalone waypoint admin) and
the permanence-board inline. It also contributes the tour map page
(`repanier_urlpatterns`), the "Voir la tournée" button on the task
cards (`repanier_panels`, `task_item` slot), memo cards on the group
cells (`repanier_cards`) and the `TourEstimate` recomputation command;
it no longer adds a "Manage" menu entry (`repanier_menu` removed: the
waypoints are managed from the role admin, filtered with
`?is_active__exact=1`).

## Packaging and installation

Two distribution models live side by side:

- **The core is a project, not a package.** It does not follow the
  PyPI standard for a Django app: its migrations are remapped per site
  (`MIGRATION_MODULES` → `repanier/migrations/<site>/`, one chain per
  instance), so it cannot be pip-installed as a reusable app. It is
  deployed by cloning the GitHub repository, one `.ini` per site.
- **An extension is a standard package.** One migration chain in its
  own package, conventional structure — and PyPI is not even needed:
  pip installs straight from GitHub.

```
pip install git+https://github.com/<org>/<extension>.git@v1.0.0
```

- The extension repository carries a `pyproject.toml` (PEP 621) with
  its Django version requirement: that is the only difference between
  a code repository and an installable package. The Django app travels
  as is (models, migrations, templates, static files).
- Version tags pin what an instance runs (`@v1.0.0`): the admin of a
  site must be able to know and reproduce what is installed.
- A private extension installs the same way over SSH (a deploy key on
  the instance server) or HTTPS (a token in `~/.netrc`); the packaging
  is identical to a public one.
- Installed in `site-packages`, the extension is a normal Django app:
  its templates are found by the `app_directories` loader, its static
  files are collected by `collectstatic`, its migrations live in its
  package (one chain, see the section above).
- For local development of an extension, `pip install -e` keeps the
  sources editable.
- Activation is per site, from the site `.ini`: the
  `DJANGO_SETTINGS_INSTALLED_EXTENSIONS` key takes a comma-separated
  list of app config paths — fully qualified (`tasks.apps.TasksConfig`)
  or plain app names (`tasks`, resolved to the single `AppConfig` of the
  app; an unimportable or ambiguous short name is a hard `ValueError`
  at settings load). The apps land after every core app — a core
  template always wins — and before `django.forms`, which stays last
  for the `FORM_RENDERER` setting. Never activate an extension by
  editing `common_settings.py`.
- Two boot-time guards watch the activation: a Django system check
  (`repanier.E001` / `repanier.E002`, `repanier/checks.py`) reports any
  entry that is not an importable app config or lacks a callable
  `repanier_ready`; and the optional AppConfig attribute
  `repanier_requires_core` (a callable `-> bool`, or a `">=x.y"` spec
  compared with the core `__version__` when it exists) is verified in
  `extensions.ready()` — an unsatisfied requirement is logged as an
  error and the extension is skipped, fail-soft: the boot of the core
  and of the other extensions continues.

### Extension settings from the site `.ini`

An extension reads its own keys from the same site `.ini` as the core
through the core helpers — no `configparser` of its own:

```python
from repanier import extensions

value = extensions.ini_setting("MY_EXTENSION", "MY_KEY", fallback="default")
# Typo guard, once at import: warns on every key of [MY_EXTENSION]
# that is not declared:
extensions.validate_ini_section("MY_EXTENSION", ("MY_KEY", "OTHER_KEY"))
```

`ini_setting` uses the parser already loaded by the settings module
(`settings.SITE_INI_CONFIG`); any missing section/key/file falls back
to `fallback`. Keys are case-insensitive (ConfigParser). Secrets (API
keys) live in the same `.ini`, never committed, never logged.

What the boundary does NOT provide yet: injecting new actions into an
existing core `ModelAdmin` screen. When a feature needs that, add an
explicit hook to the core (a small signal or a registry call in the
concerned admin), do not monkey-patch the admin class. The UI card
hook of the dashboard and the reports screen follows exactly that
rule: the `{% extension_cards %}` tags in the core templates (inside the
matching dashboard sections and export sections), fed by the
`repanier_cards` registry; the per-task-card hook uses the separate
`{% extension_panels "task_item" %}` tag in `repanier/display_task.html`,
fed by the `repanier_panels` registry; and the "Manage" menu of the CMS
toolbar collects the `(label, url)` entries returned by each extension's
`repanier_menu(request)` callable (`repanier/extensions.py:collect_menu_items`).

## The rules

1. New business logic goes to `repanier/services/` (core features) or
   to the extension app (per-site/private features) — never into
   `models/`, `admin/`, `task/`, `xlsx/` or `tools.py`.
2. An extension reads the core but never edits it. A needed hook in a
   core flow is a core change: it is added once, explicit and tested,
   in `repanier/extensions.py` or at the flow itself.
3. No mutable global state in an extension: configuration is read from
   the Django settings (the `.ini` of the site) or `AccountingPolicy`,
   per-request data is memoized on the request (see
   `repanier/tools.get_request_purchase_map` for the pattern).
4. A moved public function keeps its historical import working
   (re-export from the original module) until every caller migrates —
   see `repanier/tools.py` re-exporting `repanier.services.reservations`.

## The pilot

`repanier/services/reservations.py` is the pilot of the extraction:
the reservation-countdown rules (`get_expired_reservations`,
`get_request_expired_reservations`, `start_reservation_deadline`)
moved verbatim out of `tools.py`, with the historical imports kept
working. `repanier/extensions.py` is the extension registry: the
discovery contract, the error containment (a broken extension is
logged, never blocks the boot) and the url aggregation are covered by
`repanier/tests/test_extensions.py`.
