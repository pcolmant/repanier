import datetime

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.const import SaleStatus
from repanier.models.customer import Customer
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.invoice import CustomerInvoice
from repanier.models.lut import LUT_DeliveryPoint
from repanier.models.permanence import Permanence


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
    REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER=False,
)
class DeliveryFallbackAndReopenTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from repanier.models.configuration import Configuration

        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.group_user = User.objects.create_user(
            username="group@example.com", email="group@example.com", password="x"
        )
        cls.group_customer = Customer.objects.create(
            user=cls.group_user,
            short_basket_name="Group",
            may_order=True,
            is_group=True,
        )
        cls.user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=cls.user, short_basket_name="ClientTest", may_order=True
        )

    def _login(self):
        self.client.login(username="client@example.com", password="x")

    def test_ensure_public_delivery_board_adds_fallback_when_only_group_point(self):
        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.OPENED,
            with_delivery_point=True,
        )
        group_point = LUT_DeliveryPoint.objects.create(
            short_name_v2="Point groupe", group=self.group_customer
        )
        DeliveryBoard.objects.create(
            permanence=permanence,
            delivery_point=group_point,
            status=SaleStatus.OPENED,
        )
        self.assertFalse(
            DeliveryBoard.objects.filter(
                permanence_id=permanence.id, delivery_point__group__isnull=True
            ).exists()
        )

        permanence.ensure_public_delivery_board()

        self.assertTrue(
            DeliveryBoard.objects.filter(
                permanence_id=permanence.id,
                delivery_point__group__isnull=True,
                delivery_point__short_name_v2="À confirmer",
            ).exists()
        )

    def test_ensure_public_delivery_board_keeps_existing_public_point(self):
        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.OPENED,
            with_delivery_point=True,
        )
        public_point = LUT_DeliveryPoint.objects.create(short_name_v2="Public")
        DeliveryBoard.objects.create(
            permanence=permanence,
            delivery_point=public_point,
            status=SaleStatus.OPENED,
        )

        permanence.ensure_public_delivery_board()

        boards = DeliveryBoard.objects.filter(permanence_id=permanence.id)
        self.assertEqual(boards.count(), 1)
        self.assertEqual(boards.first().delivery_point_id, public_point.id)

    def test_order_init_resets_stale_invoice_status_on_reopened_permanence(self):
        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.OPENED,
            with_delivery_point=False,
        )
        invoice = CustomerInvoice.objects.create(
            permanence_id=permanence.id,
            customer_id=self.customer.id,
            status=SaleStatus.CLOSED,
            customer_charged_id=self.customer.id,
            is_order_confirm_send=True,
        )

        self._login()
        response = self.client.post(
            reverse("repanier:order_init_ajax"),
            {"pe": permanence.id},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)

        invoice.refresh_from_db()
        self.assertEqual(invoice.status, SaleStatus.OPENED)
        self.assertFalse(invoice.is_order_confirm_send)

    def test_delivery_selector_shown_on_order_page_without_confirmation(self):
        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.OPENED,
            with_delivery_point=True,
        )
        public_point = LUT_DeliveryPoint.objects.create(short_name_v2="Public")
        DeliveryBoard.objects.create(
            permanence=permanence,
            delivery_point=public_point,
            status=SaleStatus.OPENED,
        )
        CustomerInvoice.get_or_create_invoice(
            permanence_id=permanence.id,
            customer_id=self.customer.id,
            status=SaleStatus.OPENED,
        )

        self._login()
        response = self.client.post(
            reverse("repanier:order_init_ajax"),
            {"pe": permanence.id},  # not a basket page
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        fragment = response.json()["#span_btn_confirm_order"]
        self.assertIn('id="deliveryBtn"', fragment)

    def test_group_linked_delivery_point_cannot_be_deleted_in_admin(self):
        admin = User.objects.create_superuser(
            username="admin@example.com", email="admin@example.com", password="x"
        )
        group_point = LUT_DeliveryPoint.objects.create(
            short_name_v2="Point groupe", group=self.group_customer
        )
        self.client.force_login(admin)
        response = self.client.get(
            reverse("admin:repanier_lut_deliverypoint_delete", args=[group_point.id])
        )
        # has_delete_permission returns False for group-linked point => 403
        self.assertEqual(response.status_code, 403)
