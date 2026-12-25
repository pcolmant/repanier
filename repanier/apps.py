import logging
import sys
import time
import warnings
from decimal import setcontext, DefaultContext, ROUND_HALF_UP

from django.apps import AppConfig
from django.conf import settings
from django.db import connection
from django.utils import translation
from django.utils.translation import gettext_lazy as _

# --- SOLUTION GLOBALE ---
# On ignore globalement cet avertissement précis dès le chargement du module
warnings.filterwarnings(
    "ignore",
    message="Accessing the database during app initialization is discouraged.",
    category=RuntimeWarning,
)

logger = logging.getLogger(__name__)

DJANGO_IS_MIGRATION_RUNNING = "makemigrations" in sys.argv or "migrate" in sys.argv

# Runtime settings live on django.conf.settings only: consumers read them as
# settings.REPANIER_SETTINGS_* (LazySettings attribute access is live, so the
# value is always the current one, and override_settings works in tests).
# The per-site ini may seed some of them at boot (mysite/common_settings.py);
# the Configuration post_save signal overwrites them from the DB row on every
# boot and every save. These defaults make the names always exist, even when
# the database is unreachable at boot.
REPANIER_SETTINGS_DEFAULTS = {
    "REPANIER_SETTINGS_CONFIG": None,
    "REPANIER_SETTINGS_AUTOMATIC_CLOSING_TIME": None,
    "REPANIER_SETTINGS_REMINDER_HOURS_BEFORE_CLOSING": 0,
    "REPANIER_SETTINGS_REMINDER_ONLY_FOR_CALLBACK": True,
    "REPANIER_SETTINGS_CURRENCY_DISPLAY": None,
    "REPANIER_SETTINGS_CURRENCY_XLSX": None,
    "REPANIER_SETTINGS_AFTER_AMOUNT": None,
    "REPANIER_SETTINGS_DISPLAY_ANONYMOUS_ORDER_FORM": None,
    "REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO": None,
    "REPANIER_SETTINGS_MAX_WEEK_WO_PARTICIPATION": None,
    "REPANIER_SETTINGS_MEMBERSHIP_FEE": None,
    "REPANIER_SETTINGS_MEMBERSHIP_FEE_DURATION": None,
    "REPANIER_SETTINGS_MEMBERSHIP_FEE_FORCED_ON": None,
    "REPANIER_SETTINGS_NOTIFICATION": None,
    "REPANIER_SETTINGS_PERMANENCES_NAME": _("Permanences"),
    "REPANIER_SETTINGS_PERMANENCE_ON_NAME": _("Permanence on "),
    "REPANIER_SETTINGS_SEND_ABSTRACT_ORDER_MAIL_TO_CUSTOMER": None,
    "REPANIER_SETTINGS_SEND_INVOICE_MAIL_TO_CUSTOMER": None,
    "REPANIER_SETTINGS_SEND_ORDER_MAIL_TO_BOARD": True,
    "REPANIER_SETTINGS_BANK_ACCOUNT": None,
    "REPANIER_SETTINGS_VAT_ID": None,
    "REPANIER_SETTINGS_ACCOUNTING_MODE": None,
    "REPANIER_SETTINGS_USE_GROUPS": True,
    "REPANIER_SETTINGS_USE_INVOICE_BY_BASKET": True,
    "REPANIER_SETTINGS_USE_DEPOSITS": True,
    "REPANIER_SETTINGS_USE_MOBILE_PREPARATION": False,
}


def __getattr__(name):
    # Backward compatibility for extensions still reading
    # repanier.apps.REPANIER_SETTINGS_*: redirect to the live settings value.
    # A module-level __getattr__ is only called when the name is not already
    # in this module's dict. Known names fall back to the defaults so that
    # even a top-level `from repanier.apps import REPANIER_SETTINGS_X` during
    # app loading (before ready() seeded the settings) keeps working.
    if name in REPANIER_SETTINGS_DEFAULTS:
        return getattr(settings, name, REPANIER_SETTINGS_DEFAULTS[name])
    if name.startswith("REPANIER_SETTINGS_") and hasattr(settings, name):
        return getattr(settings, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class RepanierConfig(AppConfig):
    name = "repanier"
    verbose_name = "Repanier"

    def ready(self):
        # Seed the runtime settings defaults first, so the names always exist
        # even if the database is unreachable below (ini values win when set).
        for setting_name, default in REPANIER_SETTINGS_DEFAULTS.items():
            if not hasattr(settings, setting_name):
                setattr(settings, setting_name, default)

        import repanier.signals  # noqa

        # https://docs.python.org/3/library/decimal.html#working-with-threads
        DefaultContext.rounding = ROUND_HALF_UP
        setcontext(DefaultContext)

        # Boucle de sécurité pour s'assurer que PostgreSQL est prêt
        db_started = False
        while not db_started:
            try:
                db_started = connection.cursor() is not None
            except Exception:
                logger.info("Waiting for database connection")
                print("---- repanier:apps.py - ready : Waiting for database connection")
                time.sleep(1)

        try:
            from repanier.models.configuration import Configuration
            from repanier.models.notification import Notification
            from repanier.const import DECIMAL_ONE

            translation.activate(settings.LANGUAGE_CODE)

            notification = Notification.objects.filter(id=DECIMAL_ONE).first()
            if notification is None:
                notification = Notification.objects.create()
            notification.save()

            Configuration.init_repanier()

            if not settings.DEBUG and settings.REPANIER_SETTINGS_SEND_AN_EMAIL_ON_START_UP:
                from repanier.email.email import RepanierEmail
                RepanierEmail.send_startup_email(sys.argv[0])
                print("---- repanier:apps.py - ready : Start-up email sent")

        except Exception as error_str:
            logger.error("##################################")
            logger.error(error_str)
            logger.error("##################################")
        finally:
            # Whatever happened above, do not leak the cached Site into
            # processes that switch database afterwards: the test runner
            # creates the test DB after apps.ready() and would otherwise
            # see the dev/prod Site instead of example.com.
            from django.contrib.sites.models import Site

            Site.objects.clear_cache()

        # The extension boundary: initialize the installed extensions
        # (see repanier.extensions). A broken extension is logged, it
        # never blocks the boot of the core.
        from repanier import checks  # noqa: F401 - registers the system checks
        from repanier import extensions

        extensions.ready()