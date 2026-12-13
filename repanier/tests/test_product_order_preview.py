from decimal import Decimal as D

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from repanier.const import OrderUnit, Vat
from repanier.models.configuration import Configuration
from repanier.models.producer import Producer
from repanier.models.product import Product


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class ProductOrderPreviewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.staff = User.objects.create_superuser(
            username="staff@example.com", email="staff@example.com", password="x"
        )
        cls.producer = Producer.objects.create(
            short_profile_name="Ferme A",
            price_list_multiplier=D("1.1000"),
            producer_price_are_wo_vat=True,
        )
        cls.product = Product.objects.create(
            producer=cls.producer,
            long_name_v2="Poires",
            order_unit=OrderUnit.PC,
            producer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
            stock=D("10"),
            customer_minimum_order_quantity=D("1"),
            customer_increment_order_quantity=D("1"),
        )
        cls.product.recalculate_prices()
        cls.product.save()

    def _url(self, product=None):
        if product is None:
            return reverse("admin:product-order-preview")
        return reverse("admin:product-order-preview-existing", args=[product.pk])

    def _base_post(self, product=None):
        p = product or self.product
        return {
            "long_name_v2": p.long_name_v2,
            "order_unit": p.order_unit,
            "wrapped": "on" if p.wrapped else "",
            "customer_minimum_order_quantity": str(p.customer_minimum_order_quantity),
            "customer_increment_order_quantity": str(p.customer_increment_order_quantity),
            "stock": str(p.stock),
            "order_average_weight": str(p.order_average_weight or D("1")),
            "producer_unit_price_0": str(p.producer_unit_price.amount),
            "unit_deposit_0": str(p.unit_deposit.amount),
            "customer_unit_price_0": str(p.customer_unit_price.amount),
            "vat_level": p.vat_level,
            "producer": str(self.producer.pk),
        }

    def test_preview_requires_post_and_permission(self):
        url = self._url(self.product)
        response = self.client.get(url)
        # admin_view redirects anonymous to login
        self.assertIn(response.status_code, (302, 403))

        self.client.force_login(self.staff)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400)

    def test_preview_returns_options_for_valid_product(self):
        self.client.force_login(self.staff)
        response = self.client.post(self._url(self.product), self._base_post(self.product))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Vu par les membres", content)
        self.assertIn("<select", content)
        # min=1 step=1 stock=10 => --- + 10 qty options (+ optional Other qty)
        self.assertGreaterEqual(content.count("<option>"), 11)
        self.assertIn("Poires", content)

    def test_preview_recalculates_name_when_producer_price_changes(self):
        self.client.force_login(self.staff)
        data = self._base_post(self.product)
        data["producer_unit_price_0"] = "10.00"
        response = self.client.post(self._url(self.product), data)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        # producer_price_are_wo_vat=True, vat=0%, multiplier=1.1 => customer 11.00
        self.assertIn("11,00", content.replace("\xa0", " "))

    def test_deposit_vat_forced_on_clean(self):
        from repanier.admin.product import ProductDataForm

        data = self._base_post(self.product)
        data.update({
            "order_unit": OrderUnit.DEPOSIT,
            "vat_level": Vat.VAT_400,
            "stock": "5",
            "producer_unit_price_0": "0.50",
            "customer_unit_price_0": "0.50",
            "customer_minimum_order_quantity": "1",
            "customer_increment_order_quantity": "1",
        })
        form = ProductDataForm(data=data, instance=self.product)
        form.is_valid()
        # Ensure clean() deposit rules are exercised even if unrelated required fields are missing.
        form.cleaned_data.setdefault("producer", self.producer)
        form.cleaned_data.setdefault("reference", "")
        form.cleaned_data["order_unit"] = OrderUnit.DEPOSIT
        form.cleaned_data["vat_level"] = Vat.VAT_400
        form.cleaned_data["stock"] = D("5")
        form._errors = {}
        form.clean()
        self.assertEqual(form.cleaned_data.get("vat_level"), "100")
        self.assertEqual(form.cleaned_data.get("stock"), D("0"))
