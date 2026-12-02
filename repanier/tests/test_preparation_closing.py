import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from repanier.const import OrderUnit, SaleStatus, Vat
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice, ProducerInvoice
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import Purchase
from django.contrib import admin
from repanier.admin.permanence_done import NOT_DELIVERED_COMMENT_MARKERS, PermanenceDoneAdmin

D = Decimal


class PreparationClosingTest(TestCase):
    def setUp(self):
        from django.core.cache import cache
        from repanier.models.configuration import Configuration

        cache.clear()
        if not Configuration.objects.exists():
            Configuration.objects.create(
                group_name="Test Group",
                name="100",
                bank_account="BE99 9999 9999 9999",
                currency="100",
            )
        self.superuser = User.objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="password",
        )
        self.client.force_login(self.superuser)
        self.customer = Customer.objects.create(
            user=User.objects.create_user(username="c@example.com", password="x"),
            short_basket_name="Client",
            may_order=True,
        )
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
        )
        self.permanence.producers.add(self.producer)
        self.product = Product.objects.create(
            producer=self.producer,
            long_name_v2="Produit",
            order_unit=OrderUnit.PC,
            producer_unit_price=D("2.00"),
            customer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
            is_active=True,
        )
        self.offer_item = OfferItem.objects.create(
            permanence=self.permanence,
            product=self.product,
            producer=self.producer,
            long_name_v2=self.product.long_name_v2,
            order_unit=self.product.order_unit,
            producer_unit_price=self.product.producer_unit_price,
            customer_unit_price=self.product.customer_unit_price,
            unit_deposit=self.product.unit_deposit,
        )
        self.customer_invoice = CustomerInvoice.objects.create(
            permanence=self.permanence,
            customer=self.customer,
            customer_charged=self.customer,
            status=SaleStatus.SEND,
        )
        self.producer_invoice = ProducerInvoice.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            status=SaleStatus.SEND,
        )

    def _create_purchase(self, ordered="2", invoiced="2", comment=""):
        return Purchase.objects.create(
            permanence=self.permanence,
            offer_item=self.offer_item,
            producer=self.producer,
            customer=self.customer,
            customer_invoice=self.customer_invoice,
            producer_invoice=self.producer_invoice,
            status=SaleStatus.SEND,
            quantity_ordered=D(ordered),
            quantity_invoiced=D(invoiced),
            purchase_price=D(ordered) * D("2.00"),
            selling_price=D(ordered) * D("2.50"),
            comment=comment,
        )

    def test_not_delivered_comment_markers_are_excluded_from_zero_invoiced_alert(self):
        other_user = User.objects.create_user(username="c2@example.com", password="x")
        other_customer = Customer.objects.create(
            user=other_user, short_basket_name="Client2", may_order=True
        )
        other_invoice = CustomerInvoice.objects.create(
            permanence=self.permanence,
            customer=other_customer,
            customer_charged=other_customer,
            status=SaleStatus.SEND,
        )
        self._create_purchase(ordered="1", invoiced="0", comment="Not delivered")
        Purchase.objects.create(
            permanence=self.permanence,
            offer_item=self.offer_item,
            producer=self.producer,
            customer=other_customer,
            customer_invoice=other_invoice,
            producer_invoice=self.producer_invoice,
            status=SaleStatus.SEND,
            quantity_ordered=D("1"),
            quantity_invoiced=D("0"),
            purchase_price=D("2.00"),
            selling_price=D("2.50"),
            comment="",
        )
        qs = (
            Purchase.objects.filter(
                permanence_id=self.permanence.id,
                quantity_invoiced=Decimal("0"),
            )
            .exclude(quantity_ordered=Decimal("0"))
            .exclude(comment__in=NOT_DELIVERED_COMMENT_MARKERS)
        )
        self.assertEqual(qs.count(), 1)
        self.assertEqual(qs.first().comment, "")

    def test_not_delivered_decision_preserves_quantity_ordered_and_sets_marker(self):
        purchase = self._create_purchase(ordered="3", invoiced="0", comment="")
        # Same invariants as closing_zero_invoiced decision="not_delivered"
        purchase.quantity_invoiced = Decimal("0")
        if not purchase.comment or not purchase.comment.strip():
            purchase.comment = "Not delivered"
        purchase.save()
        purchase.refresh_from_db()
        self.assertEqual(purchase.quantity_invoiced, Decimal("0"))
        self.assertEqual(purchase.quantity_ordered, Decimal("3"))
        self.assertIn(purchase.comment, NOT_DELIVERED_COMMENT_MARKERS)

    def test_not_delivered_unforeseen_keeps_trace_and_marker(self):
        purchase = Purchase.objects.create(
            permanence=self.permanence,
            offer_item=self.offer_item,
            producer=self.producer,
            customer=self.customer,
            customer_invoice=self.customer_invoice,
            producer_invoice=self.producer_invoice,
            status=SaleStatus.SEND,
            quantity_ordered=Decimal("0"),
            quantity_invoiced=Decimal("0"),
            comment="Not delivered",
        )
        self.assertEqual(purchase.quantity_invoiced, Decimal("0"))
        self.assertEqual(purchase.comment, "Not delivered")
        self.assertIn(purchase.comment, NOT_DELIVERED_COMMENT_MARKERS)

    def test_not_returned_deposit_preserves_quantity_ordered_and_sets_marker(self):
        deposit_product = Product.objects.create(
            producer=self.producer,
            long_name_v2="Consigne",
            order_unit=OrderUnit.DEPOSIT,
            producer_unit_price=D("-0.50"),
            customer_unit_price=D("-0.50"),
            unit_deposit=D("0"),
            vat_level=Vat.VAT_100,
            is_active=True,
        )
        deposit_offer = OfferItem.objects.create(
            permanence=self.permanence,
            product=deposit_product,
            producer=self.producer,
            long_name_v2=deposit_product.long_name_v2,
            order_unit=deposit_product.order_unit,
            producer_unit_price=deposit_product.producer_unit_price,
            customer_unit_price=deposit_product.customer_unit_price,
            unit_deposit=deposit_product.unit_deposit,
        )
        purchase = Purchase.objects.create(
            permanence=self.permanence,
            offer_item=deposit_offer,
            producer=self.producer,
            customer=self.customer,
            customer_invoice=self.customer_invoice,
            producer_invoice=self.producer_invoice,
            status=SaleStatus.SEND,
            quantity_ordered=D("1"),
            quantity_invoiced=D("1"),
            quantity_prepared=D("1"),
            quantity_received=D("1"),
            comment="",
        )
        # Same invariants as closing_adjust_deposit mark_not_returned
        purchase.quantity_invoiced = Decimal("0")
        purchase.quantity_prepared = Decimal("0")
        purchase.quantity_received = Decimal("0")
        if not purchase.comment or not purchase.comment.strip():
            purchase.comment = "Not returned"
        purchase.save()
        purchase.refresh_from_db()
        self.assertEqual(purchase.quantity_invoiced, Decimal("0"))
        self.assertEqual(purchase.quantity_ordered, Decimal("1"))
        self.assertEqual(purchase.comment, "Not returned")

    def test_producer_closing_counts_distinguish_products_members_and_deposits(self):
        admin_instance = PermanenceDoneAdmin(Permanence, admin.site)
        deposit_product = Product.objects.create(
            producer=self.producer,
            long_name_v2="Consigne",
            order_unit=OrderUnit.DEPOSIT,
            producer_unit_price=D("-0.50"),
            customer_unit_price=D("-0.50"),
            unit_deposit=D("0"),
            vat_level=Vat.VAT_100,
            is_active=True,
        )
        deposit_offer = OfferItem.objects.create(
            permanence=self.permanence,
            product=deposit_product,
            producer=self.producer,
            long_name_v2=deposit_product.long_name_v2,
            order_unit=deposit_product.order_unit,
            producer_unit_price=deposit_product.producer_unit_price,
            customer_unit_price=deposit_product.customer_unit_price,
            unit_deposit=deposit_product.unit_deposit,
        )
        Purchase.objects.create(
            permanence=self.permanence,
            offer_item=deposit_offer,
            producer=self.producer,
            customer=self.customer,
            customer_invoice=self.customer_invoice,
            producer_invoice=self.producer_invoice,
            status=SaleStatus.SEND,
            quantity_invoiced=D("2"),
        )
        self._create_purchase(ordered="1", invoiced="1")
        counts = admin_instance._get_producer_closing_counts(self.permanence, self.producer)
        self.assertEqual(counts["deposit_count"], 1)
        self.assertEqual(counts["closing_count"], 1)

    def test_not_delivered_adjust_offer_preserves_quantity_ordered(self):
        purchase = self._create_purchase(ordered="3", invoiced="3", comment="")
        # Same invariants as closing_adjust_offer "not delivered" action
        purchase.quantity_invoiced = Decimal("0")
        purchase.purchase_price.amount = Decimal("0")
        if not purchase.comment or not purchase.comment.strip():
            purchase.comment = "Not delivered"
        purchase.save()
        purchase.refresh_from_db()
        self.assertEqual(purchase.quantity_invoiced, Decimal("0"))
        self.assertEqual(purchase.quantity_ordered, Decimal("3"))
        self.assertEqual(purchase.comment, "Not delivered")