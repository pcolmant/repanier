"""Task-domain service boundary (phase 1 of the repanier-tasks extraction).

The core never imports ``LUT_PermanenceRole`` / ``PermanenceBoard``
directly at its call sites anymore: every read or write on the task
domain goes through ``get_task_service()``. An extension (the
``repanier-tasks`` package) may register its own adapter with
``register_task_service()`` from its ``repanier_ready()`` hook.

Phase 1 (schema unchanged): the two models still live in the core app,
so the default adapter is a core-backed implementation and the behaviour
is identical whether or not an extension registered an adapter.

Phase 2 (models adopted by the module): the fallback below flips to
``NullTaskService`` - on an instance without ``repanier-tasks`` the task
screens hide, permanence exports stay staff-only, the opening-mail
reader filter loses the "registered for a task" criterion, and the
participation counters / task summaries return neutral values.
"""
import logging
from decimal import Decimal

from django.db import connection
from django.http import Http404
from django.utils import timezone

from repanier.const import DECIMAL_ZERO

logger = logging.getLogger(__name__)


class NullTaskService:
    """Neutral no-op adapter: the tasks domain is not active."""

    def is_enabled(self):
        return False

    def has_task(self, customer_id, permanence_id):
        return False

    def roles_by_customer(self, permanence_id):
        return {}

    def build_task_notice(self, roles, exports_button_html="", at_closing=False):
        return ""

    def board_customers(self, permanence_id):
        return []

    def participation_counter(self, customer_id, since, until):
        return DECIMAL_ZERO

    def board_html(self, permanence):
        return ""

    def board_composition_html(self, permanence):
        return ""

    def duplicate_boards(self, source, target, with_registration=False):
        pass

    def delete_boards(self, permanence_id):
        pass

    def update_boards_date(self, permanence_id, new_date):
        pass

    def dashboard_task_stats(self, permanences):
        return {"slots": 0, "filled": 0, "understaffed": []}

    def upcoming_boards(self, customer_id):
        return []

    def activity_count(self, customer_id, since):
        return 0

    def coordinator_boards(self, date_min, date_max):
        return []

    def xlsx_boards(self, permanence):
        return []

    def any_board_exists(self):
        return False

    def board_by_id(self, task_id):
        return None

    def boards_of(self, permanence_id):
        return []

    def board_reader_customer_ids(self, now):
        return set()

    def customer_upcoming_boards(self, customer_id, now):
        return []

    # Task-domain screens: the core urlconf keeps the URL names and
    # delegates here. The repanier-tasks package owns the real views when
    # installed; without an active domain these are 404.
    def task_view(self, request):
        raise Http404

    def task_history_view(self, request):
        raise Http404

    def task_form_ajax(self, request):
        raise Http404


class CoreTaskService(NullTaskService):
    """Phase-1 default: the models are still in the core app."""

    def is_enabled(self):
        return True

    def has_task(self, customer_id, permanence_id):
        from repanier.models.permanenceboard import PermanenceBoard

        return PermanenceBoard.objects.filter(
            permanence_id=permanence_id,
            customer_id=customer_id,
        ).exists()

    def roles_by_customer(self, permanence_id):
        from collections import defaultdict

        from repanier.models.permanenceboard import PermanenceBoard

        roles_by_customer = defaultdict(list)
        for board in (
            PermanenceBoard.objects.filter(
                permanence_id=permanence_id,
                customer__isnull=False,
            )
            .select_related("permanence_role")
            .order_by("permanence_role__tree_id", "permanence_role__lft")
        ):
            roles_by_customer[board.customer_id].append(str(board.permanence_role))
        return roles_by_customer

    def build_task_notice(self, roles, exports_button_html="", at_closing=False):
        from django.utils.translation import gettext as _
        from django.utils.html import format_html

        if not roles:
            return ""
        roles_label = ", ".join(roles)
        button_html = ""
        if exports_button_html:
            button_html = format_html(
                '<p style="margin: 10px 0 0 0;">{}</p>',
                exports_button_html,
            )
        if at_closing:
            # At closing, ordering is over: no "place your own order" sentence.
            body = _("Registered task(s): %(roles)s.") % {"roles": roles_label}
        else:
            body = _(
                "Registered task(s): %(roles)s. Don't forget to place your own order before closing."
            ) % {"roles": roles_label}
        return format_html(
            '<div style="margin: 16px 0; padding: 12px 16px; '
            "background-color: #fff3cd; border-left: 4px solid #ffc107; "
            'border-radius: 4px; color: #664d03;">'
            '<p style="margin: 0 0 4px 0; font-size: 0.95em;">'
            "<strong>{title}</strong>"
            "</p>"
            '<p style="margin: 0; font-size: 0.92em;">'
            "{body}"
            "</p>"
            "{button}"
            "</div>",
            title=_("Reminder: you are registered for a task for this permanence!"),
            body=body,
            button=button_html,
        )

    def board_customers(self, permanence_id):
        from repanier.models.customer import Customer
        from repanier.models.permanenceboard import PermanenceBoard

        customer_ids = (
            PermanenceBoard.objects.filter(permanence_id=permanence_id)
            .exclude(customer__isnull=True)
            .values_list("customer_id", flat=True)
            .distinct()
        )
        return list(
            Customer.objects.filter(id__in=customer_ids).select_related("user")
        )

    def participation_counter(self, customer_id, since, until):
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) AS participation_counter "
                    "  FROM repanier_permanenceboard INNER JOIN repanier_lut_permanencerole "
                    "    ON (repanier_permanenceboard.permanence_role_id = repanier_lut_permanencerole.id) "
                    "  WHERE repanier_permanenceboard.customer_id = %s "
                    "    AND repanier_permanenceboard.permanence_date BETWEEN %s AND %s ",
                    [customer_id, since, until],
                )
                result = cursor.fetchone()
                return Decimal(result[0])
        except Exception:
            return DECIMAL_ZERO

    def board_html(self, permanence):
        from django.db.models import F
        from django.shortcuts import reverse
        from django.template.loader import render_to_string
        from django.utils.html import mark_safe

        from repanier.const import EMPTY_STRING
        from repanier.middleware import add_filter
        from repanier.models.permanenceboard import PermanenceBoard

        permanenceboard_set = PermanenceBoard.objects.filter(
            permanence=permanence, permanence_role__rght=F("permanence_role__lft") + 1
        ).order_by("permanence_role__tree_id", "permanence_role__lft")
        max_board_entry = 0
        board = []
        board_html = []
        if permanenceboard_set:
            for permanenceboard_row in permanenceboard_set:
                max_board_entry += 1
                r_link = EMPTY_STRING
                r = permanenceboard_row.permanence_role
                if r:
                    r_url = add_filter(
                        reverse(
                            "admin:repanier_lut_permanencerole_change", args=(r.id,)
                        )
                    )
                    r_link = (
                            '<a href="'
                            + r_url
                            + '" target="_blank">'
                            + r.short_name_v2.replace(" ", "&nbsp;")
                            + "</a>"
                    )
                c_link = EMPTY_STRING
                c = permanenceboard_row.customer
                if c:
                    c_url = add_filter(
                        reverse("admin:repanier_customer_change", args=(c.id,))
                    )
                    c_link = (
                            '&nbsp;->&nbsp;<a href="'
                            + c_url
                            + '" target="_blank">'
                            + c.short_basket_name.replace(" ", "&nbsp;")
                            + "</a>"
                    )
                    board.append(c.short_basket_name)
                board_html.append(r_link + c_link)
        len_board = len(board)
        # At least one role is defined in the permanence board
        has_entries = len_board > 0 or max_board_entry > 0
        if len_board == max_board_entry:
            msg_len = len_board
        else:
            msg_len = "{} / {}".format(len_board, max_board_entry)
        return render_to_string(
            "repanier/permanence_board_block.html",
            {
                "permanence_id": permanence.id,
                "has_entries": has_entries,
                "board_html": mark_safe("<br> ".join(board_html)),
                "msg_len": msg_len,
            },
        )

    def board_composition_html(self, permanence):
        from django.utils.html import mark_safe

        from repanier.models.permanenceboard import PermanenceBoard

        board_composition = []
        for permanence_board in PermanenceBoard.objects.filter(
                permanence_id=permanence.id
        ).order_by("permanence_role__tree_id", "permanence_role__lft"):
            member = permanence_board.get_html_board_member
            if member is not None:
                board_composition.append(member)

        return mark_safe("<br>".join(board_composition))

    def duplicate_boards(self, source, target, with_registration=False):
        from repanier.models.permanenceboard import PermanenceBoard

        for permanence_board in PermanenceBoard.objects.filter(permanence=source):
            PermanenceBoard.objects.create(
                permanence=target,
                permanence_date=target.permanence_date,
                permanence_role=permanence_board.permanence_role,
                customer=permanence_board.customer if with_registration else None,
                is_registered_on=(
                    permanence_board.is_registered_on if with_registration else None
                ),
            )

    def delete_boards(self, permanence_id):
        from repanier.models.permanenceboard import PermanenceBoard

        PermanenceBoard.objects.filter(permanence_id=permanence_id).delete()

    def update_boards_date(self, permanence_id, new_date):
        from repanier.models.permanenceboard import PermanenceBoard

        PermanenceBoard.objects.filter(permanence_id=permanence_id).update(
            permanence_date=new_date
        )

    def dashboard_task_stats(self, permanences):
        from repanier.models.permanenceboard import PermanenceBoard

        understaffed = []
        slots = 0
        filled = 0
        for perm in permanences[:5]:
            boards = PermanenceBoard.objects.filter(permanence=perm).select_related(
                "permanence_role"
            )
            roles = {}
            for b in boards:
                rid = b.permanence_role_id
                if rid not in roles:
                    roles[rid] = {"role": b.permanence_role, "filled": 0}
                if b.customer_id is not None:
                    roles[rid]["filled"] += 1
            missing = []
            for r in roles.values():
                # No explicit required count in model; treat roles with 0
                # filled as understaffed
                slots += 1
                if r["filled"] > 0:
                    filled += 1
                else:
                    missing.append(str(r["role"]))
            if missing:
                understaffed.append({"permanence": perm, "missing": missing})
        return {"slots": slots, "filled": filled, "understaffed": understaffed}

    def upcoming_boards(self, customer_id):
        from django.db.models import F

        from repanier.models.permanence import SaleStatus
        from repanier.models.permanenceboard import PermanenceBoard

        now = timezone.now()
        return list(
            PermanenceBoard.objects.filter(
                customer_id=customer_id,
                permanence_date__gte=now,
                permanence__status__lte=SaleStatus.WAIT_FOR_INVOICED,
            ).order_by("permanence_date")[:2]
        )

    def activity_count(self, customer_id, since):
        from repanier.models.permanenceboard import PermanenceBoard

        return PermanenceBoard.objects.filter(
            customer_id=customer_id,
            permanence_date__lt=timezone.now(),
            permanence_date__gte=since,
        ).count()

    def coordinator_boards(self, date_min, date_max):
        from repanier.models.permanenceboard import PermanenceBoard

        return (
            PermanenceBoard.objects.filter(
                permanence_date__range=(date_min, date_max)
            )
            .select_related(
                "permanence", "permanence_role", "customer", "customer__user"
            )
            .order_by("permanence_date", "permanence_id", "permanence_role__id")
        )

    def xlsx_boards(self, permanence):
        from repanier.models.permanenceboard import PermanenceBoard

        return PermanenceBoard.objects.filter(permanence_id=permanence.id).order_by(
            "permanence_role__tree_id", "permanence_role__lft"
        )

    def any_board_exists(self):
        from repanier.models.permanence import SaleStatus
        from repanier.models.permanenceboard import PermanenceBoard

        return (
            PermanenceBoard.objects.filter(
                permanence__status__lte=SaleStatus.WAIT_FOR_INVOICED
            )
            .only("id")
            .exists()
        )

    def board_by_id(self, task_id):
        from repanier.models.permanenceboard import PermanenceBoard

        return (
            PermanenceBoard.objects.filter(id=task_id)
            .select_related("permanence_role", "customer", "permanence")
            .first()
        )

    def boards_of(self, permanence_id):
        from repanier.models.permanenceboard import PermanenceBoard

        return PermanenceBoard.objects.filter(permanence=permanence_id).order_by(
            "permanence_role"
        )

    def board_reader_customer_ids(self, now):
        from repanier.models.permanence import SaleStatus
        from repanier.models.permanenceboard import PermanenceBoard

        return set(
            PermanenceBoard.objects.filter(
                customer__isnull=False,
                permanence__permanence_date__gte=now.date(),
                permanence__status__lt=SaleStatus.SEND,
            ).values_list("customer_id", flat=True)
        )

    def customer_upcoming_boards(self, customer_id, now):
        from repanier.models.permanence import SaleStatus
        from repanier.models.permanenceboard import PermanenceBoard

        return list(
            PermanenceBoard.objects.filter(
                customer=customer_id,
                permanence__permanence_date__gte=now.date(),
                permanence__status__lt=SaleStatus.SEND,
            ).select_related("permanence")
        )

    def task_view(self, request):
        from repanier.views.task_class import TaskView

        return TaskView.as_view()(request)

    def task_history_view(self, request):
        from repanier.views.task_history_class import TaskHistoryView

        return TaskHistoryView.as_view()(request)

    def task_form_ajax(self, request):
        from repanier.views.task_form_ajax import task_form_ajax

        return task_form_ajax(request)


_registered_service = None
_service_cache = None


def register_task_service(service):
    """Register the task-domain adapter (called by repanier-tasks from its
    ``repanier_ready()`` hook). Idempotent."""
    global _registered_service, _service_cache
    _registered_service = service
    _service_cache = None


def reset_task_service():
    """Test helper: drop the registered adapter and the cache."""
    global _registered_service, _service_cache
    _registered_service = None
    _service_cache = None


def get_task_service():
    """Resolve the active task-domain adapter, once.

    Resolution order: an adapter registered by an extension, then the
    phase-1 core-backed default (the models still live in the core app).
    Phase 2 flips the fallback to ``NullTaskService()``.
    """
    global _service_cache
    if _service_cache is None:
        _service_cache = _registered_service or CoreTaskService()
    return _service_cache
