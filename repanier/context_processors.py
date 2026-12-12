from django.conf import settings
from repanier.const import PREPARATION_SW_VERSION
from repanier.middleware import get_query_preserved_filters, get_query_filters
from repanier import apps
from repanier.accounting_policy import AccountingPolicy


def repanier_settings(request):
    from repanier.apps import REPANIER_SETTINGS_HOME_SITE

    user = getattr(request, "user", None)
    if user is not None and user.is_staff:
        # Only in the admin
        return {
            "REPANIER_BOOTSTRAP_FONT": settings.REPANIER_SETTINGS_BOOTSTRAP_FONT_PATH,
            "REPANIER_BOOTSTRAP_CSS": settings.REPANIER_SETTINGS_BOOTSTRAP_CSS_PATH,
            "REPANIER_BOOTSTRAP_ICON": settings.REPANIER_SETTINGS_BOOTSTRAP_ICON_PATH,
            "REPANIER_CUSTOM_CSS": settings.REPANIER_SETTINGS_CUSTOM_CSS_PATH,
            "REPANIER_CUSTOM_REPANIER_CSS": settings.REPANIER_SETTINGS_CUSTOM_REPANIER_CSS_PATH,
            "REPANIER_BOOTSTRAP_JS": settings.REPANIER_SETTINGS_BOOTSTRAP_JS_PATH,
            "REPANIER_HTMX_JS": settings.REPANIER_SETTINGS_HTMX_PATH,
            "REPANIER_GROUP_NAME": settings.REPANIER_SETTINGS_GROUP_NAME,
            "REPANIER_HOME_SITE": REPANIER_SETTINGS_HOME_SITE,
            "REPANIER_DISPLAY_LANGUAGE": settings.DJANGO_SETTINGS_MULTIPLE_LANGUAGE,
            "REPANIER_ACCOUNTING_MODE": AccountingPolicy.accounting_mode(),
            "REPANIER_USE_GROUPS": AccountingPolicy.use_groups(),
            "REPANIER_USE_INVOICE_BY_BASKET": AccountingPolicy.use_invoice_by_basket(),
            "REPANIER_USE_DEPOSITS": AccountingPolicy.use_deposits(),
            "REPANIER_USE_MOBILE_PREPARATION": AccountingPolicy.use_mobile_preparation(),
            "REPANIER_PREPARATION_SW_VERSION": PREPARATION_SW_VERSION,
            "REPANIER_MANAGE_ACCOUNTING": AccountingPolicy.manage_accounting(),
            "REPANIER_MANAGE_BANK_ACCOUNT": AccountingPolicy.manage_bank_account(),
            "REPANIER_MANAGE_MEMBER_BALANCES": AccountingPolicy.manage_member_balances(),
            "form_url": get_query_preserved_filters(),
            "change_list_filter": get_query_filters(),
        }
    else:
        # Only in the "not" admin
        return {
            "REPANIER_BOOTSTRAP_FONT": settings.REPANIER_SETTINGS_BOOTSTRAP_FONT_PATH,
            "REPANIER_BOOTSTRAP_CSS": settings.REPANIER_SETTINGS_BOOTSTRAP_CSS_PATH,
            "REPANIER_BOOTSTRAP_ICON": settings.REPANIER_SETTINGS_BOOTSTRAP_ICON_PATH,
            "REPANIER_CUSTOM_CSS": settings.REPANIER_SETTINGS_CUSTOM_CSS_PATH,
            "REPANIER_CUSTOM_REPANIER_CSS": settings.REPANIER_SETTINGS_CUSTOM_REPANIER_CSS_PATH,
            "REPANIER_BOOTSTRAP_JS": settings.REPANIER_SETTINGS_BOOTSTRAP_JS_PATH,
            "REPANIER_HTMX_JS": settings.REPANIER_SETTINGS_HTMX_PATH,
            "REPANIER_GROUP_NAME": settings.REPANIER_SETTINGS_GROUP_NAME,
            "REPANIER_HOME_SITE": REPANIER_SETTINGS_HOME_SITE,
            "REPANIER_DISPLAY_LANGUAGE": settings.DJANGO_SETTINGS_MULTIPLE_LANGUAGE,
            "REPANIER_ACCOUNTING_MODE": AccountingPolicy.accounting_mode(),
            "REPANIER_USE_GROUPS": AccountingPolicy.use_groups(),
            "REPANIER_USE_INVOICE_BY_BASKET": AccountingPolicy.use_invoice_by_basket(),
            "REPANIER_USE_DEPOSITS": AccountingPolicy.use_deposits(),
            "REPANIER_USE_MOBILE_PREPARATION": AccountingPolicy.use_mobile_preparation(),
            "REPANIER_PREPARATION_SW_VERSION": PREPARATION_SW_VERSION,
            "REPANIER_MANAGE_ACCOUNTING": AccountingPolicy.manage_accounting(),
            "REPANIER_MANAGE_BANK_ACCOUNT": AccountingPolicy.manage_bank_account(),
            "REPANIER_MANAGE_MEMBER_BALANCES": AccountingPolicy.manage_member_balances(),
        }
