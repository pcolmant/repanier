"""Guard against destructive migrations on the extracted task tables.

Since the phase-2 extraction, ``LUT_PermanenceRole`` and ``PermanenceBoard``
live in the ``repanier-tasks`` package, but their historical tables
(``repanier_lut_permanencerole`` / ``repanier_permanenceboard``) stay in every
existing database. A bare ``makemigrations`` on an existing database
generates a DESTRUCTIVE ``DeleteModel`` for them (it would drop the tables
and their data on the next ``migrate``).

The only legitimate way to remove the models from the core migration state
is a state-only adoption migration (``SeparateDatabaseAndState`` with the
``DeleteModel`` in ``state_operations`` and empty ``database_operations``).

This command scans every migration on disk and fails if it finds a
destructive operation (DeleteModel / RemoveField / AlterModelTable /
RenameModel) on those two models outside a state-only wrapper.

Run it before any ``makemigrations`` on an existing database, and in CI:

    python manage.py check_tasks_tables
"""
from django.core.management.base import BaseCommand, CommandError
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.operations.fields import RemoveField
from django.db.migrations.operations.models import AlterModelTable, DeleteModel, RenameModel
from django.db.migrations.operations.special import SeparateDatabaseAndState

# Historical db_table names of the task-domain models (owned by the
# repanier-tasks package since phase 2), plus the package's own
# TourEstimate table: none of them may ever be dropped/altered by a
# migration outside a state-only adoption.
PROTECTED_MODELS = {"lut_permanencerole", "permanenceboard", "tourestimate"}

DESTRUCTIVE_OPS = (DeleteModel, RemoveField, AlterModelTable, RenameModel)


def _walk(operations, in_state_only):
    """Yield (operation, in_state_only) recursively. Only operations inside
    the ``state_operations`` of a SeparateDatabaseAndState are SQL-free."""
    for op in operations:
        if isinstance(op, SeparateDatabaseAndState):
            yield from _walk(op.state_operations, True)
            yield from _walk(op.database_operations, False)
        else:
            yield op, in_state_only


def _op_model_names(op):
    names = set()
    for attr in ("name_lower", "model_name_lower", "old_name_lower", "new_name_lower"):
        value = getattr(op, attr, None)
        if value:
            names.add(value)
    return names


def find_destructive_task_ops(migrations):
    """Return [(app_label, migration_name, operation)] for every
    destructive operation on the protected task tables."""
    problems = []
    for (app_label, name), migration in sorted(migrations.items()):
        for op, in_state_only in _walk(migration.operations, False):
            if (
                not in_state_only
                and isinstance(op, DESTRUCTIVE_OPS)
                and _op_model_names(op) & PROTECTED_MODELS
            ):
                problems.append((app_label, name, op))
    return problems


class Command(BaseCommand):
    help = (
        "Fail if any migration on disk would destructively alter the "
        "repanier_lut_permanencerole / repanier_permanenceboard / "
        "tasks_tourestimate tables (i.e. a DeleteModel/RemoveField/... "
        "outside a state-only SeparateDatabaseAndState adoption)."
    )

    def handle(self, *args, **options):
        loader = MigrationLoader(None, ignore_no_migrations=True)
        problems = find_destructive_task_ops(loader.disk_migrations)
        if problems:
            lines = [
                "Destructive migration(s) on the protected task tables "
                "(repanier_lut_permanencerole / repanier_permanenceboard / "
                "tasks_tourestimate):"
            ]
            for app_label, name, op in problems:
                lines.append(f"  - {app_label}.{name}: {op!r}")
            lines.append(
                "The models are owned by the repanier-tasks package; the core "
                "may only forget them via a state-only adoption migration "
                "(SeparateDatabaseAndState, state_operations only)."
            )
            raise CommandError("\n".join(lines))
        self.stdout.write(
            "OK: no destructive migration on the task tables "
            f"({len(loader.disk_migrations)} migrations scanned)."
        )
