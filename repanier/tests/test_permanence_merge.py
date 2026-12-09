import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from repanier.const import BankMovement, DECIMAL_ZERO, SaleStatus
from repanier.models.customer import Customer
from repanier.models.bankaccount import BankAccount
from repanier.models.configuration import Configuration
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.invoice import (
    CustomerInvoice,
    CustomerProducerInvoice,
    ProducerInvoice,
)
from repanier.models.lut import LUT_DeliveryPoint
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import PurchaseWoReceiver
from repanier.task import task_order
from repanier.tools import create_or_update_one_cart_item
from repanier.permanence_merge import PermanenceMergeError, merge_permanence


class PermanenceMergeTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="merge-customer", email="merge@example.com", password="x"
        )
        self.customer = Customer.objects.create(
            user=self.user, short_basket_name="MergeCustomer", may_order=True
        )
        self.producer = Producer.objects.create(short_profile_name="MergeProducer")
        self.product = Product.objects.create(
            producer_id=self.producer.id,
            reference="P1",
        )
        Product.objects.filter(id=self.product.id).update(
            producer_unit_price=Decimal("10.00"),
            customer_unit_price=Decimal("12.00"),
        )
        self.product.refresh_from_db()

    def create_permanence(self, name, with_delivery_point=False, status=SaleStatus.PLANNED):
        permanence = Permanence.objects.create(
            short_name_v2=name,
            permanence_date=datetime.date(2026, 6, 1),
            with_delivery_point=with_delivery_point,
            status=status,
        )
        permanence.producers.add(self.producer)
        return permanence

    def create_offer_item(self, permanence, product=None, qty=Decimal("1")):
        product = product or self.product
        offer_item = OfferItem(
            permanence_id=permanence.id,
            product_id=product.id,
            producer_id=self.producer.id,
        )
        offer_item.set_from(product)
        offer_item.quantity_invoiced = qty
        offer_item.total_purchase_with_tax.amount = Decimal("10.00") * qty
        offer_item.total_selling_with_tax.amount = Decimal("12.00") * qty
        offer_item.save()
        return offer_item

    def create_purchase(self, permanence, offer_item, customer=None, qty=Decimal("1"), is_box_content=False):
        customer = customer or self.customer
        customer_invoice = CustomerInvoice.objects.filter(
            permanence_id=permanence.id, customer_id=customer.id
        ).first()
        if customer_invoice is None:
            customer_invoice = CustomerInvoice.objects.create(
                permanence_id=permanence.id,
                customer_id=customer.id,
                customer_charged_id=customer.id,
                status=permanence.status,
            )
        producer_invoice = ProducerInvoice.objects.filter(
            permanence_id=permanence.id, producer_id=self.producer.id
        ).first()
        if producer_invoice is None:
            producer_invoice = ProducerInvoice.objects.create(
                permanence_id=permanence.id,
                producer_id=self.producer.id,
                status=permanence.status,
            )
        cpi = CustomerProducerInvoice.objects.filter(
            permanence_id=permanence.id,
            customer_id=customer.id,
            producer_id=self.producer.id,
        ).first()
        if cpi is None:
            cpi = CustomerProducerInvoice.objects.create(
                permanence_id=permanence.id,
                customer_id=customer.id,
                producer_id=self.producer.id,
            )
        purchase = PurchaseWoReceiver.objects.create(
            permanence_id=permanence.id,
            status=permanence.status,
            offer_item_id=offer_item.id,
            producer_id=self.producer.id,
            customer_id=customer.id,
            customer_invoice_id=customer_invoice.id,
            producer_invoice_id=producer_invoice.id,
            customer_producer_invoice_id=cpi.id,
            is_box_content=is_box_content,
            quantity_ordered=qty,
            quantity_invoiced=qty,
        )
        PurchaseWoReceiver.objects.filter(id=purchase.id).update(
            purchase_price=Decimal("10.00") * qty,
            selling_price=Decimal("12.00") * qty,
        )
        purchase.refresh_from_db()
        return purchase

    def test_merge_same_product_cumulates_quantities(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("3"))
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("3"))

        result = merge_permanence(target, source)

        self.assertEqual(result.merged_offer_items, 1)
        self.assertFalse(Permanence.objects.filter(id=source.id).exists())
        target_oi.refresh_from_db()
        self.assertEqual(target_oi.quantity_invoiced, Decimal("4.0000"))
        purchase = PurchaseWoReceiver.objects.get(
            permanence_id=target.id, customer_id=self.customer.id, offer_item_id=target_oi.id
        )
        self.assertEqual(purchase.quantity_ordered, Decimal("4"))

    def test_merge_product_only_in_source_moves_offer_item(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        source_oi = self.create_offer_item(source, qty=Decimal("2"))
        self.create_purchase(source, source_oi, qty=Decimal("2"))

        result = merge_permanence(target, source)

        self.assertEqual(result.moved_offer_items, 1)
        self.assertFalse(Permanence.objects.filter(id=source.id).exists())
        moved = OfferItem.objects.get(permanence_id=target.id, product_id=self.product.id)
        self.assertEqual(moved.id, source_oi.id)

    def test_merge_blocks_different_status(self):
        target = self.create_permanence("Target", status=SaleStatus.PLANNED)
        source = self.create_permanence("Source", status=SaleStatus.CLOSED)
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_blocks_delivery_point_conflict(self):
        dp1 = LUT_DeliveryPoint.objects.create(short_name_v2="DP1", is_active=True)
        dp2 = LUT_DeliveryPoint.objects.create(short_name_v2="DP2", is_active=True)
        target = self.create_permanence("Target", with_delivery_point=True)
        source = self.create_permanence("Source", with_delivery_point=True)
        target_board = DeliveryBoard.objects.create(permanence=target, delivery_point=dp1)
        source_board = DeliveryBoard.objects.create(permanence=source, delivery_point=dp2)

        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("1"))
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("1"))
        CustomerInvoice.objects.filter(permanence_id=target.id, customer_id=self.customer.id).update(
            delivery_id=target_board.id
        )
        CustomerInvoice.objects.filter(permanence_id=source.id, customer_id=self.customer.id).update(
            delivery_id=source_board.id
        )

        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_blocks_incompatible_product_price(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("1"))
        source_oi.producer_unit_price = Decimal("11.00")
        source_oi.save()
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("1"))

        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_does_not_pull_third_compatible_permanence(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        other_producer = Producer.objects.create(short_profile_name="OtherProducer")
        other_product = Product.objects.create(producer_id=other_producer.id, reference="P2")
        Product.objects.filter(id=other_product.id).update(
            producer_unit_price=Decimal("5.00"),
            customer_unit_price=Decimal("6.00"),
        )
        other_product.refresh_from_db()

        third = Permanence.objects.create(
            short_name_v2="Third",
            permanence_date=datetime.date(2026, 6, 1),
            with_delivery_point=False,
            status=SaleStatus.PLANNED,
        )
        third.producers.add(other_producer)
        third_oi = OfferItem(
            permanence_id=third.id,
            product_id=other_product.id,
            producer_id=other_producer.id,
        )
        third_oi.set_from(other_product)
        third_oi.quantity_invoiced = Decimal("2")
        third_oi.save()
        third_invoice = CustomerInvoice.objects.create(
            permanence_id=third.id,
            customer_id=self.customer.id,
            customer_charged_id=self.customer.id,
            status=third.status,
        )
        third_producer_invoice = ProducerInvoice.objects.create(
            permanence_id=third.id,
            producer_id=other_producer.id,
            status=third.status,
        )
        third_cpi = CustomerProducerInvoice.objects.create(
            permanence_id=third.id,
            customer_id=self.customer.id,
            producer_id=other_producer.id,
        )
        PurchaseWoReceiver.objects.create(
            permanence_id=third.id,
            status=third.status,
            offer_item_id=third_oi.id,
            producer_id=other_producer.id,
            customer_id=self.customer.id,
            customer_invoice_id=third_invoice.id,
            producer_invoice_id=third_producer_invoice.id,
            customer_producer_invoice_id=third_cpi.id,
            is_box_content=False,
            quantity_ordered=Decimal("2"),
            quantity_invoiced=Decimal("2"),
            purchase_price=Decimal("10.00"),
            selling_price=Decimal("12.00"),
        )

        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("1"))
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("1"))

        merge_permanence(target, source)

        self.assertTrue(Permanence.objects.filter(id=third.id).exists())
        self.assertEqual(
            OfferItem.objects.filter(permanence_id=third.id).count(), 1
        )
        self.assertEqual(
            PurchaseWoReceiver.objects.filter(permanence_id=third.id).count(), 1
        )
        third_purchase = PurchaseWoReceiver.objects.get(permanence_id=third.id)
        self.assertEqual(third_purchase.quantity_ordered, Decimal("2"))
        self.assertEqual(third_purchase.offer_item_id, third_oi.id)

    def test_merge_closed_to_closed_same_status(self):
        target = self.create_permanence("Target", status=SaleStatus.CLOSED)
        source = self.create_permanence("Source", status=SaleStatus.CLOSED)
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("2"))
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("2"))

        merge_permanence(target, source)

        self.assertFalse(Permanence.objects.filter(id=source.id).exists())
        purchase = PurchaseWoReceiver.objects.get(
            permanence_id=target.id, customer_id=self.customer.id, offer_item_id=target_oi.id
        )
        self.assertEqual(purchase.quantity_ordered, Decimal("3"))

    def test_merge_send_to_send_same_status(self):
        target = self.create_permanence("Target", status=SaleStatus.SEND)
        source = self.create_permanence("Source", status=SaleStatus.SEND)
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("2"))
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("2"))

        merge_permanence(target, source)

        self.assertFalse(Permanence.objects.filter(id=source.id).exists())
        purchase = PurchaseWoReceiver.objects.get(
            permanence_id=target.id, customer_id=self.customer.id, offer_item_id=target_oi.id
        )
        self.assertEqual(purchase.quantity_ordered, Decimal("3"))

    def test_merge_re_signs_the_confirmed_target(self):
        from repanier.models.order_confirmation import OrderConfirmation
        from repanier.const import OrderConfirmedBy

        target = self.create_permanence("Target", status=SaleStatus.SEND)
        source = self.create_permanence("Source", status=SaleStatus.SEND)
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("2"))
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("2"))
        customer_invoice = CustomerInvoice.objects.get(
            permanence=target, customer=self.customer
        )
        customer_invoice.confirm_order()
        customer_invoice.save()
        member_seal = customer_invoice.order_seal

        merge_permanence(target, source)

        customer_invoice.refresh_from_db()
        # The merge cumulated the purchases (1 + 2): the confirmation
        # of the target is kept but re-signed by the admin on the
        # merged content, and the journal keeps both entries.
        self.assertTrue(customer_invoice.is_order_confirm_send)
        self.assertNotEqual(customer_invoice.order_seal, member_seal)
        self.assertEqual(customer_invoice.order_confirmed_by, OrderConfirmedBy.ADMIN)
        entries = OrderConfirmation.objects.filter(customer_invoice_id=customer_invoice.id)
        self.assertEqual(entries.count(), 2)
        self.assertEqual(entries.first().confirmed_by, OrderConfirmedBy.ADMIN)
        self.assertEqual(entries.first().snapshot["lines"][0]["quantity"], "3.0000")

    def test_merge_blocks_opened_target(self):
        target = self.create_permanence("Target", status=SaleStatus.OPENED)
        source = self.create_permanence("Source", status=SaleStatus.OPENED)
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_same_customer_without_delivery_point(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("1"))
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("1"))

        merge_permanence(target, source)

        self.assertEqual(
            PurchaseWoReceiver.objects.filter(permanence_id=target.id, customer_id=self.customer.id).count(),
            1,
        )

    def test_merge_same_delivery_point_is_allowed(self):
        dp = LUT_DeliveryPoint.objects.create(short_name_v2="DP", is_active=True)
        target = self.create_permanence("Target", with_delivery_point=True)
        source = self.create_permanence("Source", with_delivery_point=True)
        target_board = DeliveryBoard.objects.create(permanence=target, delivery_point=dp)
        source_board = DeliveryBoard.objects.create(permanence=source, delivery_point=dp)

        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("2"))
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("2"))
        CustomerInvoice.objects.filter(permanence_id=target.id, customer_id=self.customer.id).update(
            delivery_id=target_board.id
        )
        CustomerInvoice.objects.filter(permanence_id=source.id, customer_id=self.customer.id).update(
            delivery_id=source_board.id
        )

        merge_permanence(target, source)

        invoice = CustomerInvoice.objects.get(permanence_id=target.id, customer_id=self.customer.id)
        self.assertEqual(invoice.delivery_id, target_board.id)
        purchase = PurchaseWoReceiver.objects.get(permanence_id=target.id, customer_id=self.customer.id)
        self.assertEqual(purchase.quantity_ordered, Decimal("3"))

    def test_merge_recalculates_target_amounts(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("2"))
        p1 = self.create_purchase(target, target_oi, qty=Decimal("1"))
        p2 = self.create_purchase(source, source_oi, qty=Decimal("2"))
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual(p1.selling_price.amount, Decimal("12.00"))
        self.assertEqual(p2.selling_price.amount, Decimal("24.00"))

        merge_permanence(target, source)

        merged_purchase = PurchaseWoReceiver.objects.get(
            permanence_id=target.id, customer_id=self.customer.id, offer_item_id=target_oi.id
        )
        self.assertEqual(merged_purchase.selling_price.amount, Decimal("36.00"))

        target_oi.refresh_from_db()
        self.assertEqual(target_oi.quantity_invoiced, Decimal("3.0000"))
        self.assertEqual(target_oi.total_purchase_with_tax.amount, Decimal("30.00"))
        self.assertEqual(target_oi.total_selling_with_tax.amount, Decimal("36.00"))

    def test_merge_moves_producer_to_target(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        other_producer = Producer.objects.create(short_profile_name="OtherProducer")
        other_product = Product.objects.create(producer_id=other_producer.id, reference="P3")
        Product.objects.filter(id=other_product.id).update(
            producer_unit_price=Decimal("5.00"),
            customer_unit_price=Decimal("6.00"),
        )
        other_product.refresh_from_db()
        source.producers.add(other_producer)

        source_oi = OfferItem(
            permanence_id=source.id,
            product_id=other_product.id,
            producer_id=other_producer.id,
        )
        source_oi.set_from(other_product)
        source_oi.quantity_invoiced = Decimal("1")
        source_oi.save()
        self.create_purchase(source, source_oi, qty=Decimal("1"))

        merge_permanence(target, source)

        target.refresh_from_db()
        self.assertTrue(target.producers.filter(id=other_producer.id).exists())

    def test_merge_blocks_invoiced_source(self):
        target = self.create_permanence("Target", status=SaleStatus.CLOSED)
        source = self.create_permanence("Source", status=SaleStatus.INVOICED)
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_blocks_archived_target(self):
        target = self.create_permanence("Target", status=SaleStatus.ARCHIVED)
        source = self.create_permanence("Source", status=SaleStatus.CLOSED)
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_blocks_split_child(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        Permanence.objects.create(
            short_name_v2="Child",
            permanence_date=datetime.date(2026, 6, 1),
            status=SaleStatus.PLANNED,
            master_permanence_id=source.id,
        )
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_blocks_master_permanence(self):
        parent = self.create_permanence("Parent")
        target = self.create_permanence("Target")
        target.master_permanence_id = parent.id
        target.save(update_fields=["master_permanence"])
        source = self.create_permanence("Source")
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_blocks_linked_bank_movement(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        source_oi = self.create_offer_item(source, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("1"))
        source_invoice = CustomerInvoice.objects.get(permanence_id=source.id, customer_id=self.customer.id)
        BankAccount.objects.create(
            operation_status=BankMovement.NOT_LATEST_TOTAL,
            operation_date=datetime.date(2026, 6, 1),
            customer_invoice_id=source_invoice.id,
            customer_id=self.customer.id,
        )
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_blocks_incompatible_vat(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("1"))
        source_oi.vat_level = "200"
        source_oi.save()
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("1"))
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)

    def test_merge_blocks_incompatible_deposit(self):
        target = self.create_permanence("Target")
        source = self.create_permanence("Source")
        target_oi = self.create_offer_item(target, qty=Decimal("1"))
        source_oi = self.create_offer_item(source, qty=Decimal("1"))
        source_oi.unit_deposit.amount = Decimal("0.10")
        source_oi.save()
        self.create_purchase(target, target_oi, qty=Decimal("1"))
        self.create_purchase(source, source_oi, qty=Decimal("1"))
        with self.assertRaises(PermanenceMergeError):
            merge_permanence(target, source)


class PermanenceMergeInvoiceCycleTest(TestCase):
    PAYMENT_DATE = datetime.date(2026, 6, 15)

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        BankAccount.objects.create(
            operation_status=BankMovement.LATEST_TOTAL,
            operation_date=datetime.date(2026, 6, 1),
            operation_comment="Account opening",
        )
        user = User.objects.create_user(
            username="mergecycle@example.com",
            email="mergecycle@example.com",
            password="x",
        )
        cls.customer = Customer.objects.create(
            user=user, short_basket_name="MergeCycle", may_order=True
        )
        cls.producer = Producer.objects.create(short_profile_name="MergeCycleProducer")
        cls.product = Product.objects.create(
            producer=cls.producer,
            long_name_v2="CycleProduct",
            order_unit="100",
            producer_unit_price=Decimal("10.00"),
            customer_unit_price=Decimal("12.00"),
            vat_level="100",
            stock=Decimal("99"),
            is_into_offer=True,
        )

    def build_permanence_at_send(self, name, quantity):
        permanence = Permanence.objects.create(
            short_name_v2=name,
            permanence_date=datetime.date(2026, 6, 10),
            status=SaleStatus.PLANNED,
        )
        permanence.producers.add(self.producer)
        task_order.open_order(permanence.id, send_mail=False)
        offer_item = self.product.offeritem_set.get(permanence=permanence)
        CustomerInvoice.get_or_create_invoice(
            permanence_id=permanence.id,
            customer_id=self.customer.id,
            status=SaleStatus.OPENED,
        )
        create_or_update_one_cart_item(
            customer=self.customer,
            offer_item_id=offer_item.id,
            q_order=quantity,
            comment="",
        )
        task_order.close_order(
            permanence.id,
            everything=True,
            deliveries_id=(),
            send_mail=False,
        )
        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.SEND)
        return permanence

    def invoice(self, permanence):
        permanence.refresh_from_db()
        permanence.invoice(payment_date=self.PAYMENT_DATE)
        permanence.refresh_from_db()

    def cancel_invoice(self, permanence):
        last_bank_account_total = (
            BankAccount.objects.filter(operation_status=BankMovement.LATEST_TOTAL)
            .only("permanence")
            .first()
        )
        self.assertIsNotNone(last_bank_account_total)
        self.assertEqual(last_bank_account_total.permanence_id, permanence.id)
        permanence.cancel_invoice(last_bank_account_total)
        permanence.refresh_from_db()

    def test_merge_at_send_then_invoice_cancel_and_reinvoice(self):
        target = self.build_permanence_at_send("Target", Decimal("1"))
        source = self.build_permanence_at_send("Source", Decimal("2"))

        merge_permanence(target, source)

        target.refresh_from_db()
        self.assertEqual(target.status, SaleStatus.SEND)
        self.assertFalse(Permanence.objects.filter(id=source.id).exists())

        self.invoice(target)
        self.assertEqual(target.status, SaleStatus.INVOICED)

        self.cancel_invoice(target)
        self.assertEqual(target.status, SaleStatus.SEND)

        self.invoice(target)
        self.assertEqual(target.status, SaleStatus.INVOICED)

class MergePermanenceFormLabelTest(TestCase):
    """The merge screen select names the target permanence: "Permanence
    source to merge into <target>" instead of a vague "into this one"."""

    def test_label_carries_the_target_name(self):
        from repanier.admin.forms import MergePermanenceForm

        target = Permanence.objects.create(
            short_name_v2="Target permanence",
            permanence_date=datetime.date(2026, 6, 1),
        )
        form = MergePermanenceForm(target_permanence=target)
        label = str(form.fields["source_permanence"].label)
        self.assertIn("Target permanence", label)
        self.assertNotIn("this one", label)

    def test_label_falls_back_without_target(self):
        from django.utils import translation

        from repanier.admin.forms import MergePermanenceForm

        form = MergePermanenceForm()
        with translation.override("en"):
            label = str(form.fields["source_permanence"].label)
        self.assertIn("this one", label)
