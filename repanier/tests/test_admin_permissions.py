"""Access rules of the custom admin and ajax endpoints.

The guards must live in the view itself, not only in the menu rendering:
a staff member without the Repanier administrator responsibility, or a
plain member, must be denied even when calling the URL directly.
"""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.models.customer import Customer
from repanier.models.producer import Producer
from repanier.models.staff import Staff


def create_staff_member(
    username,
    is_repanier_admin=False,
    is_order_manager=False,
    is_invoice_manager=False,
    is_product_manager=False,
):
    User = get_user_model()
    user = User.objects.create_user(
        username=username, email=username, password="x", is_staff=True
    )
    customer = Customer.objects.create(
        user=user,
        short_basket_name="Staff {}".format(username.split("@")[0]),
        may_order=True,
    )
    staff = Staff.objects.create(
        customer_responsible=customer,
        is_active=True,
        is_repanier_admin=is_repanier_admin,
        is_order_manager=is_order_manager,
        is_invoice_manager=is_invoice_manager,
        is_product_manager=is_product_manager,
        long_name_v2="Coordination",
    )
    customer.as_staff = staff
    customer.save(update_fields=["as_staff"])
    return user


def create_member(username):
    User = get_user_model()
    user = User.objects.create_user(username=username, email=username, password="x")
    Customer.objects.create(
        user=user,
        short_basket_name="Membre {}".format(username.split("@")[0]),
        may_order=True,
    )
    return user


# The production settings force an https redirect: the plain test client
# needs it off (same override as the other test modules).
@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class ProductDuplicateEndpointsPermissionTest(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = get_user_model().objects.create_superuser(
            username="admin", email="admin@example.com", password="pass"
        )
        self.staff = create_staff_member("staff@example.com", is_repanier_admin=False)
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        self.urls = (
            reverse("admin:product-find-duplicates"),
            reverse("admin:product-merge"),
            reverse("admin:product-duplicate-learning"),
        )

    def test_staff_without_repanier_admin_is_denied(self):
        self.client.force_login(self.staff)
        for url in self.urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_managers_may_report_and_merge_but_not_learn(self):
        from decimal import Decimal

        from repanier.const import OrderUnit, Vat
        from repanier.models.lut import LUT_DepartmentForCustomer
        from repanier.models.product import Product

        department = LUT_DepartmentForCustomer.objects.create(short_name_v2="Rayon")
        left = Product.objects.create(
            producer=self.producer,
            department_for_customer=department,
            long_name_v2="Pomme",
            order_unit=OrderUnit.PC,
            producer_unit_price=Decimal("2.00"),
            customer_unit_price=Decimal("2.00"),
            vat_level=Vat.VAT_100,
            is_active=True,
        )
        right = Product.objects.create(
            producer=self.producer,
            department_for_customer=department,
            long_name_v2="Pomme ",
            order_unit=OrderUnit.PC,
            producer_unit_price=Decimal("2.00"),
            customer_unit_price=Decimal("2.00"),
            vat_level=Vat.VAT_100,
            is_active=True,
        )
        report_url, merge_url, learning_url = self.urls
        merge_screen_url = "{}?left={}&right={}".format(merge_url, left.pk, right.pk)
        order_manager = create_staff_member(
            "orders@example.com", is_order_manager=True
        )
        invoice_manager = create_staff_member(
            "invoices@example.com", is_invoice_manager=True
        )
        for manager in (order_manager, invoice_manager):
            self.client.force_login(manager)
            with self.subTest(manager=manager.username, url="report"):
                self.assertEqual(self.client.get(report_url).status_code, 200)
            with self.subTest(manager=manager.username, url="merge"):
                self.assertEqual(
                    self.client.get(merge_screen_url).status_code, 200
                )
            with self.subTest(manager=manager.username, url="learning"):
                self.assertEqual(self.client.get(learning_url).status_code, 403)

    def test_superuser_may_access(self):
        self.client.force_login(self.admin)
        for url in self.urls:
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (200, 302))

    def test_repanier_admin_denied_on_learning_screen(self):
        # The duplicate review (and the alias screen) is superuser-only,
        # a feature in development: not even the Repanier administrator.
        repanier_admin = create_staff_member(
            "repanieradmin@example.com", is_repanier_admin=True
        )
        self.client.force_login(repanier_admin)
        report_url, merge_url, learning_url = self.urls
        self.assertEqual(self.client.get(report_url).status_code, 200)
        self.assertEqual(self.client.get(learning_url).status_code, 403)

    def test_product_manager_may_report_but_not_merge_or_learn(self):
        # The find-duplicates report is open to every management role so the
        # catalog can be cleaned up; the merge and the review screen keep
        # their own, stricter guards.
        product_manager = create_staff_member(
            "products@example.com", is_product_manager=True
        )
        self.client.force_login(product_manager)
        report_url, merge_url, learning_url = self.urls
        self.assertEqual(self.client.get(report_url).status_code, 200)
        self.assertEqual(self.client.get(merge_url).status_code, 403)
        self.assertEqual(self.client.get(learning_url).status_code, 403)

    def test_anonymous_is_asked_to_login(self):
        for url in self.urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn("login", response["Location"])


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class TestMailConfigAjaxPermissionTest(TestCase):
    def setUp(self):
        cache.clear()
        self.member = create_member("membre@example.com")
        self.staff = create_staff_member("staff2@example.com")

    def test_member_gets_a_404(self):
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("repanier:test_mail_config_ajax"), {"id": "test"}
        )
        self.assertEqual(response.status_code, 404)

    def test_staff_is_allowed(self):
        from unittest.mock import patch

        self.client.force_login(self.staff)
        with patch(
            "repanier.views.test_mail_config_ajax.RepanierEmail.send_test_email",
            return_value=True,
        ) as mock_send:
            response = self.client.post(
                reverse("repanier:test_mail_config_ajax"), {"id": "test"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"#test": True})
        mock_send.assert_called_once()


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class ProductAliasAdminPermissionTest(TestCase):
    def setUp(self):
        cache.clear()
        # In production the interactive staff login adds the REPANIER auth
        # group carrying every repanier model permission: mimic it.
        from django.contrib.auth.models import Group

        from repanier.const import AuthGroup
        from repanier.models.configuration import Configuration

        Configuration.init_repanier_group()
        self.group = Group.objects.get(name=AuthGroup.REPANIER)
        self.admin = get_user_model().objects.create_superuser(
            username="admin", email="admin@example.com", password="pass"
        )
        self.repanier_admin = create_staff_member(
            "repanieradmin@example.com", is_repanier_admin=True
        )
        self.order_manager = create_staff_member(
            "orders@example.com", is_order_manager=True
        )
        self.invoice_manager = create_staff_member(
            "invoices@example.com", is_invoice_manager=True
        )
        for user in (self.repanier_admin, self.order_manager, self.invoice_manager):
            user.groups.add(self.group)
        self.changelist_url = reverse("admin:repanier_productalias_changelist")

    def test_managers_are_denied(self):
        for manager in (self.order_manager, self.invoice_manager):
            self.client.force_login(manager)
            with self.subTest(manager=manager.username):
                self.assertEqual(self.client.get(self.changelist_url).status_code, 403)

    def test_repanier_admin_is_denied(self):
        # The alias screen is superuser-only (feature in development),
        # not even the Repanier administrator.
        self.client.force_login(self.repanier_admin)
        self.assertEqual(self.client.get(self.changelist_url).status_code, 403)

    def test_superuser_is_allowed(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.changelist_url).status_code, 200)


class RepanierGroupContentTest(TestCase):
    """The auth groups derived from the staff roles (see
    Configuration.init_repanier_group):
    - REPANIER (coordination): every repanier permission except the
      superuser-only models (product duplicate decisions, product aliases);
      staff is view-only so the management team stays visible to all;
    - REPANIER_ADMIN: same exclusions, staff permissions in full;
    - REPANIER_PRODUCTS (product encoding): the catalog models only,
      plus view_staff.
    The installed extensions contribute their permissions to the two
    management groups through the hook (repanier.extensions.group_permissions);
    the core never references an extension app by name."""

    def setUp(self):
        from repanier.models.configuration import Configuration

        Configuration.init_repanier_group()

    def _group_perms(self, name):
        from django.contrib.auth.models import Group

        return set(Group.objects.get(name=name).permissions.all())

    def _repanier_perms(self):
        from django.contrib.auth.models import Permission

        return set(Permission.objects.filter(content_type__app_label="repanier"))

    def test_coordination_group_excludes_sensitive_models(self):
        from repanier import extensions
        from repanier.const import AuthGroup
        from repanier.models.configuration import Configuration

        group_perms = self._group_perms(AuthGroup.REPANIER)
        superuser_only = Configuration.REPANIER_SUPERUSER_ONLY_MODELS
        expected = {
            p
            for p in self._repanier_perms()
            if p.content_type.model not in superuser_only
            and not (p.content_type.model == "staff" and p.codename != "view_staff")
        } | set(extensions.group_permissions(AuthGroup.REPANIER))
        self.assertEqual(group_perms, expected)
        for perm in group_perms:
            if perm.content_type.model == "staff":
                self.assertEqual(perm.codename, "view_staff")

    def test_admin_group_has_full_staff_but_not_sensitive_models(self):
        from repanier import extensions
        from repanier.const import AuthGroup
        from repanier.models.configuration import Configuration

        group_perms = self._group_perms(AuthGroup.REPANIER_ADMIN)
        superuser_only = Configuration.REPANIER_SUPERUSER_ONLY_MODELS
        expected = {
            p
            for p in self._repanier_perms()
            if p.content_type.model not in superuser_only
        } | set(extensions.group_permissions(AuthGroup.REPANIER_ADMIN))
        self.assertEqual(group_perms, expected)
        staff_codenames = {
            p.codename
            for p in group_perms
            if p.content_type.model == "staff"
        }
        self.assertEqual(
            staff_codenames, {"add_staff", "change_staff", "delete_staff", "view_staff"}
        )

    def test_products_group_has_catalog_models_only(self):
        from repanier.const import AuthGroup
        from repanier.models.configuration import Configuration

        group_perms = self._group_perms(AuthGroup.REPANIER_PRODUCTS)
        expected_models = Configuration.REPANIER_PRODUCT_MODELS | {"staff"}
        for perm in group_perms:
            self.assertIn(perm.content_type.app_label, ("repanier",))
            self.assertIn(perm.content_type.model, expected_models)
            if perm.content_type.model == "staff":
                self.assertEqual(perm.codename, "view_staff")
        for model in Configuration.REPANIER_PRODUCT_MODELS:
            self.assertIn(model, {p.content_type.model for p in group_perms})


class StaffGroupDerivationTest(TestCase):
    """The auth groups of a staff user are derived from the role flags,
    at login (set_staff_right) and immediately on every Staff save
    (post_save signal) - no need to wait for the next login."""

    def setUp(self):
        from repanier.models.configuration import Configuration

        Configuration.init_webmaster_group()
        Configuration.init_repanier_group()

    def _groups_of(self, user):
        return set(user.groups.values_list("name", flat=True))

    def test_role_to_group_mapping(self):
        from repanier.auth_backend import RepanierAuthBackend

        cases = [
            ({"is_repanier_admin": True}, {"webmaster", "repanier_admin"}),
            ({"is_order_manager": True}, {"webmaster", "repanier"}),
            ({"is_invoice_manager": True}, {"webmaster", "repanier"}),
            ({"is_product_manager": True}, {"webmaster", "repanier_products"}),
        ]
        for i, (flags, expected) in enumerate(cases):
            with self.subTest(flags=flags):
                user = create_staff_member(
                    "role{}@example.com".format(i), **flags
                )
                RepanierAuthBackend.sync_user_groups(user, user.customer.as_staff)
                self.assertEqual(self._groups_of(user), expected)

    def test_staff_save_resyncs_groups_immediately(self):
        from repanier.auth_backend import RepanierAuthBackend

        user = create_staff_member("sig@example.com", is_order_manager=True)
        # create_staff_member fires the post_save signal while as_staff is
        # not linked yet: sync once explicitly, as set_staff_right does.
        RepanierAuthBackend.sync_user_groups(user, user.customer.as_staff)
        self.assertIn("repanier", self._groups_of(user))
        staff = user.customer.as_staff
        staff.is_product_manager = True
        staff.save()
        self.assertIn("repanier_products", self._groups_of(user))
        staff.is_order_manager = False
        staff.is_product_manager = False
        staff.save()
        self.assertEqual(self._groups_of(user), {"webmaster"})


class ConfigurationBankAccountTest(TestCase):
    """The bank account is ini-only: not editable from the admin UI (not
    even for the superuser), displayed read-only from the ini setting, and
    the configuration screen is open to the coordination roles."""

    def _admin(self):
        from django.contrib.admin.sites import AdminSite

        from repanier.admin.configuration import ConfigurationAdmin
        from repanier.models.configuration import Configuration

        return ConfigurationAdmin(Configuration, AdminSite())

    def _request(self, user):
        from django.test import RequestFactory

        request = RequestFactory().get("/admin/repanier/configuration/1/change/")
        request.user = user
        return request

    @staticmethod
    def _flatten(fieldsets):
        flat = []

        def walk(fields):
            for field in fields:
                if isinstance(field, (tuple, list)):
                    walk(field)
                else:
                    flat.append(field)

        for _title, options in fieldsets:
            walk(options["fields"])
        return flat

    def test_bank_account_not_in_form_but_readonly_ini_display(self):
        admin = get_user_model().objects.create_superuser(
            username="admin", email="admin@example.com", password="pass"
        )
        ma = self._admin()
        request = self._request(admin)
        flat = self._flatten(ma.get_fieldsets(request))
        self.assertNotIn("bank_account", flat)
        self.assertIn("bank_account_ini", flat)
        self.assertIn("bank_account_ini", ma.get_readonly_fields(request))

    @override_settings(REPANIER_SETTINGS_BANK_ACCOUNT="BE12 3456 7890 1234")
    def test_bank_account_display_reads_ini(self):
        admin = get_user_model().objects.create_superuser(
            username="admin2", email="admin2@example.com", password="pass"
        )
        ma = self._admin()
        self.assertEqual(ma.bank_account_ini(), "BE12 3456 7890 1234")

    def test_configuration_change_allowed_for_coordination_not_for_product_manager(self):
        ma = self._admin()
        for i, (flags, allowed) in enumerate([
            ({"is_repanier_admin": True}, True),
            ({"is_order_manager": True}, True),
            ({"is_invoice_manager": True}, True),
            ({"is_product_manager": True}, False),
        ]):
            with self.subTest(flags=flags):
                user = create_staff_member("cfg{}@example.com".format(i), **flags)
                from repanier.auth_backend import RepanierAuthBackend

                RepanierAuthBackend.set_user_right(
                    user=user,
                    is_superuser=False,
                    customer=user.customer,
                    staff=user.customer.as_staff,
                )
                self.assertEqual(
                    ma.has_change_permission(self._request(user)), allowed
                )

    def test_core_code_has_no_hard_reference_to_an_extension_app(self):
        # The extensions plug in through the declarative hooks only: no
        # app label, admin url name or extension module may appear as a
        # literal in the core package (test modules excluded: the
        # apps.is_installed(...) skips there are the documented
        # both-sides pattern).
        import re
        from pathlib import Path

        import repanier

        patterns = (
            re.compile(r"""['"]tasks['"]"""),
            re.compile(r"admin:tasks"),
            re.compile(r"tasks_lut_"),
            re.compile(r"models_task"),
        )
        package = Path(repanier.__file__).parent
        offenders = []
        for path in sorted(package.rglob("*.py")):
            if "tests" in path.parts or "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            for pattern in patterns:
                if pattern.search(text):
                    offenders.append("{}: {}".format(path, pattern.pattern))
        self.assertEqual(offenders, [])


class StaffRoleFormTest(TestCase):
    """The staff form role model: administrator implies both manager
    roles, and the invoice-manager role is not offered in
    SIMPLE_ORDERS."""

    def _form_data(self, customer, **overrides):
        data = {
            "long_name_v2": "Coordination",
            "customer_responsible": customer.id,
            "can_be_contacted": True,
            "is_repanier_admin": False,
            "is_order_manager": False,
            "is_invoice_manager": False,
            "is_other_manager": False,
            "is_active": True,
            "login_attempt_counter": "0",
        }
        data.update(overrides)
        return data

    def test_admin_check_implies_both_manager_roles(self):
        from repanier.admin.staff import StaffWithUserDataForm

        customer = Customer.objects.get(user=create_member("form-admin@example.com"))
        form = StaffWithUserDataForm(data=self._form_data(customer, is_repanier_admin=True))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.cleaned_data["is_order_manager"])
        self.assertTrue(form.cleaned_data["is_invoice_manager"])

    def test_invoice_manager_field_hidden_in_simple_orders(self):
        from repanier.admin.staff import StaffWithUserDataAdmin
        from repanier.const import AccountingMode
        from django.contrib import admin as django_admin
        from django.test import RequestFactory

        previous = cache.get("repanier_accounting_mode")
        cache.set("repanier_accounting_mode", AccountingMode.SIMPLE_ORDERS, None)
        try:
            model_admin = StaffWithUserDataAdmin(Staff, django_admin.site)
            request = RequestFactory().get("/admin/repanier/staff/")
            request.user = create_staff_member(
                "fields@example.com", is_repanier_admin=True
            )
            fields = model_admin.get_fields(request)
            self.assertNotIn("is_invoice_manager", fields)
            self.assertIn("is_order_manager", fields)
        finally:
            cache.delete("repanier_accounting_mode")
            if previous is not None:
                cache.set("repanier_accounting_mode", previous, None)

    def test_invoice_manager_field_present_with_accounting(self):
        from repanier.admin.staff import StaffWithUserDataAdmin
        from repanier.const import AccountingMode
        from django.contrib import admin as django_admin
        from django.test import RequestFactory

        previous = cache.get("repanier_accounting_mode")
        cache.set("repanier_accounting_mode", AccountingMode.INTERNAL_BANK, None)
        try:
            model_admin = StaffWithUserDataAdmin(Staff, django_admin.site)
            request = RequestFactory().get("/admin/repanier/staff/")
            request.user = create_staff_member(
                "fields2@example.com", is_repanier_admin=True
            )
            self.assertIn("is_invoice_manager", model_admin.get_fields(request))
        finally:
            cache.delete("repanier_accounting_mode")
            if previous is not None:
                cache.set("repanier_accounting_mode", previous, None)

    def test_role_field_order(self):
        from django.contrib import admin as django_admin
        from django.test import RequestFactory

        from repanier.admin.staff import StaffWithUserDataAdmin
        from repanier.const import AccountingMode

        previous = cache.get("repanier_accounting_mode")
        cache.set("repanier_accounting_mode", AccountingMode.INTERNAL_BANK, None)
        try:
            model_admin = StaffWithUserDataAdmin(Staff, django_admin.site)
            request = RequestFactory().get("/admin/repanier/staff/")
            request.user = create_staff_member(
                "order@example.com", is_repanier_admin=True
            )
            fields = model_admin.get_fields(request)
            roles = [f for f in fields if f.startswith("is_") or f == "can_be_contacted"]
            self.assertEqual(
                roles,
                [
                    "is_repanier_admin",
                    "is_invoice_manager",
                    "is_order_manager",
                    "is_product_manager",
                    "is_other_manager",
                    "can_be_contacted",
                    "is_active",
                ],
            )
        finally:
            cache.delete("repanier_accounting_mode")
            if previous is not None:
                cache.set("repanier_accounting_mode", previous, None)

    def test_role_labels_in_french(self):
        from django.utils.translation import gettext, override

        with override("fr"):
            self.assertEqual(
                gettext("Repanier administrator"), "Administrateur/trice de Repanier"
            )
            self.assertEqual(
                gettext("Offers in payment manager"), "Responsable des paiements"
            )
            self.assertEqual(
                gettext("Offers in preparation manager"), "Responsable des offres"
            )
            self.assertEqual(
                gettext("Product encoding manager"),
                "Responsable du catalogue des produits",
            )
            self.assertEqual(gettext("Other responsibility"), "Autre responsabilité")
            self.assertEqual(
                gettext("Can be contacted"), "Peut être contacté par les membres"
            )
            self.assertEqual(gettext("Active"), "Actif")


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class FinancialRoleSeparationTest(TestCase):
    """Security audit point 1: the financial screens and downloads are
    reserved to the invoice manager (the Repanier administrator implies it,
    plus the superuser). An order manager alone must not reach member or
    producer invoices, balances, or the accounting exports."""

    def setUp(self):
        cache.clear()
        from django.utils import timezone

        from repanier.const import SaleStatus
        from repanier.models.invoice import CustomerInvoice, ProducerInvoice
        from repanier.models.permanence import Permanence
        from repanier.models.producer import Producer

        self.superuser = get_user_model().objects.create_superuser(
            username="root", email="root@example.com", password="pass"
        )
        self.order_manager = create_staff_member(
            "orders@example.com", is_order_manager=True
        )
        self.invoice_manager = create_staff_member(
            "invoices@example.com", is_invoice_manager=True
        )
        self.repanier_admin = create_staff_member(
            "radm@example.com", is_repanier_admin=True
        )
        self.member = create_member("member@example.com")
        self.member_customer = Customer.objects.get(user=self.member)
        self.permanence = Permanence.objects.create(
            permanence_date=timezone.localdate(), status=SaleStatus.CLOSED
        )
        self.invoice = CustomerInvoice.objects.create(
            customer=self.member_customer,
            permanence=self.permanence,
            status=SaleStatus.INVOICED,
        )
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        self.producer_invoice = ProducerInvoice.objects.create(
            producer=self.producer,
            permanence=self.permanence,
            status=SaleStatus.INVOICED,
        )

    def test_may_manage_invoices_per_role(self):
        from repanier.auth_backend import RepanierAuthBackend, may_manage_invoices

        for user, expected in [
            (self.superuser, True),
            (self.order_manager, False),
            (self.invoice_manager, True),
            (self.repanier_admin, True),
            (self.member, False),
        ]:
            with self.subTest(user=user.username):
                customer = Customer.objects.filter(user=user).first()
                RepanierAuthBackend.set_user_right(
                    user=user,
                    is_superuser=user.is_superuser,
                    customer=customer,
                    staff=customer.as_staff if customer else None,
                )
                self.assertEqual(may_manage_invoices(user), expected)

    def test_exports_screen_open_to_order_manager_but_finance_section_hidden(self):
        self.client.force_login(self.order_manager)
        response = self.client.get(reverse("repanier:accounting_exports"))
        self.assertEqual(response.status_code, 200)
        sections = [s["id"] for s in response.context["export_sections"]]
        self.assertNotIn("finance", sections)

        self.client.force_login(self.invoice_manager)
        response = self.client.get(reverse("repanier:accounting_exports"))
        self.assertEqual(response.status_code, 200)
        sections = [s["id"] for s in response.context["export_sections"]]
        self.assertIn("finance", sections)

    def test_financial_download_denied_for_order_manager(self):
        from django.utils import timezone

        year = str(timezone.localdate().year)
        self.client.force_login(self.order_manager)
        for download in ("member", "producer", "accounting_report"):
            with self.subTest(download=download):
                response = self.client.get(
                    reverse("repanier:accounting_exports"),
                    {"download": download, "year": year},
                )
                self.assertEqual(response.status_code, 404)
        # a non-financial download passes the role guard (the page renders)
        response = self.client.get(
            reverse("repanier:accounting_exports"),
            {"download": "customer_purchases", "year": year},
        )
        self.assertEqual(response.status_code, 200)
        # the invoice manager passes the guard on financial downloads too
        self.client.force_login(self.invoice_manager)
        response = self.client.get(
            reverse("repanier:accounting_exports"),
            {"download": "accounting_report", "year": year},
        )
        self.assertEqual(response.status_code, 200)

    def test_download_customer_invoice_role_separation(self):
        from unittest.mock import patch

        from openpyxl import Workbook

        url = reverse("repanier:download_customer_invoice", args=[self.invoice.id])
        with patch(
            "repanier.views.download_customer_invoice.export_invoice",
            return_value=Workbook(),
        ):
            self.client.force_login(self.order_manager)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.client.force_login(self.invoice_manager)
            self.assertEqual(self.client.get(url).status_code, 200)
            # the member still downloads its own invoice
            self.client.force_login(self.member)
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_customer_invoice_view_shows_own_data_to_order_manager(self):
        from unittest.mock import patch

        url = reverse(
            "repanier:customer_invoice_view", args=[self.invoice.id, self.member_customer.id]
        )
        with patch(
            "repanier.views.customer_invoice_class.AccountingPolicy.manage_member_balances",
            return_value=True,
        ):
            self.client.force_login(self.order_manager)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            # the order manager falls back to its own customer: no leak
            self.assertTrue(response.context["my_invoices"])
            self.client.force_login(self.invoice_manager)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.context["my_invoices"])

    def test_customer_history_view_shows_own_data_to_order_manager(self):
        from unittest.mock import patch

        url = reverse("repanier:customer_history_view", args=[self.member_customer.id])
        with patch(
            "repanier.views.customer_history_class.AccountingPolicy.manage_member_balances",
            return_value=True,
        ):
            self.client.force_login(self.order_manager)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["my_invoices"])
            self.client.force_login(self.invoice_manager)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.context["my_invoices"])

    def test_producer_invoice_view_denied_for_order_manager(self):
        from unittest.mock import patch

        url = reverse(
            "repanier:producer_invoice_view", args=[self.producer_invoice.id, self.producer.id]
        )
        with patch(
            "repanier.views.producer_invoice_class.AccountingPolicy.manage_member_balances",
            return_value=True,
        ):
            self.client.force_login(self.order_manager)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.client.force_login(self.invoice_manager)
            self.assertEqual(self.client.get(url).status_code, 200)


# Same override as the other classes above: production settings force an
# https redirect, the plain test client needs it off.
@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class BankAccountAdminPermissionTest(TestCase):
    """Bank movements are financial data: invoice-manager level only.

    The coordination group carries view_bankaccount, but the admin
    changelist/read pages and the import-export export must stay
    reserved to the invoice manager (and the Repanier administrator,
    whose flag implies the invoice manager flag) - audit point 1.
    """

    @classmethod
    def setUpTestData(cls):
        from repanier.models.configuration import Configuration

        Configuration.objects.create(group_name="Test", name="100")
        cls.order_manager = create_staff_member(
            "order@example.com", is_order_manager=True
        )
        cls.invoice_manager = create_staff_member(
            "invoice@example.com", is_invoice_manager=True
        )
        cls.repanier_admin = create_staff_member(
            "radm@example.com", is_repanier_admin=True
        )
        from repanier.auth_backend import RepanierAuthBackend

        for user in (cls.order_manager, cls.invoice_manager, cls.repanier_admin):
            RepanierAuthBackend.set_user_right(
                user=user,
                is_superuser=False,
                customer=user.customer,
                staff=user.customer.as_staff,
            )

    def _changelist(self):
        return reverse("admin:repanier_bankaccount_changelist")

    def _export(self):
        return reverse("admin:repanier_bankaccount_export")

    def test_order_manager_is_denied_changelist_and_export(self):
        self.client.force_login(self.order_manager)
        # No view permission: the changelist and the export are refused.
        self.assertEqual(self.client.get(self._changelist()).status_code, 403)
        self.assertEqual(self.client.get(self._export()).status_code, 403)

    def test_invoice_manager_and_repanier_admin_may_view_and_export(self):
        for user in (self.invoice_manager, self.repanier_admin):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self._changelist()).status_code, 200)
                # GET on the export URL renders the export form (200);
                # the data export itself is a POST, also allowed.
                self.assertEqual(self.client.get(self._export()).status_code, 200)
