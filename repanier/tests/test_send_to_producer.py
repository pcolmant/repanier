import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from repanier.const import DECIMAL_ZERO, SaleStatus, OrderUnit
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import PurchaseWoReceiver


class BulkCopyOrderedToInvoicedTest(TestCase):
    def setUp(self):
        self.producer = Producer.objects.create(short_profile_name="Prod")
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(), status=SaleStatus.WAIT_FOR_SEND
        )
        self.permanence.producers.add(self.producer)
        self.other_permanence = Permanence.objects.create(
            permanence_date=datetime.date.today() + datetime.timedelta(days=1),
            status=SaleStatus.WAIT_FOR_SEND,
        )
        self.other_permanence.producers.add(self.producer)
        user = User.objects.create_user(
            username="c@example.com", email="c@example.com", password="x"
        )
        self.customer = Customer.objects.create(user=user, short_basket_name="C", may_order=True)

    def _create_offer(self, permanence, order_unit, average_weight=Decimal("0")):
        product = Product.objects.create(
            producer=self.producer,
            reference="ref-" + str(order_unit) + "-" + str(permanence.id),
            order_unit=order_unit,
            producer_unit_price=Decimal("1.00"),
            customer_unit_price=Decimal("1.00"),
            order_average_weight=average_weight,
            wrapped=False,
        )
        product.producer_unit_price = Decimal("1.00")
        product.customer_unit_price = Decimal("1.00")
        product.order_average_weight = average_weight
        product.save()
        # Ensure translation field is set
        try:
            product.long_name_v2 = "P " + str(order_unit)
            product.save()
        except Exception:
            pass
        return product.get_or_create_offer_item(permanence)

    def test_bulk_copy_ordered_to_invoiced_copies_qty_and_pc_kg_weight(self):
        offer_unit = self._create_offer(self.permanence, "115")  # piece
        offer_pckg = self._create_offer(self.permanence, OrderUnit.PC_KG, average_weight=Decimal("2.500"))
        CustomerInvoice.objects.create(
            permanence=self.permanence,
            customer=self.customer,
            customer_charged_id=self.customer.id,
            status=SaleStatus.WAIT_FOR_SEND,
        )
        p1 = PurchaseWoReceiver.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            customer=self.customer,
            offer_item=offer_unit,
            quantity_ordered=Decimal("3.0000"),
            quantity_invoiced=DECIMAL_ZERO,
            status=SaleStatus.WAIT_FOR_SEND,
        )
        p2 = PurchaseWoReceiver.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            customer=self.customer,
            offer_item=offer_pckg,
            quantity_ordered=Decimal("4.0000"),
            quantity_invoiced=DECIMAL_ZERO,
            status=SaleStatus.WAIT_FOR_SEND,
        )

        other_offer = self._create_offer(self.other_permanence, OrderUnit.PC_KG, average_weight=Decimal("9.000"))
        CustomerInvoice.objects.create(
            permanence=self.other_permanence,
            customer=self.customer,
            customer_charged_id=self.customer.id,
            status=SaleStatus.WAIT_FOR_SEND,
        )
        p_other = PurchaseWoReceiver.objects.create(
            permanence=self.other_permanence,
            producer=self.producer,
            customer=self.customer,
            offer_item=other_offer,
            quantity_ordered=Decimal("5.0000"),
            quantity_invoiced=DECIMAL_ZERO,
            status=SaleStatus.WAIT_FOR_SEND,
        )

        self.permanence.bulk_copy_ordered_to_invoiced()

        p1.refresh_from_db()
        p2.refresh_from_db()
        p_other.refresh_from_db()
        self.assertEqual(p1.quantity_invoiced, Decimal("3.0000"))
        self.assertEqual(p2.quantity_invoiced, Decimal("10.0000"))  # 4 * 2.5
        self.assertEqual(p_other.quantity_invoiced, DECIMAL_ZERO)
