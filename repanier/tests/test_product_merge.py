from decimal import Decimal
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from repanier.const import DECIMAL_ZERO, OrderUnit, Vat
from repanier.models.lut import LUT_DepartmentForCustomer
from repanier.models.offeritem import OfferItemReadOnly
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.product_alias import ProductAlias
from repanier.models.product_duplicate_decision import ProductDuplicateDecision


class ProductMergeAdminTest(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="pass"
        )
        self.client.force_login(self.admin)
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        self.department = LUT_DepartmentForCustomer.objects.create(short_name_v2="Rayon")

    def _make_product(self, name, **kwargs):
        defaults = dict(
            producer=self.producer,
            department_for_customer=self.department,
            long_name_v2=name,
            order_unit=OrderUnit.PC,
            producer_unit_price=Decimal("2.00"),
            customer_unit_price=Decimal("2.00"),
            unit_deposit=DECIMAL_ZERO,
            vat_level=Vat.VAT_100,
            is_active=True,
        )
        defaults.update(kwargs)
        return Product.objects.create(**defaults)

    def test_merge_deactivates_duplicate_and_creates_alias(self):
        canonical = self._make_product("Pomme")
        duplicate = self._make_product("Pomme ")
        url = reverse("admin:product-merge")
        response = self.client.post(url, {
            "left": str(canonical.pk),
            "right": str(duplicate.pk),
            "canonical": str(canonical.pk),
            "action": "merge",
        }, secure=True)
        self.assertIn(response.status_code, (301, 302))
        canonical.refresh_from_db()
        duplicate.refresh_from_db()
        self.assertTrue(canonical.is_active)
        self.assertFalse(duplicate.is_active)
        self.assertFalse(duplicate.is_into_offer)
        self.assertTrue(ProductAlias.objects.filter(canonical_product=canonical, alias_label="Pomme").exists())
        self.assertTrue(ProductDuplicateDecision.objects.filter(
            decision=ProductDuplicateDecision.DECISION_MERGED,
            canonical_product=canonical,
            duplicate_product=duplicate,
        ).exists())

    def test_merge_repoints_offer_item_history_to_canonical(self):
        canonical = self._make_product("Poire")
        duplicate = self._make_product("Poire ")
        permanence = Permanence.objects.create(permanence_date=date.today())
        offer_item = OfferItemReadOnly.objects.create(
            permanence=permanence,
            product=duplicate,
            producer=self.producer,
            long_name_v2="Poire",
            order_unit=OrderUnit.PC,
            producer_unit_price=Decimal("1.00"),
            customer_unit_price=Decimal("1.00"),
            unit_deposit=DECIMAL_ZERO,
            vat_level=Vat.VAT_100,
        )
        url = reverse("admin:product-merge")
        response = self.client.post(url, {
            "left": str(canonical.pk),
            "right": str(duplicate.pk),
            "canonical": str(canonical.pk),
            "action": "merge",
        }, secure=True)
        self.assertIn(response.status_code, (301, 302))
        duplicate.refresh_from_db()
        offer_item.refresh_from_db()
        self.assertFalse(duplicate.is_active)
        self.assertEqual(offer_item.product_id, canonical.pk)

    def test_second_merge_submit_is_a_polite_noop(self):
        canonical = self._make_product("Pomme")
        duplicate = self._make_product("Pomme ")
        url = reverse("admin:product-merge")
        data = {
            "left": str(canonical.pk),
            "right": str(duplicate.pk),
            "canonical": str(canonical.pk),
            "action": "merge",
        }
        first = self.client.post(url, data, secure=True)
        self.assertIn(first.status_code, (301, 302))
        duplicate.refresh_from_db()
        self.assertFalse(duplicate.is_active)
        decisions = ProductDuplicateDecision.objects.filter(
            decision=ProductDuplicateDecision.DECISION_MERGED,
            canonical_product=canonical,
            duplicate_product=duplicate,
        )
        self.assertEqual(decisions.count(), 1)
        # A double click resubmits the same POST while the first merge is
        # still running or just finished: the server turns it into a
        # polite no-op instead of merging twice.
        second = self.client.post(url, data, secure=True)
        self.assertEqual(second.status_code, 302)
        self.assertIn("find-duplicates", second["Location"])
        self.assertEqual(decisions.count(), 1)
        canonical.refresh_from_db()
        self.assertTrue(canonical.is_active)
        self.assertFalse(duplicate.is_active)

    def test_mark_not_duplicate_records_decision(self):
        left = self._make_product("Ail")
        right = self._make_product("Ail vert")
        url = reverse("admin:product-merge")
        response = self.client.post(url, {
            "left": str(left.pk),
            "right": str(right.pk),
            "action": "not_duplicate",
        }, secure=True)
        self.assertIn(response.status_code, (301, 302))
        self.assertTrue(ProductDuplicateDecision.objects.filter(
            decision=ProductDuplicateDecision.DECISION_NOT_DUPLICATE,
            left_product=left,
            right_product=right,
        ).exists())
