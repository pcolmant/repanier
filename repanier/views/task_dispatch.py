"""Thin URL wrappers for the task-domain screens.

The URL names stay in the core urlconf (templates and tests reverse
``repanier:task_view`` / ``repanier:task_history_view`` /
``repanier:task_form_ajax``); the implementation is delegated to the
active task-domain service (``repanier/services/tasks.py``), so the
repanier-tasks package can own the screens when installed while the
core fallback keeps serving them until phase 2 (models move).
"""
from repanier.services.tasks import get_task_service


def task_view(request):
    return get_task_service().task_view(request)


def task_history_view(request):
    return get_task_service().task_history_view(request)


def task_form_ajax(request):
    return get_task_service().task_form_ajax(request)
