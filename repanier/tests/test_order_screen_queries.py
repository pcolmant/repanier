"""Query-count guards for the order screen.

The order screen renders one card per offer item, and each card reads
product, producer, department and production modes, the member's
purchase, the like state and the producer invoice status. Before the
grouped query helpers, every one of those was one query per card: the
page issued dozens of queries that grew linearly with the catalogue.

These tests pin the two properties that matter:
- the rendered content is unchanged (product and producer names visible);
- the query count no longer grows with the number of offer items.
"""
import datetime
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from repanier.const import SaleStatus, Vat
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.offeritem import OfferItemReadOnly
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.task import task_order
from repanier.tools import create_or_update_one_cart_item

D = Decimal


@override_settings(
    REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER=False,
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class OrderScreenQueriesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        # The configuration record a real site always has
        Configuration.objects.create(
            group_name="Test Group",
            name="100",  # PermanenceName.PERMANENCE
            bank_account="BE99 9999 9999 9999",
            currency="100",  # Currency.EUR
        )
        cls.user = User.objects.create_user(
            username="counter@example.com", email="counter@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=cls.user, short_basket_name="Compteur", may_order=True
        )
        cls.producer = Producer.objects.create(short_profile_name="Ferme Compteur")

    def _open_permanence_with_products(self, product_names):
        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(), status=SaleStatus.PLANNED
        )
        permanence.producers.add(self.producer)
        products = {}
        for name in product_names:
            product = Product.objects.create(
                producer=self.producer,
                long_name_v2=name,
                order_unit="100",  # PC
                producer_unit_price=D("2.50"),
                vat_level=Vat.VAT_100,
                stock=D("99"),
            )
            product.is_into_offer = True
            product.save()
            products[name] = product
        task_order.open_order(permanence.id, send_mail=False)
        # The producer is shared with the other permanence of this test
        # case: open_order gave this permanence an offer item for every
        # in-offer product of the producer.
        return permanence, products

    def _order_one_item(self, permanence, product):
        offer_item = OfferItemReadOnly.objects.get(
            permanence_id=permanence.id, product_id=product.id
        )
        CustomerInvoice.get_or_create_invoice(
            permanence_id=permanence.id,
            customer_id=self.customer.id,
            status=SaleStatus.OPENED,
        )
        create_or_update_one_cart_item(
            customer=self.customer, offer_item_id=offer_item.id, q_order=D("2"), comment=""
        )

    def _count_queries_of_order_page(self, permanence_id):
        self.client.force_login(self.user)
        url = reverse("repanier:order_view", args=[permanence_id])
        # Warm-up: first render creates the order-responsible staff
        # members and loads the site; keep them out of the measurement.
        response = self.client.get(url, HTTP_HX_REQUEST="true")
        self.assertEqual(response.status_code, 200)
        with CaptureQueriesContext(connection) as context:
            response = self.client.get(url, HTTP_HX_REQUEST="true")
        self.assertEqual(response.status_code, 200)
        return len(context.captured_queries), response

    def test_the_order_screen_renders_without_a_boot_seeded_notification(self):
        # CI boots the process against a not-yet-migrated database:
        # ready() cannot seed the Notification and the setting stays
        # None until a Notification is saved. The order screen must
        # render anyway, like with a blank notification.
        small, _ = self._open_permanence_with_products(["Navets"])
        self.client.force_login(self.user)
        url = reverse("repanier:order_view", args=[small.id])
        with mock.patch(
            "django.conf.settings.REPANIER_SETTINGS_NOTIFICATION", None
        ):
            response = self.client.get(url, HTTP_HX_REQUEST="true")
        self.assertEqual(response.status_code, 200)

    def test_query_count_does_not_grow_with_the_number_of_offer_items(self):
        small, small_products = self._open_permanence_with_products(["Navets"])
        self._order_one_item(small, small_products["Navets"])
        count_small, response_small = self._count_queries_of_order_page(small.id)
        self.assertContains(response_small, "Navets")
        self.assertContains(response_small, "Ferme Compteur")

        big, big_products = self._open_permanence_with_products(
            ["Grosses navets", "Carottes", "Poireaux", "Salades", "Oignons", "Ails"]
        )
        self._order_one_item(big, big_products["Grosses navets"])
        count_big, response_big = self._count_queries_of_order_page(big.id)
        for name in ("Navets", "Carottes", "Poireaux", "Salades", "Oignons", "Ails"):
            self.assertContains(response_big, name)

        # The cards really carry the quantity dropdown and the like
        # button: the guarded code paths are exercised, not skipped.
        # The rendered "2 pcs" also proves the member's purchase was
        # read through the grouped purchase map.
        self.assertIn(b"quantity-dropdown", response_small.content)
        self.assertIn(b"btn_like", response_small.content)
        self.assertIn(b"2 pcs", response_small.content)
        # Five more cards cost at most the pagination bookkeeping, never
        # a fixed number of queries per card.
        self.assertLessEqual(
            count_big,
            count_small + 2,
            f"order screen issued {count_big} queries for 6 offer items "
            f"vs {count_small} for 1: a per-card query pattern is back",
        )

    def test_query_count_stays_flat_when_cards_show_a_purchase(self):
        # A card with an ordered quantity reads the purchase, the
        # customer invoice and the expired reservations: all grouped
        # per screen, not per card.
        big, big_products = self._open_permanence_with_products(
            ["Navets", "Carottes", "Poireaux", "Salades", "Oignons", "Ails"]
        )
        self._order_one_item(big, big_products["Navets"])
        count_one_purchase, _ = self._count_queries_of_order_page(big.id)

        self._order_one_item(big, big_products["Carottes"])
        self._order_one_item(big, big_products["Poireaux"])
        count_three_purchases, _ = self._count_queries_of_order_page(big.id)

        self.assertLessEqual(
            count_three_purchases,
            count_one_purchase + 2,
            f"two more purchases cost {count_three_purchases - count_one_purchase} "
            f"extra queries: a per-card query pattern is back",
        )
