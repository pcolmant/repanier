"""The bank account is ini-only: the site .ini value must be loaded at
boot (mysite/common_settings.py) and must win over the legacy DB field.

Without the ini key, saving the Configuration row falls back to the DB
value with a warning, so the missing key is visible on every boot.
"""
from django.conf import settings
from django.test import TestCase, override_settings

from repanier.models.configuration import Configuration

SIGNAL_LOGGER = "repanier.signals.configuration"
LEGACY_DB_VALUE = "BE00 0000 0000 0000"
INI_VALUE = "BE12 3456 7890 1234"


class BankAccountIniTest(TestCase):
    @override_settings(REPANIER_SETTINGS_BANK_ACCOUNT=INI_VALUE)
    def test_ini_value_wins_and_no_warning(self):
        with self.assertNoLogs(SIGNAL_LOGGER, level="WARNING"):
            Configuration.objects.create(
                group_name="Test", name="100", bank_account=LEGACY_DB_VALUE
            )
        self.assertEqual(settings.REPANIER_SETTINGS_BANK_ACCOUNT, INI_VALUE)

    def test_missing_ini_warns_and_falls_back_to_db_value(self):
        # override_settings restores the pre-test value on exit, undoing
        # the fallback assignment the signal makes on the settings object.
        with override_settings(REPANIER_SETTINGS_BANK_ACCOUNT=None):
            with self.assertLogs(SIGNAL_LOGGER, level="WARNING") as cm:
                Configuration.objects.create(
                    group_name="Test", name="100", bank_account=LEGACY_DB_VALUE
                )
            self.assertTrue(
                any("not defined in the site .ini" in m for m in cm.output)
            )
            self.assertEqual(settings.REPANIER_SETTINGS_BANK_ACCOUNT, LEGACY_DB_VALUE)
