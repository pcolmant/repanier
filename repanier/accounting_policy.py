from django.conf import settings
from django.core.cache import cache

from repanier.const import AccountingMode, DECIMAL_ONE


class AccountingPolicy:
    @classmethod
    def accounting_mode(cls):
        cached = cache.get("repanier_accounting_mode")
        if cached is not None:
            return cached
        value = getattr(settings, "REPANIER_SETTINGS_ACCOUNTING_MODE", None)
        if value is None:
            try:
                from repanier.models.configuration import Configuration

                value = (
                    Configuration.objects.filter(id=DECIMAL_ONE)
                    .values_list("accounting_mode", flat=True)
                    .first()
                )
            except Exception:
                value = None
        if value is None:
            value = AccountingMode.INTERNAL_BANK
        cache.set("repanier_accounting_mode", value, None)
        return value

    @classmethod
    def _get_bool_setting(cls, cache_key, app_attr, db_field, default):
        cached = cache.get(cache_key)
        if cached is not None:
            return bool(cached)
        value = getattr(settings, app_attr, None)
        if value is None:
            try:
                from repanier.models.configuration import Configuration

                value = (
                    Configuration.objects.filter(id=DECIMAL_ONE)
                    .values_list(db_field, flat=True)
                    .first()
                )
            except Exception:
                value = None
        if value is None:
            value = default
        value = bool(value)
        cache.set(cache_key, value, None)
        return value

    @classmethod
    def use_groups(cls):
        return cls._get_bool_setting("repanier_use_groups", "REPANIER_SETTINGS_USE_GROUPS", "use_groups", True)

    @classmethod
    def use_invoice_by_basket(cls):
        return cls._get_bool_setting("repanier_use_invoice_by_basket", "REPANIER_SETTINGS_USE_INVOICE_BY_BASKET", "use_invoice_by_basket", True)

    @classmethod
    def use_deposits(cls):
        return cls._get_bool_setting("repanier_use_deposits", "REPANIER_SETTINGS_USE_DEPOSITS", "use_deposits", True)

    @classmethod
    def use_mobile_preparation(cls):
        return cls._get_bool_setting("repanier_use_mobile_preparation", "REPANIER_SETTINGS_USE_MOBILE_PREPARATION", "use_mobile_preparation", False)

    @classmethod
    def manage_accounting(cls):
        return cls.accounting_mode() != AccountingMode.SIMPLE_ORDERS

    @classmethod
    def manage_bank_account(cls):
        return cls.manage_accounting() and cls.accounting_mode() == AccountingMode.INTERNAL_BANK

    @classmethod
    def manage_member_balances(cls):
        return cls.manage_accounting() and cls.accounting_mode() != AccountingMode.SIMPLE_ORDERS

    @classmethod
    def manage_permanence_accounting(cls):
        return cls.manage_accounting()

    @classmethod
    def manage_archive_flow(cls):
        # Archiving is allowed for every mode except INTERNAL_BANK,
        # where the bank flow owns the permanence lifecycle.
        return not cls.is_internal_bank()

    @classmethod
    def is_internal_bank(cls):
        return cls.accounting_mode() == AccountingMode.INTERNAL_BANK

    @classmethod
    def is_producer_seller(cls):
        return cls.accounting_mode() == AccountingMode.PRODUCER_SELLER

    @classmethod
    def is_simple_orders(cls):
        return cls.accounting_mode() == AccountingMode.SIMPLE_ORDERS
