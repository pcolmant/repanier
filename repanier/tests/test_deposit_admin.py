import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from repanier.const import DECIMAL_ZERO, SaleStatus
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence
from repanier.models.preparation import DepositContainerType, DepositReceipt
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import PurchaseWoReceiver


class DepositAdminSimpleTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="pass"
        )
        self.client.force_login(self.staff)

        self.producer = Producer.objects.create(short_profile_name="Prod")
        customer_user = User.objects.create_user(
            username="cust@example.com", email="cust@example.com", password="x"
        )
        self.customer = Customer.objects.create(
            user=customer_user, short_basket_name="Cust", is_active=True
        )
        self.product = Product.objects.create(
            producer_id=self.producer.id,
            reference="D1",
        )
        Product.objects.filter(id=self.product.id).update(
            producer_unit_price=Decimal("10.00"),
            customer_unit_price=Decimal("12.00"),
        )
        self.product.refresh_from_db()

        self.permanence = Permanence.objects.create(
            short_name_v2="Perm",
            permanence_date=datetime.date(2026, 6, 1),
            with_delivery_point=False,
            status=SaleStatus.SEND,
        )
        self.permanence.producers.add(self.producer)

        offer_item = OfferItem(
            permanence_id=self.permanence.id,
            product_id=self.product.id,
            producer_id=self.producer.id,
        )
        offer_item.set_from(self.product)
        offer_item.quantity_invoiced = Decimal("1")
        offer_item.total_purchase_with_tax.amount = Decimal("10.00")
        offer_item.total_selling_with_tax.amount = Decimal("12.00")
        offer_item.save()

        customer_invoice = CustomerInvoice.objects.create(
            permanence_id=self.permanence.id,
            customer_id=self.customer.id,
            customer_charged_id=self.customer.id,
            status=SaleStatus.SEND,
        )
        purchase = PurchaseWoReceiver.objects.create(
            permanence_id=self.permanence.id,
            status=SaleStatus.SEND,
            offer_item_id=offer_item.id,
            producer_id=self.producer.id,
            customer_id=self.customer.id,
            customer_invoice_id=customer_invoice.id,
            is_box_content=False,
            quantity_ordered=Decimal("1"),
            quantity_invoiced=Decimal("1"),
        )
        PurchaseWoReceiver.objects.filter(id=purchase.id).update(
            purchase_price=Decimal("10.00"),
            selling_price=Decimal("12.00"),
        )
        self.permanence.calculate_order_amount()

        self.container_type = DepositContainerType.objects.create(
            code="BOTTLE",
            label="Bottle",
            unit_credit=Decimal("0.50"),
            is_active=True,
            sort_order=1,
        )

    def post_admin(self, url, data):
        response = self.client.post(url, data, secure=True)
        for _ in range(5):
            if response.status_code not in (301, 302):
                return response
            location = response.get("Location", "")
            if not location:
                return response
            from urllib.parse import urlparse
            parsed = urlparse(location)
            target = parsed.path + ("?" + parsed.query if parsed.query else "")
            # Repost only when redirect stays on the add form (locale/slash/https redirect)
            if target.rstrip("/").endswith("/add"):
                response = self.client.post(target, data, secure=True)
            else:
                return response
        return response

    def test_admin_create_deposit_receipt_applies_credit(self):
        url = reverse("admin:repanier_depositreceipt_add")
        response = self.post_admin(
            url,
            {
                "permanence": self.permanence.id,
                "customer": self.customer.id,
                "container_type": self.container_type.id,
                "returned_count": "3",
                "missing_count": "1",
                "client_timestamp_0": "2026-06-01",
                "client_timestamp_1": "12:00:00",
            },
        )
        if response.status_code != 302:
            adminform = response.context.get("adminform") if hasattr(response, "context") and response.context else None
            form = adminform.form if adminform else None
            errors = form.errors.as_json() if form else None
            self.fail(f"Expected redirect, got {response.status_code}. Errors: {errors} Location: {response.get('Location')}")
        receipt = DepositReceipt.objects.get()
        self.assertEqual(receipt.returned_count, 3)
        self.assertEqual(receipt.missing_count, 1)
        self.assertEqual(receipt.credit_amount.amount, Decimal("1.00"))
        self.assertEqual(receipt.accounting_status, "applied")

        invoice = CustomerInvoice.objects.get(
            permanence_id=self.permanence.id, customer_id=self.customer.id
        )
        self.assertEqual(invoice.delta_price_with_tax.amount, Decimal("-1.00"))

    def test_admin_create_deposit_receipt_rejects_invoiced_permanence(self):
        Permanence.objects.filter(id=self.permanence.id).update(status=SaleStatus.INVOICED)
        self.permanence.refresh_from_db()
        url = reverse("admin:repanier_depositreceipt_add")
        response = self.post_admin(
            url,
            {
                "permanence": self.permanence.id,
                "customer": self.customer.id,
                "container_type": self.container_type.id,
                "returned_count": "1",
                "missing_count": "0",
                "client_timestamp_0": "2026-06-01",
                "client_timestamp_1": "12:00:00",
            },
        )
        # After rejection, stays on add page (200) with errors, no redirect to changelist
        self.assertIn(response.status_code, (200, 302), f"Location: {response.get('Location')}")
        if response.status_code == 302:
            # redirected to changelist means saved (bad) - but we want no save
            self.assertFalse(DepositReceipt.objects.exists())
        else:
            self.assertFalse(DepositReceipt.objects.exists())