from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from repanier.const import OrderUnit, RoundUpTo
from repanier.services.cashdesk import (
    apply_rule_of_3,
    is_weight_offer,
    parse_decimal_field,
    parse_rule_of_3_target,
)


class CashdeskServiceTest(SimpleTestCase):
    def test_parse_decimal_field(self):
        self.assertEqual(parse_decimal_field("1,25", RoundUpTo.TWO_DECIMALS), Decimal("1.25"))
        self.assertEqual(parse_decimal_field("-1", RoundUpTo.TWO_DECIMALS), Decimal("0.00"))
        self.assertIsNone(parse_decimal_field("abc", RoundUpTo.TWO_DECIMALS))

    def test_parse_rule_of_3_target(self):
        self.assertEqual(parse_rule_of_3_target({"rule_of_3_target": " 12,3 "}), Decimal("12.30"))
        self.assertIsNone(parse_rule_of_3_target({"rule_of_3_target": ""}))

    def test_is_weight_offer(self):
        self.assertTrue(is_weight_offer(SimpleNamespace(order_unit=OrderUnit.KG)))
        self.assertTrue(is_weight_offer(SimpleNamespace(order_unit=OrderUnit.PC_KG)))
        self.assertFalse(is_weight_offer(SimpleNamespace(order_unit=OrderUnit.PC)))

    def test_apply_rule_of_3_updates_quantities_and_prices(self):
        purchases = [
            SimpleNamespace(quantity_invoiced=Decimal("1.0000"), purchase_price=SimpleNamespace(amount=Decimal("2.00"))),
            SimpleNamespace(quantity_invoiced=Decimal("1.0000"), purchase_price=SimpleNamespace(amount=Decimal("2.00"))),
        ]
        result = apply_rule_of_3(purchases, Decimal("6.00"), lambda p: Decimal("2.00"))
        self.assertIsNotNone(result)
        self.assertEqual([p.quantity_invoiced for p in purchases], [Decimal("1.5000"), Decimal("1.5000")])
        self.assertEqual([p.purchase_price.amount for p in purchases], [Decimal("3.00"), Decimal("3.00")])
