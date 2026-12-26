import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings


def fake_run_factory(fail_on=None):
    """Fake subprocess.run: pg_dump/tar create their output file, rclone succeeds."""

    def fake_run(cmd, *args, **kwargs):
        prog = cmd[0]
        if fail_on and prog == fail_on:
            return SimpleNamespace(returncode=1, stderr="boom", stdout="")
        if prog == "pg_dump":
            Path(cmd[cmd.index("-f") + 1]).write_bytes(b"PGDUMP")
        elif prog == "tar":
            Path(cmd[2]).write_bytes(b"TAR")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    return fake_run


@override_settings(ADMINS=[("Admin", "admin@example.com")])
class BackupDbCommandTest(TestCase):
    def setUp(self):
        mail.outbox = []
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.backup_dir = Path(self.tmp.name) / "backups"
        self.status_dir = self.backup_dir / "status"

    def _call(self, fail_on=None, *extra):
        with patch(
            "repanier.management.commands.backup_db.subprocess.run",
            side_effect=fake_run_factory(fail_on=fail_on),
        ):
            call_command(
                "backup_db",
                "--backup-dir", str(self.backup_dir),
                "--status-dir", str(self.status_dir),
                "--rclone-remote", "gdrive:test-backups",
                *extra,
            )

    def _status_line(self):
        db_name = settings.DJANGO_SETTINGS_DATABASE_NAME
        return (self.status_dir / f"{db_name}.status").read_text(encoding="utf-8")

    def test_success_writes_ok_status_and_sends_no_mail_by_default(self):
        self._call()
        self.assertTrue(self._status_line().startswith("OK "))
        # Opt-in: without --email-backup, no dump is mailed (quota saving).
        self.assertEqual(mail.outbox, [])

    def test_backup_files_and_dirs_are_owner_only(self):
        # The backups and the status files hold the whole database:
        # directories 0700, files 0600, whatever the umask was.
        self._call()
        db_name = settings.DJANGO_SETTINGS_DATABASE_NAME
        self.assertEqual(self.status_dir.stat().st_mode & 0o777, 0o700)
        site_dir = self.backup_dir / db_name
        self.assertEqual(site_dir.stat().st_mode & 0o777, 0o700)
        bak = next(site_dir.glob(f"{db_name}-db_*.bak"))
        self.assertEqual(bak.stat().st_mode & 0o777, 0o600)
        mig = next(site_dir.glob(f"{db_name}-mig_*.tar.gz"))
        self.assertEqual(mig.stat().st_mode & 0o777, 0o600)
        status_file = self.status_dir / f"{db_name}.status"
        self.assertEqual(status_file.stat().st_mode & 0o777, 0o600)

    def test_files_are_created_owner_only_even_with_a_permissive_umask(self):
        # The command sets umask 077 itself: pg_dump/tar/split create the
        # files 0600 from the first byte, the after-the-fact chmod is only
        # belt-and-braces (audit follow-up).
        old_umask = os.umask(0o022)
        self.addCleanup(os.umask, old_umask)
        self._call()
        db_name = settings.DJANGO_SETTINGS_DATABASE_NAME
        site_dir = self.backup_dir / db_name
        bak = next(site_dir.glob(f"{db_name}-db_*.bak"))
        self.assertEqual(bak.stat().st_mode & 0o777, 0o600)
        mig = next(site_dir.glob(f"{db_name}-mig_*.tar.gz"))
        self.assertEqual(mig.stat().st_mode & 0o777, 0o600)

    def test_email_backup_opt_in_sends_dump_to_admins(self):
        self._call(None, "--email-backup")
        self.assertTrue(self._status_line().startswith("OK "))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["admin@example.com"])
        self.assertIn(settings.DJANGO_SETTINGS_DATABASE_NAME, message.subject)
        self.assertGreaterEqual(len(message.attachments), 1)

    def test_pg_dump_failure_writes_error_status_and_exits_nonzero(self):
        with self.assertRaises(CommandError):
            self._call(fail_on="pg_dump")
        line = self._status_line()
        self.assertTrue(line.startswith("ERROR "))
        self.assertIn("pg_dump", line)
        self.assertEqual(mail.outbox, [])

    def test_rclone_failure_writes_error_status_and_exits_nonzero(self):
        with self.assertRaises(CommandError):
            self._call(fail_on="rclone")
        line = self._status_line()
        self.assertTrue(line.startswith("ERROR "))
        self.assertIn("rclone", line)
        self.assertEqual(mail.outbox, [])


@override_settings(ADMINS=[("Admin", "admin@example.com")])
class BackupDbReportTest(TestCase):
    def setUp(self):
        mail.outbox = []
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.status_dir = Path(self.tmp.name)

    def _write(self, site, status, stamp, message=""):
        (self.status_dir / f"{site}.status").write_text(
            f"{status} {stamp} {message}\n", encoding="utf-8"
        )

    def test_one_summary_mail_lists_only_todays_errors(self):
        now = datetime.now().isoformat(timespec="seconds")
        yesterday = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
        self._write("site_ok", "OK", now)
        self._write("site_bad1", "ERROR", now, "rclone upload failed")
        self._write("site_bad2", "ERROR", now, "pg_dump failed")
        self._write("site_old", "ERROR", yesterday, "old error")
        call_command("backup_db_report", "--status-dir", str(self.status_dir))
        # Exactly ONE mail, listing every failed site of the day (and only those).
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["admin@example.com"])
        self.assertIn("en erreur", message.subject)
        self.assertIn("site_bad1", message.body)
        self.assertIn("site_bad2", message.body)
        self.assertIn("rclone upload failed", message.body)
        self.assertNotIn("site_old", message.body)
        self.assertIn("Sauvegardes OK : 1", message.body)

    def test_no_error_today_sends_no_mail(self):
        self._write("site_ok", "OK", datetime.now().isoformat(timespec="seconds"))
        call_command("backup_db_report", "--status-dir", str(self.status_dir))
        self.assertEqual(mail.outbox, [])

    def test_always_sends_report_even_without_error(self):
        self._write("site_ok", "OK", datetime.now().isoformat(timespec="seconds"))
        call_command(
            "backup_db_report", "--status-dir", str(self.status_dir), "--always"
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Aucune erreur", mail.outbox[0].body)
