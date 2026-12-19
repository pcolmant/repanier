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

    def test_repanier_admin_is_allowed(self):
        self.client.force_login(self.repanier_admin)
        self.assertEqual(self.client.get(self.changelist_url).status_code, 200)

    def test_superuser_is_allowed(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.changelist_url).status_code, 200)


class RepanierGroupContentTest(TestCase):
    """The REPANIER group carries every repanier permission plus whatever
    the installed extensions declare through the permission hook
    (repanier.extensions.group_permissions). The core never references an
    extension app by name: with no extension installed, the group is
    exactly the repanier app permissions."""

    def test_group_carries_repanier_permissions_plus_hook_contributions(self):
        from django.contrib.auth.models import Group, Permission

        from repanier import extensions
        from repanier.const import AuthGroup
        from repanier.models.configuration import Configuration

        Configuration.init_repanier_group()
        group = Group.objects.get(name=AuthGroup.REPANIER)
        expected = set(
            Permission.objects.filter(content_type__app_label="repanier")
        ) | set(extensions.group_permissions(AuthGroup.REPANIER))
        self.assertEqual(set(group.permissions.all()), expected)
        self.assertIn("repanier", set(
            group.permissions.values_list("content_type__app_label", flat=True)
        ))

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
