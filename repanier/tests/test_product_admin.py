from decimal import Decimal

from django.http import QueryDict
from django.test import TestCase

from repanier.const import DECIMAL_ZERO, OrderUnit, Vat
from repanier.models.lut import LUT_DepartmentForCustomer
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.admin.product import ProductDataForm, ProductResource

D = Decimal


class ProductAdminTest(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        self.department = LUT_DepartmentForCustomer.objects.create(
            short_name_v2="Rayon"
        )

    def _form_data(self, **overrides):
        data = QueryDict("", mutable=True)
        data.update(
            {
                "producer": str(self.producer.id),
                "department_for_customer": str(self.department.id),
                "long_name_v2": "Produit",
                "order_unit": str(OrderUnit.PC),
                "producer_unit_price": "2.00",
                "customer_unit_price": "2.50",
                "unit_deposit": "0.00",
                "order_average_weight": "1.000",
                "customer_minimum_order_quantity": "1",
                "customer_increment_order_quantity": "1",
                "stock": "0",
                "vat_level": str(Vat.VAT_100),
                "placement": "400",
                "is_active": "on",
                "is_into_offer": "",
                "wrapped": "",
            }
        )
        data.setlist("likes", [])
        data.setlist("production_mode", [])
        for k, v in overrides.items():
            data[k] = v
        return data

    def test_membership_fee_excluded_from_product_form_choices(self):
        form = ProductDataForm()
        choices = [str(c[0]) for c in form.fields["order_unit"].choices]
        self.assertNotIn(str(OrderUnit.MEMBERSHIP_FEE), choices)

    def test_deposit_negative_price_input_refused_and_positive_stored_negative(self):
        data = self._form_data(
            order_unit=str(OrderUnit.DEPOSIT),
            producer_unit_price="-1.00",
            stock="0",
        )
        form = ProductDataForm(data=data)
        form.fields["likes"].required = False
        form.fields["production_mode"].required = False
        self.assertFalse(form.is_valid())
        self.assertIn("producer_unit_price", form.errors)

        data = self._form_data(
            order_unit=str(OrderUnit.DEPOSIT),
            producer_unit_price="1.00",
            stock="5",
        )
        form = ProductDataForm(data=data)
        form.fields["likes"].required = False
        form.fields["production_mode"].required = False
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["producer_unit_price"], D("-1.00"))
        self.assertEqual(form.cleaned_data["stock"], DECIMAL_ZERO)
        self.assertEqual(form.cleaned_data.get("unit_deposit", DECIMAL_ZERO), DECIMAL_ZERO)

    def test_deposit_product_displays_abs_price_in_form(self):
        product = Product.objects.create(
            producer=self.producer,
            department_for_customer=self.department,
            long_name_v2="Consigne",
            order_unit=OrderUnit.DEPOSIT,
            producer_unit_price=D("-0.50"),
            customer_unit_price=D("-0.50"),
            unit_deposit=D("0"),
            vat_level=Vat.VAT_100,
        )
        form = ProductDataForm(instance=product)
        self.assertEqual(form.initial["producer_unit_price"], D("0.50"))

    def test_decimal_rules_for_kg_lt_and_pc_kg(self):
        kg = Product.objects.create(
            producer=self.producer,
            department_for_customer=self.department,
            long_name_v2="Kg",
            order_unit=OrderUnit.KG,
            producer_unit_price=D("2.00"),
            customer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
        )
        form = ProductDataForm(instance=kg)
        self.assertEqual(form.fields["customer_minimum_order_quantity"].decimal_places, 3)
        self.assertEqual(form.fields["customer_increment_order_quantity"].decimal_places, 3)
        self.assertEqual(form.fields["stock"].decimal_places, 3)
        self.assertEqual(form.fields["stock"].widget.attrs.get("step"), "0.001")

        pc_kg = Product.objects.create(
            producer=self.producer,
            department_for_customer=self.department,
            long_name_v2="PcKg",
            order_unit=OrderUnit.PC_KG,
            producer_unit_price=D("2.00"),
            customer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
        )
        form = ProductDataForm(instance=pc_kg)
        self.assertEqual(form.fields["customer_increment_order_quantity"].decimal_places, 0)
        self.assertEqual(form.fields["customer_increment_order_quantity"].widget.attrs.get("step"), "1")

    def test_resource_normalizes_positive_deposit_price_to_negative(self):
        resource = ProductResource()
        instance = Product(order_unit=OrderUnit.DEPOSIT)
        row = {
            "producer_unit_price": "1.00",
            "unit_deposit": "0.00",
            "customer_minimum_order_quantity": "1",
            "customer_increment_order_quantity": "1",
            "stock": "0",
        }
        instance.producer_unit_price = D("1.00")
        instance.unit_deposit = D("0")
        instance.customer_minimum_order_quantity = D("1")
        instance.customer_increment_order_quantity = D("1")
        instance.stock = D("0")
        resource.before_save_instance(instance, row)
        self.assertEqual(instance.producer_unit_price, D("-1.00"))
        self.assertEqual(instance.stock, D("0"))
        self.assertEqual(instance.unit_deposit, D("0"))
    def test_admin_duplicate_regenerates_technical_uuid_and_clears_reference(self):
        # Production databases carry UNIQUE + NOT NULL on technical_uuid
        # (added by migrate_product_reference): a duplicate must never
        # reuse the original product's uuid. Reference is user-managed and
        # must not be auto-copied/generated as a UUID.
        import uuid

        from repanier.const import EMPTY_STRING
        from repanier.task import task_product

        original_uuid = uuid.uuid4()
        product = Product.objects.create(
            producer=self.producer,
            department_for_customer=self.department,
            long_name_v2="Produit",
            reference="REF-001",
            order_unit=OrderUnit.PC,
            producer_unit_price=D("2.00"),
            customer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
            technical_uuid=original_uuid,
        )
        original_pk = product.pk
        other_producer = Producer.objects.create(short_profile_name="Autre")
        # admin_duplicate mutates the passed instance: after save(), it is
        # the new (duplicated) row.
        task_product.admin_duplicate(product, other_producer)
        duplicate = Product.objects.get(pk=product.pk)
        original = Product.objects.get(pk=original_pk)
        self.assertNotEqual(duplicate.pk, original_pk)
        self.assertIsNotNone(duplicate.technical_uuid)
        self.assertNotEqual(duplicate.technical_uuid, original_uuid)
        self.assertEqual(duplicate.reference, EMPTY_STRING)
        self.assertEqual(duplicate.producer, other_producer)
        self.assertEqual(original.reference, "REF-001")
        self.assertEqual(original.technical_uuid, original_uuid)
