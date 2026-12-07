from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = (
        "Send ONE summary email to ADMINS listing the sites whose backup failed today "
        "(per-site status files written by backup_db). No mail is sent when every "
        "backup of the day is OK, unless --always is set. Run once per night, after "
        "the last backup (e.g. 04:00), from a single instance."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--status-dir",
            type=str,
            required=True,
            help="Directory containing the <site>.status files written by backup_db. "
            "No default on purpose: the absolute path is private and is passed by the "
            "cron wrapper script (which is not published).",
        )
        parser.add_argument(
            "--always",
            action="store_true",
            help="Send the report even when there is no error (daily confirmation).",
        )

    def handle(self, *args, **options):
        status_dir = Path(options["status_dir"])
        today = datetime.now().date().isoformat()

        errors = []
        ok_count = 0
        if status_dir.is_dir():
            for status_file in sorted(status_dir.glob("*.status")):
                line = status_file.read_text(encoding="utf-8").strip()
                if not line:
                    continue
                parts = line.split(" ", 2)
                status = parts[0]
                stamp = parts[1] if len(parts) > 1 else ""
                message = parts[2] if len(parts) > 2 else ""
                if not stamp.startswith(today):
                    continue  # only today's runs
                if status == "ERROR":
                    errors.append((status_file.stem, message))
                elif status == "OK":
                    ok_count += 1

        if not errors and not options["always"]:
            self.stdout.write(
                f"No backup error for {today} ({ok_count} OK): no mail sent."
            )
            return

        admins = [email for _, email in settings.ADMINS]
        if not admins:
            raise CommandError("No ADMINS configured: cannot send the backup report.")

        if errors:
            subject = f"Backups en erreur du {today} ({len(errors)} site(s))"
        else:
            subject = f"Rapport de sauvegardes du {today}"
        lines = [f"Date : {today}", f"Sauvegardes OK : {ok_count}", ""]
        if errors:
            lines.append("Sites en ERREUR :")
            lines.extend(f"- {site}: {message}" for site, message in errors)
        else:
            lines.append("Aucune erreur de sauvegarde.")
        email = EmailMultiAlternatives(subject=subject, body="\n".join(lines), to=admins)
        email.send()
        self.stdout.write(
            f"Backup report sent to ADMINS: {len(errors)} error(s), {ok_count} OK."
        )
