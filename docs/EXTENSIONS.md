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
exposing three optional members:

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

    repanier_cards = (
        # Cards contributed to the closed category taxonomy of the core,
        # rendered by {% extension_card_section "..." %}. The core owns
        # the placement (category section, feature full width then memo
        # grid); a card declares no placement itself. The renderer is a
        # template name (rendered with the screen context, the template
        # ships in the extension) or a callable (request, context)
        # returning safe html. "reports" accepts memo cards only.
        Card(
            id="tour-map",
            kind="feature",
            category="analysis",
            renderer="my_extension/map.html",
            order=100,
        ),
    )
```

The closed taxonomy (`repanier.extensions.CARD_CATEGORIES`):

- Dashboard (`/repanier/dashboard/`): `alerts` (« Priority alerts »),
  `catalog` (« Catalog & offer »), `preparation` (« Orders & preparation »),
  `finance` (« Finance & invoicing »), `analysis` (« Analysis & audit »),
  `members` (« Group members »), `group` (« Group dynamics ») — each
  rendered **inside the matching core section**
  of the dashboard (alerts box, orders, finances, members, group
  dynamics, downloads heatmap...) with `{% extension_cards %}`: the
  `feature` cards full width, then the `memo` cards in a grid. A category
  with no card renders nothing at all (no empty container); when the
  core has no card of its own for a category (e.g. no finance card), the
  extension cards get a standalone `{% extension_card_section %}`.
- Reports (`/repanier/admin/accounting-exports/`): `reports` only,
  rendered as a standalone section of `kind="memo"` cards with free
  html content.

An invalid card (unknown kind or category, a `feature` card in
`reports`, a duplicate id, a renderer that is neither a template
name nor a callable) is logged and skipped; a card that raises while
rendering is logged and skipped. Neither ever breaks the core screen.

What Django already gives the extension, with no further plumbing:

- its own models and migrations, its own admin
  (`admin.site.register` on its own models), templates,
  static files, management commands, scheduled jobs;
- every Django signal of the core models, to react to the business
  events (a purchase created, a permanence closed...) without touching
  the core code.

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
  list of app config paths. The apps land after every core app — a core
  template always wins — and before `django.forms`, which stays last
  for the `FORM_RENDERER` setting. Never activate an extension by
  editing `common_settings.py`.

What the boundary does NOT provide yet: injecting new actions into an
existing core `ModelAdmin` screen. When a feature needs that, add an
explicit hook to the core (a small signal or a registry call in the
concerned admin), do not monkey-patch the admin class. The UI card
hook of the dashboard and the reports screen follows exactly that
rule: the `{% extension_card_section %}` tags in the core templates,
fed by the `repanier_cards` registry; the per-task-card hook uses the
separate `{% extension_panels "task_item" %}` tag in
`repanier/display_task.html`.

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
