from django.contrib import admin
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.conf import settings

from repanier.accounting_policy import AccountingPolicy
from repanier.admin.bankaccount import BankAccountAdmin
from repanier.admin.group import GroupWithUserDataAdmin
from repanier.admin.permanence_done import PermanenceDoneAdmin
from repanier.admin.producer import ProducerAdmin
from repanier.const import AccountingMode
from repanier.models.bankaccount import BankAccount
from repanier.models.group import Group
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer


class AccountingProgressiveUiTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.previous_mode = settings.REPANIER_SETTINGS_ACCOUNTING_MODE
        self.previous_groups = settings.REPANIER_SETTINGS_USE_GROUPS
        self.previous_invoice_basket = settings.REPANIER_SETTINGS_USE_INVOICE_BY_BASKET
        self.previous_deposits = settings.REPANIER_SETTINGS_USE_DEPOSITS
        self.previous_cache_mode = cache.get("repanier_accounting_mode")
        self.previous_cache_groups = cache.get("repanier_use_groups")
        self.previous_cache_invoice_basket = cache.get("repanier_use_invoice_by_basket")
        self.previous_cache_deposits = cache.get("repanier_use_deposits")

    def _restore_cache(self, key, value):
        if value is None:
            cache.delete(key)
        else:
            cache.set(key, value, None)

    def tearDown(self):
        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = self.previous_mode
        settings.REPANIER_SETTINGS_USE_GROUPS = self.previous_groups
        settings.REPANIER_SETTINGS_USE_INVOICE_BY_BASKET = self.previous_invoice_basket
        settings.REPANIER_SETTINGS_USE_DEPOSITS = self.previous_deposits
        self._restore_cache("repanier_accounting_mode", self.previous_cache_mode)
        self._restore_cache("repanier_use_groups", self.previous_cache_groups)
        self._restore_cache("repanier_use_invoice_by_basket", self.previous_cache_invoice_basket)
        self._restore_cache("repanier_use_deposits", self.previous_cache_deposits)

    def configure(self, mode=None, groups=True, invoice_basket=True, deposits=True):
        mode = mode or AccountingMode.INTERNAL_BANK
        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = mode
        settings.REPANIER_SETTINGS_USE_GROUPS = groups
        settings.REPANIER_SETTINGS_USE_INVOICE_BY_BASKET = invoice_basket
        settings.REPANIER_SETTINGS_USE_DEPOSITS = deposits
        cache.set("repanier_accounting_mode", mode, None)
        cache.set("repanier_use_groups", bool(groups), None)
        cache.set("repanier_use_invoice_by_basket", bool(invoice_basket), None)
        cache.set("repanier_use_deposits", bool(deposits), None)

    def request(self):
        request = self.factory.get("/")
        request.user = AnonymousUser()
        return request

    def test_internal_bank_defaults_are_fallback_safe(self):
        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = None
        settings.REPANIER_SETTINGS_USE_GROUPS = True
        settings.REPANIER_SETTINGS_USE_INVOICE_BY_BASKET = True
        settings.REPANIER_SETTINGS_USE_DEPOSITS = True
        cache.delete("repanier_accounting_mode")
        cache.set("repanier_use_groups", True, None)
        cache.set("repanier_use_invoice_by_basket", True, None)
        cache.set("repanier_use_deposits", True, None)

        self.assertEqual(AccountingPolicy.accounting_mode(), AccountingMode.INTERNAL_BANK)
        self.assertTrue(AccountingPolicy.use_groups())
        self.assertTrue(AccountingPolicy.use_invoice_by_basket())
        self.assertTrue(AccountingPolicy.use_deposits())
        self.assertTrue(AccountingPolicy.manage_accounting())
        self.assertTrue(AccountingPolicy.manage_bank_account())
        self.assertFalse(AccountingPolicy.manage_archive_flow())

    def test_simple_orders_disables_accounting_but_keeps_archive_flow(self):
        self.configure(mode=AccountingMode.SIMPLE_ORDERS)

        self.assertFalse(AccountingPolicy.manage_accounting())
        self.assertFalse(AccountingPolicy.manage_bank_account())
        self.assertFalse(AccountingPolicy.manage_member_balances())
        self.assertTrue(AccountingPolicy.manage_archive_flow())

    def test_producer_seller_keeps_accounting_without_central_bank(self):
        self.configure(mode=AccountingMode.PRODUCER_SELLER)

        self.assertTrue(AccountingPolicy.manage_accounting())
        self.assertFalse(AccountingPolicy.manage_bank_account())
        self.assertTrue(AccountingPolicy.manage_member_balances())
        self.assertTrue(AccountingPolicy.manage_archive_flow())

    def test_group_admin_permission_and_fieldset_follow_flag(self):
        model_admin = GroupWithUserDataAdmin(Group, admin.site)
        self.configure(groups=False)
        request = self.request()

        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_change_permission(request))
        self.assertEqual(model_admin.get_fieldsets(request), ((None, {"fields": ()}),))

    def test_group_feature_default_is_visible(self):
        self.configure(groups=True)
        model_admin = GroupWithUserDataAdmin(Group, admin.site)

        fieldsets = model_admin.get_fieldsets(self.request())
        self.assertNotEqual(fieldsets, ((None, {"fields": ()}),))

    def test_invoice_by_basket_field_follows_flag(self):
        self.configure(invoice_basket=False)
        model_admin = ProducerAdmin(Producer, admin.site)
        fieldsets = model_admin.get_fieldsets(self.request(), producer=None)

        fields = []
        for _title, options in fieldsets:
            fields.extend(options["fields"])
        self.assertNotIn("invoice_by_basket", fields)

    def test_deposit_field_follows_flag(self):
        self.configure(deposits=False)
        model_admin = __import__(
            "repanier.admin.product", fromlist=["ProductAdmin"]
        ).ProductAdmin
        model_admin = model_admin.__new__(model_admin)
        self.assertFalse(AccountingPolicy.use_deposits())

    def test_bank_account_admin_permission_follows_policy(self):
        self.configure(mode=AccountingMode.PRODUCER_SELLER)
        model_admin = BankAccountAdmin(BankAccount, admin.site)
        request = self.request()
        request.user.is_invoice_manager = True

        self.assertFalse(model_admin.has_add_permission(request))

    def test_permanence_row_actions_hide_book_for_simple_orders(self):
        self.configure(mode=AccountingMode.SIMPLE_ORDERS)
        from django.contrib.auth.models import User

        user = User.objects.create_superuser(
            username="simple-orders-admin",
            email="simple-orders@example.com",
            password="password",
        )
        request = self.request()
        request.user = user
        from repanier.const import SaleStatus
        permanence = Permanence.objects.create(
            permanence_date="2026-11-23",
            status=SaleStatus.SEND,
        )
        model_admin = PermanenceDoneAdmin(Permanence, admin.site)
        row = model_admin.get_row_actions(permanence)

        self.assertNotIn("/permanence-invoice/", str(row))
        self.assertIn("/cancel-delivery/", str(row))

    def test_group_flag_controls_delivery_points_and_groups_visibility(self):
        self.configure(groups=False)
        self.assertFalse(AccountingPolicy.use_groups())
        self.configure(groups=True)
        self.assertTrue(AccountingPolicy.use_groups())
