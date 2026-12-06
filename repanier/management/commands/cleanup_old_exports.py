import os
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from repanier.models.permanence import Permanence
from repanier.xlsx.export_file import EXPORT_DIR


class Command(BaseCommand):
    help = (
        "Delete order list exports (xlsx) older than N days and clear the "
        "matching Permanence.export_xlsx references.\n"
        "Read-only outside MEDIA_ROOT/exports and the two export fields. "
        "--dry-run lists what would be removed."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=30,
            help="Exports older than this many days are removed (défaut : 30).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Affiche ce qui serait supprimé sans rien modifier.",
        )

    def handle(self, *args, **options):
        days = options["days"]
        dry_run = options["dry_run"]
        cutoff = timezone.now() - timedelta(days=days)

        removed = 0
        permanences = Permanence.objects.filter(
            export_generated_on__lt=cutoff
        ).exclude(export_xlsx="")
        for permanence in permanences:
            path = os.path.join(settings.MEDIA_ROOT, permanence.export_xlsx)
            if dry_run:
                self.stdout.write(f"[dry-run] {permanence.id} {path}")
            else:
                if os.path.isfile(path):
                    os.remove(path)
                    removed += 1
                permanence.export_xlsx = ""
                permanence.export_generated_on = None
                permanence.save(update_fields=["export_xlsx", "export_generated_on"])

        # Orphan directories (no permanence row pointing at them anymore)
        root = os.path.join(settings.MEDIA_ROOT, EXPORT_DIR)
        if os.path.isdir(root):
            for entry in os.listdir(root):
                directory = os.path.join(root, entry)
                if not os.path.isdir(directory):
                    continue
                if dry_run:
                    if not os.listdir(directory):
                        self.stdout.write(f"[dry-run] rmdir {directory}")
                elif not os.listdir(directory):
                    os.rmdir(directory)

        if dry_run:
            self.stdout.write("Dry-run: aucune modification.")
        else:
            self.stdout.write(f"{removed} export(s) supprimé(s) (>{days} jours).")
