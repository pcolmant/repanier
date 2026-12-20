"""Task-domain service boundary (phase 2 of the repanier-tasks extraction).

The core never imports ``LUT_PermanenceRole`` / ``PermanenceBoard``
anymore: every read, write or render on the task domain goes through
``get_task_service()``. The ``repanier-tasks`` package registers its
adapter with ``register_task_service()`` from its ``repanier_ready()``
hook and then owns the domain (models, screens, admin).

When the package is not installed on an instance, the fallback is
``NullTaskService``: task screens 404, permanence exports stay
staff-only, the opening-mail reader filter loses the "registered for a
task" criterion, participation counters and task summaries return
neutral values (0 / "" / empty lists).
"""
import logging
from decimal import Decimal

from django.http import Http404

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

    def task_links_by_customer(self, permanence_id):
        # Task-page links per board customer:
        # {customer_id: [{"url": ..., "label": ...}, ...]}.
        # Empty without the task domain: the contacts list then shows the
        # role names as plain text.
        return {}

    # -- task-domain screens: the core urlconf keeps the URL names and
    # delegates here; without an active domain they are 404. --

    def task_view(self, request):
        raise Http404

    def task_history_view(self, request):
        raise Http404

    def task_form_ajax(self, request):
        raise Http404

    # -- template-tag renderers and admin inline, provided by the domain --

    def render_task_select(self, customer, permanence_board):
        return ""

    def render_task_display(self, permanence_board, request):
        return ""

    def task_inline_classes(self):
        return []

    def role_admin_url(self):
        """The changelist url of the role admin registered by the active
        domain, or None when the domain exposes no admin entry of its own.
        The core toolbar calls this instead of referencing the extension
        app (its admin url names) directly."""
        return None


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

    Resolution order: an adapter registered by the repanier-tasks
    package, then the neutral ``NullTaskService`` fallback.
    """
    global _service_cache
    if _service_cache is None:
        _service_cache = _registered_service or NullTaskService()
    return _service_cache
