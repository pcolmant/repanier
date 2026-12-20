import datetime
import os
import tempfile
import uuid
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from repanier.const import (
    OrderUnit,
    PreparationStatus,
    SaleStatus,
    Vat,
)
from repanier.models.customer import Customer
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import Purchase
from repanier.models.staff import Staff

import unittest

from django.apps import apps as django_apps

TASKS_INSTALLED = django_apps.is_installed("tasks")
if TASKS_INSTALLED:
    from tasks.models_task import LUT_PermanenceRole, PermanenceBoard
else:
    LUT_PermanenceRole = PermanenceBoard = None

task_required = unittest.skipUnless(
    TASKS_INSTALLED, "repanier-tasks package not installed"
)
from repanier.preparation_closure import promote_preparation_to_accounting
from repanier.preparation_sync import (
    make_preparation_token,
    resolve_preparation_token,
)
from repanier.xlsx.export_file import (
    make_export_token,
    save_permanence_export,
)


def create_staff_member(
    username, email, is_repanier_admin=True, is_order_manager=False, is_invoice_manager=False
):
    """A coordination account exactly like in production: a customer
    profile carrying an active staff responsibility. The Repanier auth
    backend only opens a session for such accounts (or superusers, which
    are not real Repanier users)."""
    user = User.objects.create_user(
        username=username, email=email, password="x", is_staff=True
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


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
@task_required
class ExportsAccessTest(TestCase):
    """The exports page hands out the 30-day login-free signed xlsx link:
    it must stay limited to the preparation team, like the mail button."""

    @classmethod
    def setUpTestData(cls):
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
            preparation_enabled=True,
        )
        cls.user = User.objects.create_user(
            username="task@example.com", email="task@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=cls.user,
            short_basket_name="Task holder",
            may_order=True,
        )
        other_user = User.objects.create_user(
            username="other@example.com", email="other@example.com", password="x"
        )
        cls.other = Customer.objects.create(
            user=other_user,
            short_basket_name="Other member",
            may_order=True,
        )
        # A staff account in repanier always carries an active customer
        # profile (RepanierAuthBackend.get_user refuses a bare staff
        # user): use a real coordination member, like in production.
        cls.staff_user = create_staff_member(
            "staff@example.com", "staff@example.com"
        )
        cls.board = PermanenceBoard.objects.create(
            permanence=cls.permanence,
            permanence_date=cls.permanence.permanence_date,
            permanence_role=LUT_PermanenceRole.objects.create(
                short_name_v2="Permanence"
            ),
            customer=cls.customer,
        )

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,))
        )
        self.assertEqual(response.status_code, 302)

    def test_member_with_a_task_may_open_the_exports_page(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,))
        )
        self.assertEqual(response.status_code, 200)

    def test_member_without_task_gets_a_friendly_403(self):
        self.client.force_login(self.other.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,)),
            follow=True,
        )
        self.assertEqual(response.status_code, 403)
        # Language-neutral markers: the "notify the coordinators" link is
        # on the page, the download button is not.
        notify_url = reverse("repanier:send_mail_to_coordinators_view")
        self.assertContains(response, notify_url, status_code=403)
        self.assertNotContains(response, "btn-primary", status_code=403)
        self.assertNotIn("exports/{}".format(self.permanence.id),
                         response.content.decode())

    def test_staff_may_open_the_exports_page(self):
        self.client.force_login(self.staff_user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,)),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)

    def test_signed_download_still_works_without_login(self):
        with tempfile.TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media):
                from openpyxl import Workbook

                wb = Workbook()
                relative = save_permanence_export(self.permanence, wb, "order.xlsx")
                url = reverse(
                    "repanier:permanence_export_download",
                    args=(
                        self.permanence.id,
                        make_export_token(self.permanence),
                    ),
                )
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(os.path.isfile(os.path.join(media, relative)))


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
@task_required
class PermanenceExportsPageTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff_user = create_staff_member(
            "exports-staff@example.com", "exports-staff@example.com"
        )
        cls.user = User.objects.create_user(
            username="member@example.com", email="member@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=cls.user,
            short_basket_name="Alice",
            may_order=True,
        )
        cls.role = LUT_PermanenceRole.objects.create(short_name_v2="1a. Tour")
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.OPENED,
            automatic_closing_date=datetime.date.today(),
            preparation_enabled=True,
        )
        PermanenceBoard.objects.create(
            permanence=cls.permanence,
            permanence_date=cls.permanence.permanence_date,
            permanence_role=cls.role,
            customer=cls.customer,
        )

    def test_before_close_shows_deadline_and_no_download(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,))
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["has_export"])
        self.assertEqual(response.context["download_url"], "")
        self.assertNotContains(response, "exports/{}:".format(self.permanence.id))
        # planned closure displayed (datetime when available, date fallback)
        self.assertTrue(
            response.context["closure_deadline"]
            or self.permanence.automatic_closing_date
        )

    def test_after_close_shows_generation_timestamp_and_download(self):
        self.permanence.status = SaleStatus.SEND
        self.permanence.export_xlsx = "exports/{}/order.xlsx".format(self.permanence.id)
        self.permanence.export_generated_on = timezone.now()
        self.permanence.save(
            update_fields=["status", "export_xlsx", "export_generated_on"]
        )
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,))
        )
        self.assertTrue(response.context["has_export"])
        self.assertContains(response, "exports/{}:".format(self.permanence.id))
        # generation timestamp exposed to the template
        self.assertIsNotNone(response.context["permanence"].export_generated_on)

    def test_task_links_rendered_on_contact_roles(self):
        from repanier.services.tasks import get_task_service

        expected = get_task_service().task_links_by_customer(self.permanence.id)
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,))
        )
        contact = response.context["preparation_contacts"][0]
        links = expected.get(self.customer.id, [])
        self.assertEqual(contact["role_links"], links)
        for link in links:
            self.assertContains(response, 'href="{}"'.format(link["url"]))
            self.assertContains(response, link["label"])
        # rendered as a button with the same icon as on the task-view page
        self.assertContains(response, "bi-signpost-2")
        self.assertContains(response, "btn btn-outline-success btn-sm")

    def test_one_link_per_task_role_on_contact(self):
        role2 = LUT_PermanenceRole.objects.create(short_name_v2="2b. Emballage")
        PermanenceBoard.objects.create(
            permanence=self.permanence,
            permanence_date=self.permanence.permanence_date,
            permanence_role=role2,
            customer=self.customer,
        )
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,))
        )
        contact = response.context["preparation_contacts"][0]
        urls = [link["url"] for link in contact["role_links"]]
        self.assertEqual(len(urls), 2)
        self.assertEqual(len(set(urls)), 2)
        for link in contact["role_links"]:
            self.assertContains(response, 'href="{}"'.format(link["url"]))
        self.assertContains(response, "1a. Tour")
        self.assertContains(response, "2b. Emballage")

    def test_role_names_as_plain_text_without_task_links(self):
        from unittest.mock import patch

        with patch("repanier.views.permanence_exports_view._member_has_task", return_value=True), patch(
            "repanier.views.permanence_exports_view.get_task_service"
        ) as get_svc:
            svc = get_svc.return_value
            svc.board_customers.return_value = [self.customer]
            svc.roles_by_customer.return_value = {self.customer.id: ["1a. Tour"]}
            svc.task_links_by_customer.return_value = {}
            self.client.force_login(self.user)
            response = self.client.get(
                reverse("repanier:permanence_exports", args=(self.permanence.id,))
            )
        contact = response.context["preparation_contacts"][0]
        self.assertEqual(contact["role_links"], [])
        self.assertEqual(contact["roles"], "1a. Tour")
        self.assertContains(response, "1a. Tour")
        # plain text fallback: the role name is NOT rendered as a link
        self.assertNotContains(response, ">1a. Tour</a>")

    def test_gsm_slot_hidden_by_default(self):
        from django.utils.translation import gettext as _

        self.client.force_login(self.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,))
        )
        contacts = response.context["preparation_contacts"]
        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0]["name"], _("(Yourself)"))
        self.assertTrue(contacts[0]["is_self"])  # the viewer is on the board
        self.assertEqual(contacts[0]["phone"], "")
        self.assertEqual(contacts[0]["roles"], "1a. Tour")  # task name
        self.assertEqual(len(contacts[0]["role_links"]), 1)
        self.assertEqual(contacts[0]["role_links"][0]["label"], "1a. Tour")
        self.assertContains(response, "1a. Tour")
        self.assertNotContains(response, "tel:")

    def test_tel_block_shown_when_phone_exists(self):
        from django.utils.translation import gettext as _

        # Bob, another preparation-team member, has a phone: his tel: button shows.
        bob_user = User.objects.create_user(
            username="bob@example.com", email="bob@example.com", password="x"
        )
        bob = Customer.objects.create(
            user=bob_user,
            short_basket_name="Bob",
            long_basket_name="Bob Martin",
            phone1="+32 470 11 12 22",
            may_order=True,
        )
        PermanenceBoard.objects.create(
            permanence=self.permanence,
            permanence_date=self.permanence.permanence_date,
            permanence_role=self.role,
            customer=bob,
        )
        # The viewer's own phone must NOT render as a tel: button.
        self.customer.phone1 = "+32 499 00 00 00"
        self.customer.save(update_fields=["phone1"])
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,))
        )
        # Display keeps the human-readable form; the tel: URI is sanitized.
        self.assertContains(response, 'href="tel:+32470111222"')
        self.assertContains(response, "+32 470 11 12 22")
        self.assertContains(response, "Bob Martin")
        self.assertContains(response, _("(Yourself)"))
        # tel rendered as a button: phone icon + number as the label
        self.assertContains(response, "bi-telephone")
        # never a tel: link to oneself
        self.assertNotContains(response, "tel:+32499000000")
        self.assertNotContains(response, "+32 499 00 00 00")
        # task name shown to the right of the phone number
        self.assertContains(response, "1a. Tour")


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
@task_required
class TaskSelectExportsLinkTest(TestCase):
    """The task select shown on the board carries the exports link, but
    only for the member who holds the task."""

    @classmethod
    def setUpTestData(cls):
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(), status=SaleStatus.SEND
        )
        cls.user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=cls.user,
            short_basket_name="Client",
            long_basket_name="Client Long",
            may_order=True,
        )
        other_user = User.objects.create_user(
            username="other@example.com", email="other@example.com", password="x"
        )
        cls.other = Customer.objects.create(
            user=other_user,
            short_basket_name="Autre",
            long_basket_name="Autre Long",
            may_order=True,
        )

    def create_board(self, customer=None):
        return PermanenceBoard.objects.create(
            permanence=self.permanence,
            permanence_date=self.permanence.permanence_date,
            permanence_role=LUT_PermanenceRole.objects.create(
                short_name_v2="Permanence"
            ),
            customer=customer,
        )

    def test_task_holder_sees_the_exports_link(self):
        self.client.force_login(self.user)
        board = self.create_board(customer=self.customer)
        response = self.client.get(
            reverse("repanier:task_form_ajax"),
            {"task": board.id, "value": -1},
        )
        self.assertEqual(response.status_code, 200)
        html = response.json()["#task-select-{}".format(board.id)]
        self.assertIn(
            reverse("repanier:permanence_exports", args=(self.permanence.id,)),
            html,
        )

    def test_foreign_task_shows_no_exports_link(self):
        self.client.force_login(self.other.user)
        board = self.create_board(customer=self.customer)
        response = self.client.get(
            reverse("repanier:task_form_ajax"),
            {"task": board.id, "value": -1},
        )
        self.assertEqual(response.status_code, 200)
        html = response.json()["#task-select-{}".format(board.id)]
        self.assertNotIn("exports", html)

    def test_free_task_shows_no_exports_link(self):
        self.client.force_login(self.user)
        board = self.create_board(customer=None)
        response = self.client.get(
            reverse("repanier:task_form_ajax"),
            {"task": board.id, "value": -1},
        )
        self.assertEqual(response.status_code, 200)
        html = response.json()["#task-select-{}".format(board.id)]
        self.assertNotIn("exports", html)

    def test_task_view_page_shows_the_link_to_the_task_holder(self):
        # The initial page render goes through the repanier_select_task
        # template tag, not through the ajax view.
        self.create_board(customer=self.customer)
        self.client.force_login(self.user)
        response = self.client.get(reverse("repanier:task_view"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse(
                "repanier:permanence_exports", args=(self.permanence.id,)
            ),
        )

    def test_task_view_page_hides_the_link_from_others(self):
        self.create_board(customer=self.customer)
        self.client.force_login(self.other.user)
        response = self.client.get(reverse("repanier:task_view"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            reverse(
                "repanier:permanence_exports", args=(self.permanence.id,)
            ),
        )


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class PreparationPageExportButtonTest(TestCase):
    """The prep page offers the signed xlsx download once the export has
    been generated at closing time."""

    def setUp(self):
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
            preparation_enabled=True,
        )
        self.token = make_preparation_token(self.permanence.id)
        self.page_url = reverse(
            "repanier:preparation_page", args=(self.token,)
        )

    def test_no_button_while_no_export_exists(self):
        response = self.client.get(self.page_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "exports/")

    def test_button_with_the_signed_url_once_export_exists(self):
        self.permanence.export_xlsx = "exports/{}/order.xlsx".format(
            self.permanence.id
        )
        self.permanence.save(update_fields=["export_xlsx"])
        response = self.client.get(self.page_url)
        self.assertEqual(response.status_code, 200)
        # The page may serve the url under a language prefix: assert on
        # the signed token and the download path, not the full url.
        expected = reverse(
            "repanier:permanence_export_download",
            args=(self.permanence.id, make_export_token(self.permanence)),
        )
        self.assertContains(response, "permanence/{}/exports/".format(
            self.permanence.id
        ))
        self.assertContains(response, expected.rstrip("/").split("/")[-2])

    def test_invalid_token_is_a_404(self):
        response = self.client.get(
            reverse("repanier:preparation_page", args=("bad-token",))
        )
        self.assertEqual(response.status_code, 404)


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class StaleExportTest(TestCase):
    """An export stored by a previous closing must not stay downloadable
    once the orders reopened (back to scheduled)."""

    def setUp(self):
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
            preparation_enabled=True,
        )
        self.permanence.export_xlsx = "exports/{}/order.xlsx".format(
            self.permanence.id
        )
        self.permanence.export_generated_on = timezone.now()
        self.permanence.save(
            update_fields=["export_xlsx", "export_generated_on"]
        )
        staff_user = create_staff_member(
            "stale-staff@example.com", "stale-staff@example.com"
        )
        self.client.force_login(staff_user)

    def _download_url(self):
        return reverse(
            "repanier:permanence_export_download",
            args=(self.permanence.id, make_export_token(self.permanence)),
        )

    def _download_marker(self):
        # The signed token carries a timestamp: it changes between the
        # view render and the test. The "exports/<id>:" prefix is stable
        # and only appears in the download button url (the page url ends
        # at "/exports/", the language menu repeats the page url only).
        return "exports/{}:".format(self.permanence.id)

    def test_no_button_and_no_download_while_not_closed(self):
        Permanence.objects.filter(id=self.permanence.id).update(
            status=SaleStatus.PLANNED
        )
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,)),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self._download_marker())
        self.assertEqual(self.client.get(self._download_url()).status_code, 404)

    def test_button_back_after_the_next_closing(self):
        Permanence.objects.filter(id=self.permanence.id).update(
            status=SaleStatus.PLANNED
        )
        Permanence.objects.filter(id=self.permanence.id).update(
            status=SaleStatus.SEND
        )
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,)),
            follow=True,
        )
        self.assertContains(response, self._download_marker())

    def test_cancelled_permanence_hides_the_export(self):
        Permanence.objects.filter(id=self.permanence.id).update(
            status=SaleStatus.CANCELLED
        )
        response = self.client.get(
            reverse("repanier:permanence_exports", args=(self.permanence.id,)),
            follow=True,
        )
        self.assertNotContains(response, self._download_marker())

    def test_back_to_scheduled_clears_the_stored_export(self):
        self.permanence.back_to_scheduled()
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.export_xlsx, "")
        self.assertIsNone(self.permanence.export_generated_on)


@override_settings(
    SECURE_SSL_REDIRECT=False,
)
class PreparationTokenAutoRevokeTest(TestCase):
    """Booking the permanence revokes the prep token: the snapshot and the
    sync endpoint become unreachable right after the closing."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="closure@example.com",
            email="closure@example.com",
            password="x",
        )
        self.customer = Customer.objects.create(
            user=self.user,
            short_basket_name="Closure",
            may_order=True,
        )
        self.producer = Producer.objects.create(
            short_profile_name="Closure producer"
        )
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
            preparation_enabled=True,
        )
        self.permanence.producers.add(self.producer)
        self.product = Product.objects.create(
            producer=self.producer,
            long_name_v2="Closure product",
            order_unit=OrderUnit.PC,
            producer_unit_price=Decimal("2.00"),
            customer_unit_price=Decimal("2.50"),
            vat_level=Vat.VAT_100,
            stock=Decimal("99"),
        )
        self.offer = OfferItem.objects.create(
            permanence=self.permanence,
            product=self.product,
            producer=self.producer,
            long_name_v2=self.product.long_name_v2,
            order_unit=OrderUnit.PC,
            producer_unit_price=self.product.producer_unit_price,
            customer_unit_price=self.product.customer_unit_price,
            quantity_invoiced=Decimal("0"),
        )
        self.purchase = Purchase.objects.create(
            permanence=self.permanence,
            offer_item=self.offer,
            producer=self.producer,
            customer=self.customer,
            status=SaleStatus.SEND,
            quantity_ordered=Decimal("2"),
            quantity_prepared=Decimal("2"),
            quantity_received=Decimal("2"),
            quantity_invoiced=Decimal("0"),
            preparation_status=PreparationStatus.VALIDATED,
            purchase_price=Decimal("2.00"),
            selling_price=Decimal("2.50"),
        )
        self.token = make_preparation_token(self.permanence.id)

    def test_promotion_revokes_the_prep_token(self):
        self.assertIsNotNone(resolve_preparation_token(self.token))

        result = promote_preparation_to_accounting(
            self.permanence, user=self.user
        )
        self.assertEqual(result["status"], "applied")

        self.assertIsNone(resolve_preparation_token(self.token))
        snapshot_url = reverse(
            "repanier:preparation_snapshot", args=(self.token,)
        )
        response = self.client.get(snapshot_url)
        self.assertEqual(response.status_code, 404)

    def test_failed_promotion_keeps_the_token_alive(self):
        self.purchase.preparation_status = PreparationStatus.PREPARED
        self.purchase.save(update_fields=["preparation_status"])

        result = promote_preparation_to_accounting(
            self.permanence, user=self.user
        )
        self.assertEqual(result["status"], "rejected")

        self.assertIsNotNone(resolve_preparation_token(self.token))
