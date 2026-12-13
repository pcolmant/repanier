import datetime
from decimal import Decimal

from django.db.models import Sum, Min

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import number_format
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache

import repanier.apps

from repanier.accounting_policy import AccountingPolicy
from repanier.const import SaleStatus, EMPTY_STRING, BankMovement
from repanier.models.bankaccount import BankAccount
from repanier.models.customer import Customer
from repanier.models.permanence import Permanence
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanenceboard import PermanenceBoard
from repanier.models.producer import Producer
from repanier.tools import get_repanier_template_name


def _format_amount(amount):
    formatted = number_format(amount, decimal_pos=2)
    currency = repanier.apps.REPANIER_SETTINGS_CURRENCY_DISPLAY or "€"
    if repanier.apps.REPANIER_SETTINGS_AFTER_AMOUNT:
        return f"{formatted} {currency}"
    return f"{currency} {formatted}"


def _can_view_dashboard(user):
    return bool(
        user.is_superuser
        or getattr(user, "is_repanier_admin", False)
        or getattr(user, "is_order_manager", False)
        or getattr(user, "is_invoice_manager", False)
    )


def _can_view_finance(user):
    return bool(user.is_superuser or getattr(user, "is_invoice_manager", False))


def _customer_admin_url(params=None):
    url = reverse("admin:repanier_customer_changelist")
    if params:
        return "{}?{}".format(url, params)
    return url


def _producer_admin_url(params=None):
    url = reverse("admin:repanier_producer_changelist")
    if params:
        return "{}?{}".format(url, params)
    return url


def _permanence_done_url(params=None):
    url = reverse("admin:repanier_permanencedone_changelist")
    if params:
        return "{}?{}".format(url, params)
    return url


def _permanence_in_prep_url(params=None):
    url = reverse("admin:repanier_permanenceinpreparation_changelist")
    if params:
        return "{}?{}".format(url, params)
    return url


def get_group_status_context(request=None):
    if not AccountingPolicy.is_internal_bank():
        return {}

    latest_total = BankAccount.get_latest_total()
    latest_total_amount = None
    bank_anchor_date = None
    bank_balance_value = "—"
    bank_balance_level = "warning"
    if latest_total:
        latest_total_amount = (
            getattr(latest_total.bank_amount_in, "amount", latest_total.bank_amount_in)
            or Decimal("0")
        ) - (
            getattr(latest_total.bank_amount_out, "amount", latest_total.bank_amount_out)
            or Decimal("0")
        )
        bank_anchor_date = (
            latest_total.operation_date.strftime(settings.DJANGO_SETTINGS_DATE)
            if latest_total.operation_date
            else "—"
        )
        bank_balance_value = _format_amount(latest_total_amount)
        bank_balance_level = "ok"

    member_balances_total = (
        Customer.objects.filter(represent_this_buyinggroup=False)
        .aggregate(total=Sum("balance"))
        .get("total")
        or Decimal("0")
    )
    member_balances_total = getattr(member_balances_total, "amount", member_balances_total) or Decimal("0")

    pending_customer_purchases = (
        CustomerInvoice.objects.filter(
            permanence__status__gte=SaleStatus.OPENED,
            permanence__status__lt=SaleStatus.INVOICED,
        )
        .exclude(status=SaleStatus.CANCELLED)
        .aggregate(total=Sum("total_price_with_tax"))
        .get("total")
        or Decimal("0")
    )
    pending_customer_purchases = (
        getattr(pending_customer_purchases, "amount", pending_customer_purchases) or Decimal("0")
    )

    if latest_total_amount is not None:
        group_estimated_amount = latest_total_amount - member_balances_total
        group_projection_amount = group_estimated_amount - pending_customer_purchases
        group_projection_value = _format_amount(group_projection_amount)
        group_projection_level = "ok" if group_projection_amount >= 0 else "warning"
    else:
        group_projection_value = "—"
        group_projection_level = "warning"

    return {
        "bank_anchor_date": bank_anchor_date,
        "bank_balance_value": bank_balance_value,
        "bank_balance_level": bank_balance_level,
        "group_projection_value": group_projection_value,
        "group_projection_date": bank_anchor_date,
        "group_projection_level": group_projection_level,
    }


def _producer_download_heatmap(days=90, max_items=6):
    """Weekday x 2-hour-slot grid of the FIRST download of each
    (producer, permanence) pair over the last `days` days: one producer
    clicking ten times must not weight ten times. Buckets are taken in
    the local timezone - the reading is "when do producers actually
    fetch their order sheet", to decide where to move the closing.
    Each cell carries the list of the producers concerned, shown in
    the hover bubble (capped at `max_items`)."""
    import repanier.apps
    from repanier.models.producer_download import ProducerDownloadEvent
    from django.utils import formats

    slots = [(6, 8), (8, 10), (10, 12), (12, 14), (14, 16), (16, 18), (18, 20), (20, 22)]
    since = timezone.now() - datetime.timedelta(days=days)
    first_events = (
        ProducerDownloadEvent.objects.filter(downloaded_at__gte=since)
        .values(
            "producer_id",
            "permanence_id",
            "producer__short_profile_name",
            "permanence__short_name_v2",
            "permanence__permanence_date",
        )
        .annotate(first=Min("downloaded_at"))
    )
    items_grid = [[[] for _ in slots] for _ in range(7)]
    for event in first_events:
        local = timezone.localtime(event["first"])
        weekday = local.isoweekday() - 1  # 0 = Monday
        # A download after 22:00 or before 06:00 still belongs to a
        # slot: clamp it on the nearest edge of the grid.
        hour = min(max(local.hour, slots[0][0]), slots[-1][1] - 1)
        for col, (start, end) in enumerate(slots):
            if start <= hour < end:
                short_name = event["permanence__short_name_v2"]
                if short_name:
                    permanence_label = short_name
                else:
                    permanence_label = "{}{}".format(
                        repanier.apps.REPANIER_SETTINGS_PERMANENCE_ON_NAME,
                        event["permanence__permanence_date"].strftime(
                            settings.DJANGO_SETTINGS_DATE
                        ),
                    )
                items_grid[weekday][col].append(
                    {
                        "producer": event["producer__short_profile_name"],
                        "permanence": permanence_label,
                        "when": formats.time_format(local, "TIME_FORMAT"),
                    }
                )
                break
    max_cell = max((len(items) for row in items_grid for items in row), default=0)
    # 2024-01-01 is a Monday: it only serves to get the localized day
    # names from the active format module.
    monday = datetime.date(2024, 1, 1)
    day_headers = [
        formats.date_format(monday + datetime.timedelta(days=i), "D") for i in range(7)
    ]
    rows = []
    for col, (start, _end) in enumerate(slots):
        cells = []
        for day in range(7):
            items = items_grid[day][col]
            count = len(items)
            if count == 0 or max_cell == 0:
                level = 0
            else:
                level = min(4, 1 + int(3 * count / max_cell))
            cells.append(
                {
                    "count": count,
                    "level": level,
                    "items": items[:max_items],
                    "more": max(0, count - max_items),
                }
            )
        rows.append({"label": "{}h".format(start), "cells": cells})
    return {
        "rows": rows,
        "day_headers": day_headers,
        "total": sum(len(items) for row in items_grid for items in row),
        "days": days,
    }

def dashboard_view(request):
    user = request.user
    if not _can_view_dashboard(user):
        from django.http import Http404

        raise Http404

    today = timezone.localdate()
    soon = today + datetime.timedelta(days=30)
    recent_days = 30
    inactive_days = 90
    no_order_days = 60
    recent_since = today - datetime.timedelta(days=recent_days)
    inactive_since = timezone.now() - datetime.timedelta(days=inactive_days)
    no_order_since = today - datetime.timedelta(days=no_order_days)

    show_finance = _can_view_finance(user) and AccountingPolicy.is_internal_bank()
    show_member_finance = _can_view_finance(user) and AccountingPolicy.manage_accounting()

    active_customers = Customer.objects.filter(
        is_active=True, is_anonymized=False, represent_this_buyinggroup=False
    )
    active_real_customers = active_customers.filter(is_group=False)
    may_order_customers = active_customers.filter(may_order=True)

    # Members
    never_logged_in = active_real_customers.filter(user__last_login__isnull=True)
    inactive_login = active_real_customers.filter(
        user__last_login__isnull=False, user__last_login__lt=inactive_since
    )
    invalid_email = active_customers.filter(valid_email=False)
    recent_signups = active_real_customers.filter(user__date_joined__date__gte=recent_since)

    # No recent order: no purchase in recent permanences / no customer invoice recently
    recent_order_customer_ids = set(
        CustomerInvoice.objects.filter(
            date_balance__gte=no_order_since,
        )
        .values_list("customer_id", flat=True)
        .distinct()
    )
    no_recent_order = may_order_customers.exclude(id__in=recent_order_customer_ids)

    membership_expired = Customer.objects.none()
    membership_expiring = Customer.objects.none()
    if AccountingPolicy.manage_accounting():
        membership_expired = may_order_customers.filter(
            membership_fee_valid_until__lt=today, membership_fee_valid_until__isnull=False
        )
        membership_expiring = may_order_customers.filter(
            membership_fee_valid_until__gte=today,
            membership_fee_valid_until__lte=soon,
        )

    member_cards = [
        {
            "label": _("Active members"),
            "value": active_customers.count(),
            "description": _("Active, non-anonymized customers excluding the buying group representative."),
            "url": _customer_admin_url("is_active__exact=1&is_anonymized__exact=0"),
            "level": "info",
        },
        {
            "label": _("Never logged in"),
            "value": never_logged_in.count(),
            "description": _("Active members whose user account has never logged in."),
            "url": _customer_admin_url("is_active__exact=1&is_anonymized__exact=0&o=-4.0"),
            "level": "warning" if never_logged_in.exists() else "ok",
        },
        {
            "label": _("No login in 90 days"),
            "value": inactive_login.count(),
            "description": _("Active members whose last login is older than 90 days."),
            "url": _customer_admin_url("is_active__exact=1&is_anonymized__exact=0&&o=4.0"),
            "level": "warning" if inactive_login.exists() else "ok",
        },
        {
            "label": _("Invalid email / bounce"),
            "value": invalid_email.count(),
            "description": _("Customers marked with an invalid email address."),
            "url": _customer_admin_url("valid_email__exact=0"),
            "level": "danger" if invalid_email.exists() else "ok",
        },
        {
            "label": _("No recent order (60 days)"),
            "value": no_recent_order.count(),
            "description": _("Active members who may order but have no confirmed order in the last 60 days."),
            "url": _customer_admin_url("is_active__exact=1&may_order__exact=1&o=2.0"),
            "level": "warning" if no_recent_order.exists() else "ok",
        },
        {
            "label": _("Expired membership fee"),
            "value": membership_expired.count(),
            "description": _("Members whose membership fee validity date is in the past."),
            "url": _customer_admin_url("is_active__exact=1&may_order__exact=1&o=3.2.0"),
            "level": "danger" if membership_expired.exists() else "ok",
        },
        {
            "label": _("Recent signups (30 days)"),
            "value": recent_signups.count(),
            "description": _("Members whose user account was created in the last 30 days."),
            "url": _customer_admin_url("is_active__exact=1&is_anonymized__exact=0"),
            "level": "info",
        },
    ]

    finance_cards = []
    finance_explanation = None
    bank_anchor_date = None
    bank_balance_value = None
    bank_balance_level = "warning"
    group_projection_value = None
    group_projection_date = None
    group_projection_level = "warning"
    if show_finance:
        latest_total = BankAccount.get_latest_total()
        latest_total_amount = None
        if latest_total:
            latest_total_amount = (
                getattr(latest_total.bank_amount_in, "amount", latest_total.bank_amount_in)
                or Decimal("0")
            ) - (
                getattr(latest_total.bank_amount_out, "amount", latest_total.bank_amount_out)
                or Decimal("0")
            )
            formatted_date = (
                latest_total.operation_date.strftime(settings.DJANGO_SETTINGS_DATE)
                if latest_total.operation_date
                else "—"
            )
            bank_balance_value = _format_amount(latest_total_amount)
            bank_balance_date = formatted_date
            bank_anchor_date = formatted_date
            bank_balance_level = "ok"
        else:
            bank_balance_value = "—"
            bank_balance_date = None
            bank_anchor_date = None
            bank_balance_level = "warning"

        member_balances_total = (
            Customer.objects.filter(represent_this_buyinggroup=False)
            .aggregate(total=Sum("balance"))
            .get("total")
            or Decimal("0")
        )
        member_balances_total = getattr(member_balances_total, "amount", member_balances_total) or Decimal("0")
        member_balances_value = _format_amount(member_balances_total)
        member_balances_date = timezone.localdate().strftime(settings.DJANGO_SETTINGS_DATE)

        pending_customer_purchases = (
            CustomerInvoice.objects.filter(
                permanence__status__gte=SaleStatus.OPENED,
                permanence__status__lt=SaleStatus.INVOICED,
            )
            .exclude(status=SaleStatus.CANCELLED)
            .aggregate(total=Sum("total_price_with_tax"))
            .get("total")
            or Decimal("0")
        )
        pending_customer_purchases = (
            getattr(pending_customer_purchases, "amount", pending_customer_purchases) or Decimal("0")
        )

        if latest_total_amount is not None:
            group_estimated_amount = latest_total_amount - member_balances_total
            group_estimated_value = _format_amount(group_estimated_amount)
            group_estimated_date = bank_balance_date
            group_estimated_level = "ok" if group_estimated_amount >= 0 else "warning"

            group_projection_amount = group_estimated_amount - pending_customer_purchases
            group_projection_value = _format_amount(group_projection_amount)
            group_projection_date = bank_balance_date
            group_projection_level = "ok" if group_projection_amount >= 0 else "warning"
        else:
            group_estimated_value = "—"
            group_estimated_date = None
            group_estimated_level = "warning"
            group_projection_value = "—"
            group_projection_date = None
            group_projection_level = "warning"

        bg_customer = Customer.objects.filter(represent_this_buyinggroup=True).first()
        if bg_customer:
            bg_balance_amount = getattr(bg_customer.balance, "amount", bg_customer.balance) or Decimal("0")
            formatted_today = timezone.localdate().strftime(settings.DJANGO_SETTINGS_DATE)
            bg_balance_value = _format_amount(bg_balance_amount)
            bg_balance_date = formatted_today
            bg_balance_level = "info"
        else:
            bg_balance_value = "—"
            bg_balance_date = None
            bg_balance_level = "warning"

        debtor_customers = may_order_customers.filter(balance__lt=0)
        producers_to_pay = Producer.objects.filter(is_active=True, represent_this_buyinggroup=False, balance__lt=0)

        closing_alerts = Permanence.objects.filter(
            status__in=[SaleStatus.SEND, SaleStatus.WAIT_FOR_INVOICED, SaleStatus.WAIT_FOR_SEND]
        ).order_by("permanence_date")
        invoicing_alerts = Permanence.objects.filter(
            status=SaleStatus.SEND
        ).order_by("permanence_date")

        finance_explanation = {
            "title": _("How to read these numbers"),
            "items": [
                _("The only reliable snapshot is taken at the same cut-off: after invoicing, when all bank movements up to that date are recorded."),
                _("Bank balance (anchor) = last recorded bank total at the cut-off date."),
                _("Members balance total = sum of member balances (positive: the group owes the member; negative: the member owes the group)."),
                _("Estimated group amount = bank balance (anchor) - members balance total. This is a management convention for the group, valid when the same cut-off rule is applied consistently."),
                _("Purchases not yet invoiced are pending and are not included in this snapshot."),
            ],
        }

        finance_cards = [
            {
                "label": _("Bank balance (anchor)"),
                "value": bank_balance_value,
                "value_date": bank_balance_date,
                "description": _("Last bank total recorded in Repanier."),
                "url": reverse("admin:repanier_bankaccount_changelist") + "?operation_status__exact=400",
                "level": bank_balance_level,
                "highlight": True,
            },
            {
                "label": _("Projection after invoicing (cautious)"),
                "value": group_projection_value,
                "value_date": group_projection_date,
                "description": _("Estimated group amount minus customer purchases not yet invoiced."),
                "url": "",
                "level": group_projection_level,
                "highlight": True,
            },
            {
                "label": _("Debtor members"),
                "value": debtor_customers.count(),
                "description": _("Active members with a negative balance (they owe the group)."),
                "url": _customer_admin_url("is_active__exact=1&may_order__exact=1&o=1.0"),
                "level": "danger" if debtor_customers.exists() else "ok",
            },
            {
                "label": _("Producers to pay"),
                "value": producers_to_pay.count(),
                "description": _("Active producers with a negative recorded balance (amount due to producer)."),
                "url": _producer_admin_url("is_active__exact=1&o=2.0"),
                "level": "warning" if producers_to_pay.exists() else "ok",
            },
            {
                "label": _("Membership fees expired"),
                "value": membership_expired.count(),
                "description": _("Members whose membership fee validity has expired."),
                "url": _customer_admin_url("is_active__exact=1&may_order__exact=1&o=3.0"),
                "level": "danger" if membership_expired.exists() else "ok",
            },
            {
                "label": _("Membership fees expiring (30 days)"),
                "value": membership_expiring.count(),
                "description": _("Members whose membership fee expires within 30 days."),
                "url": _customer_admin_url("is_active__exact=1&may_order__exact=1&o=3.0"),
                "level": "warning" if membership_expiring.exists() else "ok",
            },
            {
                "label": _("Permanences to close/invoice"),
                "value": closing_alerts.count(),
                "description": _("Permanences waiting for send/close/invoice steps."),
                "url": _permanence_done_url(),
                "level": "warning" if closing_alerts.exists() else "ok",
            },
        ]
    elif show_member_finance:
        # Limited finance/member accounting info for non-invoice managers in accounting modes
        debtor_customers = may_order_customers.filter(balance__lt=0)
        finance_cards = [
            {
                "label": _("Debtor members"),
                "value": debtor_customers.count(),
                "description": _("Active members with a negative balance (visible only with accounting access)."),
                "url": _customer_admin_url("is_active__exact=1&may_order__exact=1"),
                "level": "danger" if debtor_customers.exists() else "ok",
            }
        ]

    # Dynamics
    next_permanences = Permanence.objects.filter(
        permanence_date__gte=today,
        status__in=[
            SaleStatus.PLANNED,
            SaleStatus.WAIT_FOR_OPEN,
            SaleStatus.OPENED,
            SaleStatus.WAIT_FOR_CLOSED,
            SaleStatus.CLOSED,
            SaleStatus.WAIT_FOR_SEND,
            SaleStatus.SEND,
        ],
    ).order_by("permanence_date", "id")

    next_permanence = next_permanences.first()
    understaffed = []
    upcoming_task_slots = 0
    upcoming_task_filled = 0
    for perm in next_permanences[:5]:
        boards = PermanenceBoard.objects.filter(permanence=perm).select_related("permanence_role")
        roles = {}
        for b in boards:
            rid = b.permanence_role_id
            if rid not in roles:
                roles[rid] = {"role": b.permanence_role, "filled": 0}
            if b.customer_id is not None:
                roles[rid]["filled"] += 1
        missing = []
        for r in roles.values():
            # No explicit required count in model; treat roles with 0 filled as understaffed
            upcoming_task_slots += 1
            if r["filled"] > 0:
                upcoming_task_filled += 1
            else:
                missing.append(str(r["role"]))
        if missing:
            understaffed.append({"permanence": perm, "missing": missing})

    dynamic_cards = [
        {
            "label": _("Upcoming task registrations"),
            "value": f"{upcoming_task_filled}/{upcoming_task_slots}",
            "description": _("Filled task roles / roles with at least one assignment in the next 5 upcoming permanences. Roles with no assignee are considered understaffed."),
            "url": reverse("admin:repanier_permanenceinpreparation_changelist"),
            "level": "warning" if upcoming_task_slots and upcoming_task_filled < upcoming_task_slots else "ok",
        },
        {
            "label": _("Next understaffed permanence"),
            "value": understaffed[0]["permanence"].get_permanence_display() if understaffed else _("None"),
            "description": _("Next upcoming permanence with at least one task role having no assignee."),
            "url": reverse("admin:repanier_permanenceinpreparation_changelist"),
            "level": "warning" if understaffed else "ok",
        },
        {
            "label": _("Recent signups (30 days)"),
            "value": recent_signups.count(),
            "description": _("New member accounts created in the last 30 days."),
            "url": _customer_admin_url("is_active__exact=1&is_anonymized__exact=0"),
            "level": "info",
        },
    ]

    # Orders / catalog indicators
    from django.db.models import OuterRef, Subquery
    from repanier.models.product import Product
    from repanier.models.offeritem import OfferItemReadOnly

    last_offer_item_subquery = (
        OfferItemReadOnly.objects.filter(
            product_id=OuterRef("pk"),
            permanence__status__in=[
                SaleStatus.SEND,
                SaleStatus.INVOICED,
                SaleStatus.ARCHIVED,
            ],
        )
        .order_by("-permanence__permanence_date", "-id")
    )
    products_qs = Product.objects.filter(is_active=True).annotate(
        last_offer_unit_price=Subquery(last_offer_item_subquery.values("producer_unit_price")[:1]),
    )
    price_diff_count = 0
    never_sold_count = 0
    for p in products_qs.only("id", "producer_unit_price"):
        last = p.last_offer_unit_price
        if last is None:
            never_sold_count += 1
            continue
        last_amount = last.amount if hasattr(last, "amount") else Decimal(str(last))
        current_amount = (
            p.producer_unit_price.amount
            if hasattr(p.producer_unit_price, "amount")
            else Decimal(str(p.producer_unit_price))
        )
        if last_amount != current_amount:
            price_diff_count += 1

    order_cards = [
        {
            "label": _("Products with invoiced price difference"),
            "value": price_diff_count,
            "description": _("Active products whose catalog price differs from the latest invoiced/sent/archived offer price."),
            "url": reverse("admin:repanier_product_changelist") + "?is_active__exact=1&invoiced_price=diff",
            "level": "warning" if price_diff_count > 0 else "ok",
        },
        {
            "label": _("Products never sold"),
            "value": never_sold_count,
            "description": _("Active products with no sale in sent, invoiced or archived permanences."),
            "url": reverse("admin:repanier_product_changelist") + "?is_active__exact=1&invoiced_price=never",
            "level": "info" if never_sold_count > 0 else "ok",
        },
    ]

    alerts = []
    for card in finance_cards + order_cards + member_cards + dynamic_cards:
        if card.get("level") in ("danger", "warning") and card.get("value") not in (0, "0", "0/0", _("None")):
            alerts.append(card)
    # dedupe by label
    seen = set()
    deduped_alerts = []
    for a in alerts:
        if a["label"] in seen:
            continue
        seen.add(a["label"])
        deduped_alerts.append(a)

    context = {
        "title": _("Coordinator dashboard"),
        "order_cards": order_cards,
        "finance_cards": finance_cards,
        "finance_explanation": finance_explanation,
        "bank_anchor_date": bank_anchor_date,
        "bank_balance_value": bank_balance_value if show_finance else None,
        "bank_balance_level": bank_balance_level if show_finance else None,
        "group_projection_value": group_projection_value if show_finance else None,
        "group_projection_date": group_projection_date if show_finance else None,
        "group_projection_level": group_projection_level if show_finance else None,
        "member_cards": member_cards,
        "dynamic_cards": dynamic_cards,
        "download_heatmap": _producer_download_heatmap(days=35),
        "alerts": deduped_alerts[:8],
        "show_finance": show_finance,
        "show_member_finance": show_member_finance,
        "understaffed": understaffed[:5],
        "today": today,
    }
    return render(request, get_repanier_template_name("dashboard.html"), context)
