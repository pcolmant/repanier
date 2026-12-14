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

    repanier_panels = {
        # UI panels contributed to the slots of the core screens,
        # rendered by {% extension_panels "slot" %}. A panel is a
        # template name (rendered with the screen context, the
        # template ships in the extension) or a callable
        # (request, context) returning safe html.
        "dashboard": ["my_extension/map.html"],
        "accounting_exports": [],
    }
```

The slots wired today: `"dashboard"` (end of
`/fr/repanier/dashboard/`) and `"accounting_exports"` (end of
`/fr/repanier/admin/accounting-exports/`). A panel that raises is
logged and skipped, it never breaks the core screen.

What Django already gives the extension, with no further plumbing:

- its own models and migrations (the tables live in the same
  database);
- its own admin (`admin.site.register` on its own models), templates,
  static files, management commands, scheduled jobs;
- every Django signal of the core models, to react to the business
  events (a purchase created, a permanence closed...) without touching
  the core code.

What the boundary does NOT provide yet: injecting new actions into an
existing core `ModelAdmin` screen. When a feature needs that, add an
explicit hook to the core (a small signal or a registry call in the
concerned admin), do not monkey-patch the admin class. The UI panel
hook of the dashboard and the reports screen follows exactly that
rule: two `{% extension_panels %}` tags in the core templates, fed by
the extension registry.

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
