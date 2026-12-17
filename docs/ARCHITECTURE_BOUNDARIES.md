# Architecture Boundaries: Core Business vs. Pluggable Modules

> **Status note (target architecture — extraction not yet performed):** This document describes the **target architectural boundary** for Repanier. Several components listed under *Pluggable Modules* below (such as `LUT_PermanenceRole`, `PermanenceBoard`, `permanence_merge`, `Poll`, `ProductAlias`, and `ProductDuplicateDecision`) still live in the Core codebase today, and `repanier-tasks` currently references Core models via string foreign keys. Neither Phase 1 (decoupling hooks) nor Phase 2 (model/table adoption) has been executed yet.

This document defines the architectural boundary between the non-extractable **Repanier Core** and **Pluggable Extension Modules** (Django apps activated per instance via `DJANGO_SETTINGS_INSTALLED_EXTENSIONS`).

---

## 1. Guiding Criterion

Whether a feature belongs in the Core or in a Module is **not** determined by how many buying groups use it. It is determined by one rule:

> **Does this component enforce the invariants of the transactional lifecycle (`offer -> order -> invoicing -> balance`) or define the core data identity?**

- If **yes**, it stays in the **Core** (even if inactive or empty on simpler deployments).
- If **no**, it belongs in a **Pluggable Module**, communicating with the Core through explicit extension contracts (`repanier/extensions.py`), services, or hooks.

---

## 2. Repanier Core (Non-Extractable Foundation)

The Core owns the relational integrity, accounting invariants, and UI shells:

1. **Master Data & Catalog**
   - Members (`Customer`), producers (`Producer`), management team (`Staff`), products (`Product`), product taxonomies (labels/departments), and offers (`Permanence` core lifecycle + `OfferItem`).
   - Delivery points (`LUT_DeliveryPoint`, `DeliveryBoard`, `Permanence.with_delivery_point`) and delivery groups (`Customer.is_group` / `Group`, `represent_this_buyinggroup`), as they govern order selection, centralized billing (`customer_charged`), transport fees/thresholds, per-point closing, and group order recaps.
2. **Transactional & Accounting Lifecycle**
   - Member baskets/orders (`Purchase`, `CustomerInvoice`), confirmation seals (`OrderConfirmation`), producer orders (`ProducerInvoice`), bank movements (`BankAccount`), and the single `LATEST_TOTAL` balance anchor.
   - Standard minimal permanence closing flow (`PLANNED -> OPENED -> CLOSED -> SEND -> WAIT_FOR_* -> INVOICED / ARCHIVED / CANCELLED`, including intermediate `WAIT_FOR_*` states used during invoicing/opening-mail monitoring) respecting `AccountingPolicy`.
3. **UI Shells & Extension Registries**
   - Member ordering screen, management Dashboard, and Reports screen (`/repanier/admin/accounting-exports/`).
   - Closed card taxonomy (`repanier_cards`: `dashboard` and `reports` screens across `alerts`, `catalog`, `preparation`, `finance`, `analysis`, `members`, `group`), route aggregation (`repanier_urlpatterns`), menu hooks (`repanier_menu`), and startup discovery (`repanier_ready`).

---

## 3. Pluggable Modules (Activatable Domains — Target State)

Modules live in separate packages/repositories and are enabled per instance in the site `.ini` file:

1. **Tasks & Tours (`repanier-tasks`, private optional module — target state)**
   - Permanence roles (`LUT_PermanenceRole`), member task registrations (`PermanenceBoard`), task registration/unregistration rules, participation counters, and task reminders.
   - Optional sub-feature: delivery/pickup tour itineraries (`Waypoint`, `TourConfig`, Leaflet map, routing/geocoding).
2. **Operations & Field Tooling (target state)**
   - Interactive cash-desk adjustment workstation (`permanence_done` / `closing_*` OOB workflows: weight rule-of-3, unforeseen items, on-the-fly deposits), permanence merging (`permanence_merge`), and product deduplication/aliases (`ProductAlias`, `ProductDuplicateDecision`).
3. **Group Life & Advanced Accounting (target state)**
   - Polls and group decisions (`Poll`, `PollResponse`), flash announcements, and advanced bank movement classification/import workflows.

---

## 4. The "Core Promotion" Rule & Migration Strategy

### Rule for Writing to Core Tables
- A module **never** monkey-patches Core models or bypasses Core invariants.
- When a module needs to mutate Core state (e.g., importing bank movements or adjusting invoiced quantities), the Core exposes an official service or signal in `repanier/services/`, and the module calls it.
- If future data modeling or runtime inspection reveals that a module's table is inseparably coupled to Core transactional or accounting queries (for instance, raw SQL participation queries in `Customer.get_participation_counter()`), that table is promoted back into the Core schema while keeping its UI and orchestration in the module.

### Two-Phase Extraction Rule (Code First, Tables Second)
Extracting an existing Core domain (such as `repanier-tasks`) follows two mandatory phases:
1. **Phase 1 — Decouple via Hooks (Schema Unchanged):** Core code removes direct imports and raw SQL against the domain's models, delegating instead to lazy-resolved hooks/adapters with safe no-op defaults when the module is not installed. Database tables remain untouched during Phase 1.
2. **Phase 2 — Adopt Models & Tables:** Once Core tests pass without the module active, models move to the module app with explicit `db_table` preserved (`repanier_lut_permanencerole`, `repanier_permanenceboard`), using `SeparateDatabaseAndState` and `("repanier", "__latest__")` migration dependencies verified per instance.

### Degradation Contract When a Module Is Inactive (To Be Implemented in Phase 1)
When `repanier-tasks` is not enabled on an instance, Phase 1 hooks will enforce the following fallback behavior:
- Task screens and CMS/admin task entries are not exposed.
- Permanence XLSX exports (`/permanence/<id>/exports/`) are accessible only to staff/coordinators (no task-assignee grant).
- Opening-mail reader eligibility relies solely on email open tracking, recent login, recent registration, and recent orders (no task-registration grant).
- Participation counters and permanence task summaries return neutral empty/zero values without querying task tables.