"""The group list shows the external-arrivals flag and the member counter.

Two columns on the admin of the groups: the flag telling whether the
group accepts the members arriving from another site (External
arrivals) and the members it counts today (# members, an empty cell
when there is none - like the other optional cells of the admin). The balance columns (Solde, Date de
calcul du solde) are shown only with the INTERNAL_BANK accounting
mode.
"""
from unittest.mock import patch

from django.contrib import admin as django_admin
from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase

from repanier.accounting_policy import AccountingPolicy
from repanier.admin.group import GroupWithUserDataAdmin
from repanier.const import AccountingMode
from repanier.models.customer import Customer
from repanier.models.group import Group


def group_admin():
    # A ModelAdmin is not deep copyable: build one per test instead
    # of sharing it through setUpTestData.
    return GroupWithUserDataAdmin(Group, django_admin.site)


class GroupAdminColumnsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        group_user = User.objects.create_user(
            username="groupe@example.com", email="groupe@example.com", password="x"
        )
        cls.group = Customer.objects.create(
            user=group_user,
            short_basket_name="MonGroupe",
            may_order=True,
            is_group=True,
        )
        member_user = User.objects.create_user(
            username="membre@example.com",
            email="membre@example.com",
            password="x",
        )
        cls.member = Customer.objects.create(
            user=member_user,
            short_basket_name="Membre",
            may_order=True,
            group_id=cls.group.id,
        )

    def test_the_two_columns_belong_to_the_list(self):
        self.assertIn("get_external_arrivals", group_admin().list_display)
        self.assertIn("get_member_counter", group_admin().list_display)

    def test_the_member_widget_lists_members_even_without_delivery_point(self):
        # Legacy mirror groups may predate the delivery-point signal: even
        # without one, the form must list the members (and keep them on
        # save), otherwise they would be invisible and detached.
        from repanier.admin.group import GroupWithUserDataForm
        from repanier.models import LUT_DeliveryPoint

        LUT_DeliveryPoint.objects.filter(group_id=self.group.id).delete()
        form = GroupWithUserDataForm(instance=Group.objects.get(id=self.group.id))
        self.assertIn(
            self.member.id, [c.id for c in form.fields["customers"].initial]
        )
        self.assertIn(
            self.member.id,
            form.fields["customers"].queryset.values_list("id", flat=True),
        )

    def test_the_group_admin_form_builds_with_all_fieldset_fields(self):
        # Extensions may append extra fields to the group fieldsets
        # (hook repanier_group_admin_fieldsets): the admin form must
        # still build - it validates the fieldsets against the form class.
        from django.contrib.admin.sites import AdminSite
        from django.contrib.admin.utils import flatten_fieldsets
        from django.test import RequestFactory
        from repanier.admin.group import GroupWithUserDataAdmin

        group = Group.objects.get(id=self.group.id)
        model_admin = GroupWithUserDataAdmin(Group, AdminSite())
        request = RequestFactory().get("/admin/")
        fieldsets = model_admin.get_fieldsets(request, group)
        form_class = model_admin.get_form(
            request, group, change=True, fields=flatten_fieldsets(fieldsets)
        )
        self.assertTrue(form_class.base_fields)

    def test_a_group_created_in_code_gets_its_delivery_point(self):
        # Same behaviour as the group admin: a group created outside the
        # admin (shell, fixture, passport mirror group) gets its delivery
        # point on first save.
        from repanier.models import LUT_DeliveryPoint

        user = User.objects.create_user(
            username="g2@example.com", email="g2@example.com", password="x"
        )
        group = Customer.objects.create(user=user, short_basket_name="G2", is_group=True)
        delivery_point = LUT_DeliveryPoint.objects.filter(group_id=group.id).first()
        self.assertIsNotNone(delivery_point)
        self.assertEqual(delivery_point.short_name_v2, "G2")
        self.assertTrue(delivery_point.is_active)
        # same when created through the Group proxy
        group2 = Group.objects.create(
            user=User.objects.create_user(
                username="g3@example.com", email="g3@example.com", password="x"
            ),
            short_basket_name="G3",
        )
        self.assertTrue(LUT_DeliveryPoint.objects.filter(group_id=group2.id).exists())

    def test_the_external_arrivals_column_follows_the_flag(self):
        group = Group.objects.get(id=self.group.id)
        self.assertIs(group_admin().get_external_arrivals(group), False)
        Customer.objects.filter(id=self.group.id).update(
            accepts_passport_members=True
        )
        group = Group.objects.get(id=self.group.id)
        self.assertIs(group_admin().get_external_arrivals(group), True)

    def test_the_members_column_counts_without_one_query_per_row(self):
        request = RequestFactory().get("/")
        query_set = group_admin().get_queryset(request)
        group = query_set.get(id=self.group.id)
        # The counter travels with the queryset: one query for the
        # whole list, not one per row - and it counts one member.
        self.assertEqual(group.member_counter, 1)
        self.assertEqual(group_admin().get_member_counter(group), "1")

    def test_a_group_without_member_shows_an_empty_cell(self):
        Customer.objects.filter(id=self.member.id).update(group_id=None)
        request = RequestFactory().get("/")
        query_set = group_admin().get_queryset(request)
        group = query_set.get(id=self.group.id)
        self.assertEqual(group.member_counter, 0)
        self.assertEqual(group_admin().get_member_counter(group), "")


class GroupAdminBalanceColumnsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        group_user = User.objects.create_user(
            username="groupe@example.com", email="groupe@example.com", password="x"
        )
        cls.group = Customer.objects.create(
            user=group_user,
            short_basket_name="MonGroupe",
            may_order=True,
            is_group=True,
        )

    def test_balance_columns_are_shown_only_with_internal_bank(self):
        request = RequestFactory().get("/")
        model_admin = group_admin()
        with patch.object(
            AccountingPolicy,
            "accounting_mode",
            return_value=AccountingMode.INTERNAL_BANK,
        ):
            fields = model_admin.get_list_display(request)
        self.assertIn("get_balance", fields)
        self.assertIn("date_balance", fields)
        for mode in (AccountingMode.PRODUCER_SELLER, AccountingMode.SIMPLE_ORDERS):
            with patch.object(
                AccountingPolicy, "accounting_mode", return_value=mode
            ):
                fields = model_admin.get_list_display(request)
            self.assertNotIn("get_balance", fields, f"balance shown with {mode}")
            self.assertNotIn("date_balance", fields, f"balance date shown with {mode}")
            # The other columns stay, member counter included.
            self.assertIn("get_member_counter", fields)
            self.assertIn("long_basket_name", fields)
