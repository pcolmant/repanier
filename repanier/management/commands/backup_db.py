import glob
import os
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError
from repanier.const import DECIMAL_ZERO
from repanier.models.customer import Customer


def _secure_dir(path):
    """A backup directory holds a full database dump: owner-only,
    whatever the umask of the cron user was."""
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)


def _secure_file(path):
    """A backup or status file holds the whole database: owner-only."""
    path.chmod(0o600)


class Command(BaseCommand):
    help = (
        "Backup database and migrations locally and to the rclone remote, then "
        "anonymize inactive customers. Writes a per-site status file used by "
        "backup_db_report to send a single error-summary mail. With --email-backup, "
        "the dump is also sent to ADMINS by email (opt-in, off by default)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--backup-dir",
            type=str,
            default=None,
            help="Base directory to store local backups (e.g. /var/backups/repanier). If omitted, only the rclone remote is used.",
        )
        parser.add_argument(
            "--retention-days",
            type=int,
            default=14,
            help="Number of days to keep local backups when --backup-dir is set (default: 14).",
        )
        parser.add_argument(
            "--split-size-mb",
            type=int,
            default=10,
            help="Max attachment size in MB before splitting email parts (default: 10). Only used with --email-backup.",
        )
        parser.add_argument(
            "--rclone-remote",
            type=str,
            default=None,
            help="Target rclone remote and base path (e.g. gdrive:repanier-db-backups). If set, uploads dump and migrations to Google Drive.",
        )
        parser.add_argument(
            "--rclone-config",
            type=str,
            default=None,
            help="Optional path to rclone.conf (useful under cron/systemd).",
        )
        parser.add_argument(
            "--email-backup",
            action="store_true",
            help="Also send the backup dump to ADMINS by email (default: off — the dump stays on local disk and the rclone remote).",
        )
        parser.add_argument(
            "--status-dir",
            type=str,
            default=None,
            help="Directory of the per-site status file <db>.status (default: <backup-dir>/status). Read by backup_db_report.",
        )

    def handle(self, *args, **options):
        # The dump, the migration archive and the split parts hold the
        # whole database: create them owner-only from the first byte,
        # whatever the umask of the cron user was. The chmod calls below
        # stay as belt-and-braces (audit follow-up: a chmod AFTER pg_dump
        # leaves a window where the file is readable per the umask).
        old_umask = os.umask(0o077)
        db_name = settings.DJANGO_SETTINGS_DATABASE_NAME
        db_user = settings.DJANGO_SETTINGS_DATABASE_USER
        db_password = settings.DJANGO_SETTINGS_DATABASE_PASSWORD
        db_host = settings.DJANGO_SETTINGS_DATABASE_HOST or "127.0.0.1"
        db_port = str(settings.DJANGO_SETTINGS_DATABASE_PORT or "5432")

        backup_dir_opt = options["backup_dir"]
        retention_days = options["retention_days"]
        split_size_mb = options["split_size_mb"]

        status_dir = options["status_dir"]
        if status_dir is None and backup_dir_opt:
            status_dir = str(Path(backup_dir_opt) / "status")
        if status_dir:
            _secure_dir(Path(status_dir))

        def write_status(status, message=""):
            if not status_dir:
                return
            stamp = datetime.now().isoformat(timespec="seconds")
            status_file = Path(status_dir) / f"{db_name}.status"
            status_file.write_text(
                f"{status} {stamp} {message}\n", encoding="utf-8"
            )
            _secure_file(status_file)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = None

        if backup_dir_opt:
            site_backup_dir = Path(backup_dir_opt) / db_name
            _secure_dir(site_backup_dir)
        else:
            temp_dir = tempfile.TemporaryDirectory()
            site_backup_dir = Path(temp_dir.name)

        try:
            db_backup_path = site_backup_dir / f"{db_name}-db_{timestamp}.bak"
            mig_backup_path = site_backup_dir / f"{db_name}-mig_{timestamp}.tar.gz"

            # 1. Dump PostgreSQL format custom (-Fc intègre déjà la compression zlib)
            env = os.environ.copy()
            if db_password:
                env["PGPASSWORD"] = db_password

            dump_cmd = [
                "pg_dump",
                "-Fc",
                "-h", db_host,
                "-p", db_port,
                "-U", db_user,
                "-f", str(db_backup_path),
                db_name,
            ]
            res_db = subprocess.run(dump_cmd, env=env, capture_output=True, text=True)
            if res_db.returncode != 0 or not db_backup_path.exists() or db_backup_path.stat().st_size == 0:
                write_status("ERROR", f"pg_dump failed: {res_db.stderr.strip()[:200]}")
                raise CommandError(f"Database backup failed: {res_db.stderr}")
            # The dump holds the whole database: owner-only right away.
            _secure_file(db_backup_path)

            # 2. Archive des migrations du site
            repanier_path = Path(settings.PROJECT_DIR).parent / "repanier"
            mig_rel_dir = Path("migrations") / settings.DJANGO_SETTINGS_SITE_NAME
            mig_files = list((repanier_path / mig_rel_dir).glob("*.py"))

            if mig_files:
                tar_cmd = [
                    "tar",
                    "-zcf",
                    str(mig_backup_path),
                    "-C",
                    str(repanier_path),
                    *[str(mig_rel_dir / f.name) for f in mig_files],
                ]
                res_mig = subprocess.run(tar_cmd, capture_output=True, text=True)
                if res_mig.returncode != 0:
                    write_status("ERROR", f"migration backup failed: {res_mig.stderr.strip()[:200]}")
                    raise CommandError(f"Migration backup failed: {res_mig.stderr}")
                _secure_file(mig_backup_path)

            # 2b. Envoi vers Google Drive via rclone
            rclone_remote = options["rclone_remote"]
            rclone_config = options["rclone_config"]
            drive_retention_days = options["retention_days"]

            if rclone_remote:
                drive_target = f"{rclone_remote.rstrip('/')}/{db_name}"
                rclone_base_cmd = ["rclone"]
                if rclone_config:
                    rclone_base_cmd.extend(["--config", rclone_config])

                files_to_upload = [str(db_backup_path)]
                if mig_backup_path.exists():
                    files_to_upload.append(str(mig_backup_path))

                for src_file in files_to_upload:
                    copy_cmd = [
                        *rclone_base_cmd,
                        "copy",
                        src_file,
                        drive_target,
                        "--transfers", "4",
                        "--checkers", "8",
                    ]
                    res_rc = subprocess.run(copy_cmd, capture_output=True, text=True)
                    if res_rc.returncode != 0:
                        write_status(
                            "ERROR",
                            f"rclone upload failed for {os.path.basename(src_file)}: {res_rc.stderr.strip()[:200]}",
                        )
                        raise CommandError(
                            f"rclone upload failed for {src_file}: {res_rc.stderr}"
                        )

                self.stdout.write(f"Uploaded backup to {drive_target}")

                if drive_retention_days > 0:
                    cleanup_cmd = [
                        *rclone_base_cmd,
                        "delete",
                        drive_target,
                        "--min-age", f"{drive_retention_days}d",
                    ]
                    res_del = subprocess.run(cleanup_cmd, capture_output=True, text=True)
                    if res_del.returncode != 0:
                        self.stderr.write(f"rclone cleanup warning: {res_del.stderr}")

            # 3. Rotation locale si --backup-dir est défini
            if backup_dir_opt and retention_days > 0:
                cutoff = time.time() - (retention_days * 86400)
                for old_file in site_backup_dir.iterdir():
                    if old_file.is_file() and old_file.stat().st_mtime < cutoff:
                        old_file.unlink()

            # 4. Envoi par e-mail aux ADMINS — opt-in uniquement (--email-backup)
            backup_size = db_backup_path.stat().st_size
            backup_size_mb = backup_size / 1024 / 1024
            if backup_dir_opt:
                self.stdout.write(f"Database backup saved locally ({backup_size_mb:.2f} MB): {db_backup_path}")

            if not options["email_backup"]:
                self.stdout.write(
                    "Email backup disabled (use --email-backup to also send the dump to ADMINS)."
                )
            else:
                split_size_bytes = split_size_mb * 1024 * 1024
                admins = [v for _, v in settings.ADMINS]

                if not admins:
                    self.stdout.write("No ADMINS configured, skipping email dispatch.")
                elif backup_size <= split_size_bytes:
                    email = EmailMultiAlternatives(
                        subject=f"Backup {db_name}",
                        body=f"Backup of database {db_name}\n\nDatabase size : {backup_size_mb:.2f} MB",
                        to=admins,
                    )
                    email.attach_file(str(db_backup_path), "application/octet-stream")
                    if mig_backup_path.exists():
                        email.attach_file(str(mig_backup_path), "application/gzip")
                    try:
                        email.send()
                        self.stdout.write("Single backup email sent.")
                    except Exception as e:
                        self.stderr.write(f"Email sending failed: {e}")
                else:
                    split_prefix = f"{db_backup_path}.part."
                    subprocess.run(
                        ["split", "-b", f"{split_size_mb}M", str(db_backup_path), split_prefix],
                        check=True,
                    )
                    parts = sorted(glob.glob(f"{split_prefix}*"))
                    total_parts = len(parts)
                    try:
                        for idx, part in enumerate(parts, start=1):
                            part_size_mb = os.path.getsize(part) / 1024 / 1024
                            body = (
                                f"Backup of database {db_name} - Part {idx}/{total_parts} ({part_size_mb:.2f} MB)\n\n"
                                f"Rebuild on Linux: cat {db_backup_path.name}.part.* > {db_backup_path.name}\n"
                                f"Restore: pg_restore --username={db_user} --format=c --no-owner --dbname={db_name} {db_backup_path.name}\n"
                            )
                            email = EmailMultiAlternatives(
                                subject=f"Backup {db_name} ({idx}/{total_parts})",
                                body=body,
                                to=admins,
                            )
                            email.attach_file(part, "application/octet-stream")
                            if idx == 1 and mig_backup_path.exists():
                                email.attach_file(str(mig_backup_path), "application/gzip")
                            email.send()
                            self.stdout.write(f"Part {idx}/{total_parts} sent.")
                    except Exception as e:
                        self.stderr.write(f"Failed sending split backup: {e}")
                    finally:
                        for part in parts:
                            if os.path.exists(part):
                                os.remove(part)

            # La sauvegarde elle-même a réussi : statut OK pour le rapport du lendemain 04:00.
            write_status("OK")

            # 5. Anonymisation RGPD des comptes sans historique ni solde
            for customer in Customer.objects.filter(
                represent_this_buyinggroup=False,
                is_group=False,
                is_anonymized=False,
            ):
                if (
                    customer.get_purchase_counter() <= 0
                    and customer.get_participation_counter() <= 0
                    and customer.get_admin_balance().amount == DECIMAL_ZERO
                ):
                    customer.anonymize()
        except CommandError:
            # Statut ERROR déjà écrit par le chemin d'échec concerné.
            raise
        except Exception as e:
            write_status("ERROR", str(e)[:200])
            raise
        finally:
            os.umask(old_umask)
            if temp_dir:
                temp_dir.cleanup()
