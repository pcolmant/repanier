import datetime
import logging

from cms.toolbar_pool import toolbar_pool
from django.conf import settings
from django.core.cache import cache
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _
from menus.menu_pool import menu_pool

from repanier.const import (
    PermanenceName,
    Currency,
)
from repanier.models import Configuration

logger = logging.getLogger(__name__)



# @receiver(pre_save, sender=Configuration)
# def configuration_pre_save(sender, **kwargs):
#     config = kwargs["instance"]
#     if not config.bank_account:
#         config.bank_account = None


@receiver(post_save, sender=Configuration)
def configuration_post_save(sender, **kwargs):
    import repanier.cms_toolbar

    config = kwargs["instance"]
    if config.id is not None:
        settings.REPANIER_SETTINGS_CONFIG = config
        settings.REPANIER_SETTINGS_AUTOMATIC_CLOSING_TIME = config.automatic_closing_time
        settings.REPANIER_SETTINGS_REMINDER_HOURS_BEFORE_CLOSING = (
            config.reminder_hours_before_closing
        )
        settings.REPANIER_SETTINGS_REMINDER_ONLY_FOR_CALLBACK = config.reminder_only_for_callback
        # DB-backed overrides of the per-site ini values, so that the many
        # settings.REPANIER_SETTINGS_* consumers (and the tests using
        # override_settings) keep working unchanged.
        settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER = (
            config.customer_must_confirm_order
        )
        settings.REPANIER_ORDER_CONFIRMATION_GRACE = datetime.timedelta(
            minutes=config.order_confirmation_grace_minutes
        )
        if config.name == PermanenceName.PERMANENCE:
            settings.REPANIER_SETTINGS_PERMANENCES_NAME = _("Permanences")
            settings.REPANIER_SETTINGS_PERMANENCE_ON_NAME = _("Permanence of ")
        elif config.name == PermanenceName.CLOSURE:
            settings.REPANIER_SETTINGS_PERMANENCES_NAME = _("Closures")
            settings.REPANIER_SETTINGS_PERMANENCE_ON_NAME = _("Closure of ")
        elif config.name == PermanenceName.DELIVERY:
            settings.REPANIER_SETTINGS_PERMANENCES_NAME = _("Deliveries")
            settings.REPANIER_SETTINGS_PERMANENCE_ON_NAME = _("Delivery of ")
        elif config.name == PermanenceName.ORDER:
            settings.REPANIER_SETTINGS_PERMANENCES_NAME = _("Orders")
            settings.REPANIER_SETTINGS_PERMANENCE_ON_NAME = _("Order of ")
        elif config.name == PermanenceName.OPENING:
            settings.REPANIER_SETTINGS_PERMANENCES_NAME = _("Openings")
            settings.REPANIER_SETTINGS_PERMANENCE_ON_NAME = _("Opening of ")
        else:
            settings.REPANIER_SETTINGS_PERMANENCES_NAME = _("Distributions")
            settings.REPANIER_SETTINGS_PERMANENCE_ON_NAME = _("Distribution of ")
        settings.REPANIER_SETTINGS_MAX_WEEK_WO_PARTICIPATION = (
            config.max_week_wo_participation
        )
        # Board/task closing mail is always sent (setting removed from UI).
        settings.REPANIER_SETTINGS_SEND_ORDER_MAIL_TO_BOARD = True
        settings.REPANIER_SETTINGS_DISPLAY_ANONYMOUS_ORDER_FORM = (
            config.display_anonymous_order_form
        )
        settings.REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO = config.display_who_is_who
        # The bank account is ini-only (REPANIER_SETTINGS_BANK_ACCOUNT in the
        # site .ini + restart) and is no longer editable from the admin UI.
        # The ini value wins; the DB field is a frozen legacy fallback, used
        # only until the ini defines the setting - with a warning so the ini
        # gets fixed on every site.
        if not getattr(settings, "REPANIER_SETTINGS_BANK_ACCOUNT", None) and (
            config.bank_account
        ):
            logger.warning(
                "Configuration.bank_account is set in the database but "
                "REPANIER_SETTINGS_BANK_ACCOUNT is not defined in the site "
                ".ini: the legacy DB value is used as a fallback. Set the ini "
                "value and restart to make it authoritative."
            )
            settings.REPANIER_SETTINGS_BANK_ACCOUNT = config.bank_account
        settings.REPANIER_SETTINGS_VAT_ID = config.vat_id
        settings.REPANIER_SETTINGS_MEMBERSHIP_FEE = config.membership_fee
        settings.REPANIER_SETTINGS_MEMBERSHIP_FEE_DURATION = config.membership_fee_duration
        settings.REPANIER_SETTINGS_MEMBERSHIP_FEE_FORCED_ON = config.membership_fee_forced_on

        if config.currency == Currency.EUR:
            currency_display = Currency.EUR.label
            settings.REPANIER_SETTINGS_AFTER_AMOUNT = True
        elif config.currency == Currency.LOC:
            currency_display = Currency.LOC.label
            settings.REPANIER_SETTINGS_AFTER_AMOUNT = True
        else:
            currency_display = Currency.CHF.label
            settings.REPANIER_SETTINGS_AFTER_AMOUNT = False

        settings.REPANIER_SETTINGS_CURRENCY_DISPLAY = currency_display
        # SyntaxWarning: invalid escape sequence '\.'
        # Utilisation d'une chaîne brute (recommandé)
        currency_display_xlsx = currency_display.replace(".", r"\.")
        if settings.REPANIER_SETTINGS_AFTER_AMOUNT:
            settings.REPANIER_SETTINGS_CURRENCY_XLSX = f'_ #,##0.00 {currency_display_xlsx} _ ;_ -#,##0.00 {currency_display_xlsx} _ ;_ "-"?? {currency_display_xlsx} _ ;_ @_ '
        else:
            settings.REPANIER_SETTINGS_CURRENCY_XLSX = f'_ {currency_display_xlsx} * #,##0.00_ ;_ {currency_display_xlsx} * -#,##0.00_ ;_ {currency_display_xlsx} * "-"?? _ ;_ @_ '

        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = config.accounting_mode
        settings.REPANIER_SETTINGS_USE_GROUPS = config.use_groups
        settings.REPANIER_SETTINGS_USE_INVOICE_BY_BASKET = config.use_invoice_by_basket
        settings.REPANIER_SETTINGS_USE_DEPOSITS = config.use_deposits
        settings.REPANIER_SETTINGS_USE_MOBILE_PREPARATION = config.use_mobile_preparation

        menu_pool.clear()
        toolbar_pool.unregister(repanier.cms_toolbar.RepanierToolbar)
        toolbar_pool.register(repanier.cms_toolbar.RepanierToolbar)
        cache.clear()
        cache.set("repanier_accounting_mode", config.accounting_mode, None)
        cache.set("repanier_use_groups", bool(config.use_groups), None)
        cache.set("repanier_use_invoice_by_basket", bool(config.use_invoice_by_basket), None)
        cache.set("repanier_use_deposits", bool(config.use_deposits), None)
        cache.set("repanier_use_mobile_preparation", bool(config.use_mobile_preparation), None)
