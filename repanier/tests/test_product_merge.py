from decimal import Decimal
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from repanier.const import DECIMAL_ZERO, OrderUnit, SaleStatus, Vat
from repanier.models.customer import Customer
from repanier.models.lut import LUT_DepartmentForCustomer
from repanier.models.offeritem import OfferItemReadOnly
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.product_alias import ProductAlias
from repanier.models.product_duplicate_decision import ProductDuplicateDecision
from repanier.models.purchase import Purchase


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
        User = get_user_model()
        member = User.objects.create_user(
            username="member", email="member@example.com", password="pass"
        )
        self.customer = Customer.objects.create(
            user=member, short_basket_name="Membre", may_order=True
        )

    def _make_offer_item(self, permanence, product, name=None):
        return OfferItemReadOnly.objects.create(
            permanence=permanence,
            product=product,
            producer=self.producer,
            long_name_v2=name or product.long_name_v2,
            order_unit=OrderUnit.PC,
            producer_unit_price=Decimal("1.00"),
            customer_unit_price=Decimal("1.00"),
            unit_deposit=DECIMAL_ZERO,
            vat_level=Vat.VAT_100,
        )

    def _make_purchase(self, permanence, offer_item, qty=Decimal("3")):
        return Purchase.objects.create(
            permanence=permanence,
            offer_item=offer_item,
            producer=self.producer,
            customer=self.customer,
            quantity_ordered=qty,
        )

    def _merge(self, canonical, duplicate):
        return self.client.post(
            reverse("admin:product-merge"),
            {
                "left": str(canonical.pk),
                "right": str(duplicate.pk),
                "canonical": str(canonical.pk),
                "action": "merge",
            },
            secure=True,
        )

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
        response = self._merge(canonical, duplicate)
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
        response = self._merge(canonical, duplicate)
        self.assertIn(response.status_code, (301, 302))
        duplicate.refresh_from_db()
        offer_item.refresh_from_db()
        self.assertFalse(duplicate.is_active)
        self.assertEqual(offer_item.product_id, canonical.pk)

    def test_second_merge_submit_is_a_polite_noop(self):
        canonical = self._make_product("Pomme")
        duplicate = self._make_product("Pomme ")
        data = {
            "left": str(canonical.pk),
            "right": str(duplicate.pk),
            "canonical": str(canonical.pk),
            "action": "merge",
        }
        first = self.client.post(reverse("admin:product-merge"), data, secure=True)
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
        second = self.client.post(reverse("admin:product-merge"), data, secure=True)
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

    def test_merge_refuses_products_from_different_producers(self):
        canonical = self._make_product("Pomme")
        other_producer = Producer.objects.create(short_profile_name="Autre ferme")
        duplicate = self._make_product("Pomme ", producer=other_producer)
        response = self._merge(canonical, duplicate)
        self.assertIn(response.status_code, (301, 302))
        self.assertIn(f"producer={canonical.producer_id}", response["Location"])
        canonical.refresh_from_db()
        duplicate.refresh_from_db()
        self.assertTrue(canonical.is_active)
        self.assertTrue(duplicate.is_active)
        self.assertFalse(ProductDuplicateDecision.objects.exists())

    def test_merge_refuses_the_same_product_twice(self):
        pomme = self._make_product("Pomme")
        response = self._merge(pomme, pomme)
        self.assertIn(response.status_code, (301, 302))
        pomme.refresh_from_db()
        self.assertTrue(pomme.is_active)
        self.assertFalse(ProductDuplicateDecision.objects.exists())

    def test_merge_preserves_the_purchase_history(self):
        # No conflict: the canonical product has no offer item in the
        # permanence of the duplicate. The member's history survives the
        # merge: the purchase keeps its quantity and now points at the
        # offer item repointed to the canonical product.
        canonical = self._make_product("Poire")
        duplicate = self._make_product("Poire ")
        permanence = Permanence.objects.create(
            permanence_date=date.today(), status=SaleStatus.INVOICED
        )
        offer_item = self._make_offer_item(permanence, duplicate)
        purchase = self._make_purchase(permanence, offer_item, qty=Decimal("3"))

        response = self._merge(canonical, duplicate)
        self.assertIn(response.status_code, (301, 302))

        offer_item.refresh_from_db()
        purchase.refresh_from_db()
        duplicate.refresh_from_db()
        self.assertEqual(offer_item.product_id, canonical.pk)
        self.assertEqual(purchase.offer_item_id, offer_item.pk)
        self.assertEqual(purchase.quantity_ordered, Decimal("3"))
        self.assertFalse(duplicate.is_active)
        self.assertTrue(ProductDuplicateDecision.objects.filter(
            decision=ProductDuplicateDecision.DECISION_MERGED,
            canonical_product=canonical,
            duplicate_product=duplicate,
        ).exists())

    def test_merge_is_blocked_when_both_products_are_sold_in_the_same_open_permanence(self):
        canonical = self._make_product("Poire")
        duplicate = self._make_product("Poire ")
        permanence = Permanence.objects.create(
            permanence_date=date.today(), status=SaleStatus.OPENED
        )
        self._make_offer_item(permanence, canonical)
        offer_item_duplicate = self._make_offer_item(permanence, duplicate)
        self._make_purchase(permanence, offer_item_duplicate)

        response = self._merge(canonical, duplicate)
        # The conflict is undeletable (purchases linked, permanence not
        # closed): the merge screen is re-rendered with the error.
        self.assertEqual(response.status_code, 200)
        canonical.refresh_from_db()
        duplicate.refresh_from_db()
        offer_item_duplicate.refresh_from_db()
        self.assertTrue(canonical.is_active)
        self.assertTrue(duplicate.is_active)
        self.assertEqual(offer_item_duplicate.product_id, duplicate.pk)
        self.assertFalse(ProductDuplicateDecision.objects.filter(
            decision=ProductDuplicateDecision.DECISION_MERGED
        ).exists())

    def test_merge_deletes_deletable_conflict_lines_then_merges(self):
        # Conflicts in a closed permanence without purchases are
        # resolved automatically: the duplicate-side lines are deleted,
        # the rest of the history is repointed.
        canonical = self._make_product("Poire")
        duplicate = self._make_product("Poire ")
        closed = Permanence.objects.create(
            permanence_date=date.today(), status=SaleStatus.CANCELLED
        )
        offer_item_canonical = self._make_offer_item(closed, canonical)
        offer_item_duplicate = self._make_offer_item(closed, duplicate)
        other_closed = Permanence.objects.create(
            permanence_date=date.today() - date.resolution, status=SaleStatus.ARCHIVED
        )
        other_offer_item_duplicate = self._make_offer_item(other_closed, duplicate)

        response = self._merge(canonical, duplicate)
        self.assertIn(response.status_code, (301, 302))

        self.assertFalse(
            OfferItemReadOnly.objects.filter(pk=offer_item_duplicate.pk).exists()
        )
        offer_item_canonical.refresh_from_db()
        other_offer_item_duplicate.refresh_from_db()
        duplicate.refresh_from_db()
        self.assertEqual(offer_item_canonical.product_id, canonical.pk)
        self.assertEqual(other_offer_item_duplicate.product_id, canonical.pk)
        self.assertFalse(duplicate.is_active)

    def test_delete_conflict_offer_item_action(self):
        canonical = self._make_product("Poire")
        duplicate = self._make_product("Poire ")
        closed = Permanence.objects.create(
            permanence_date=date.today(), status=SaleStatus.CANCELLED
        )
        self._make_offer_item(closed, canonical)
        offer_item_duplicate = self._make_offer_item(closed, duplicate)

        response = self.client.post(
            reverse("admin:product-merge"),
            {
                "left": str(canonical.pk),
                "right": str(duplicate.pk),
                "canonical": str(canonical.pk),
                "action": "delete_conflict_offer_item",
                "offer_item_id": str(offer_item_duplicate.pk),
            },
            secure=True,
        )
        self.assertIn(response.status_code, (301, 302))
        self.assertIn(
            f"left={canonical.pk}&right={duplicate.pk}", response["Location"]
        )
        self.assertFalse(
            OfferItemReadOnly.objects.filter(pk=offer_item_duplicate.pk).exists()
        )

    def test_delete_conflict_offer_item_is_refused_when_purchases_are_linked(self):
        canonical = self._make_product("Poire")
        duplicate = self._make_product("Poire ")
        closed = Permanence.objects.create(
            permanence_date=date.today(), status=SaleStatus.CANCELLED
        )
        self._make_offer_item(closed, canonical)
        offer_item_duplicate = self._make_offer_item(closed, duplicate)
        self._make_purchase(closed, offer_item_duplicate)

        response = self.client.post(
            reverse("admin:product-merge"),
            {
                "left": str(canonical.pk),
                "right": str(duplicate.pk),
                "canonical": str(canonical.pk),
                "action": "delete_conflict_offer_item",
                "offer_item_id": str(offer_item_duplicate.pk),
            },
            secure=True,
        )
        self.assertIn(response.status_code, (301, 302))
        # The line carrying purchases is preserved.
        self.assertTrue(
            OfferItemReadOnly.objects.filter(pk=offer_item_duplicate.pk).exists()
        )

    def test_merge_reassigns_aliases_and_deduplicates_colliding_labels(self):
        canonical = self._make_product("Pomme")
        duplicate = self._make_product("Pomme ")
        unique_alias = ProductAlias.objects.create(
            canonical_product=duplicate, alias_label="Pommes bio"
        )
        kept_alias = ProductAlias.objects.create(
            canonical_product=canonical, alias_label="Pomme douce"
        )
        ProductAlias.objects.create(
            canonical_product=duplicate, alias_label="Pomme douce"
        )

        response = self._merge(canonical, duplicate)
        self.assertIn(response.status_code, (301, 302))

        # The unique alias follows the canonical product.
        unique_alias.refresh_from_db()
        self.assertEqual(unique_alias.canonical_product_id, canonical.pk)
        # The colliding label exists exactly once, the canonical one.
        colliding = ProductAlias.objects.filter(
            canonical_product=canonical, alias_label="Pomme douce"
        )
        self.assertEqual(colliding.count(), 1)
        self.assertEqual(colliding.first().pk, kept_alias.pk)
        # The merged name is kept as a trace on the canonical product.
        self.assertTrue(
            ProductAlias.objects.filter(
                canonical_product=canonical,
                alias_label="Pomme",
                manually_validated=True,
            ).exists()
        )
