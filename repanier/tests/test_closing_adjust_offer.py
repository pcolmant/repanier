import datetime
from decimal import Decimal

from django.contrib import admin
from django.contrib.auth.models import User
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, TestCase, override_settings

from repanier.admin.permanence_done import PermanenceDoneAdmin
from repanier.const import OrderUnit, SaleStatus, Vat
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice, ProducerInvoice
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence, PermanenceDone
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import Purchase

D = Decimal


@override_settings(SECURE_SSL_REDIRECT=False)
class ClosingAdjustOfferIntegrationTest(TestCase):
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
            username="admin-caisse@example.com",
            email="admin-caisse@example.com",
            password="password",
        )
        # Required by PermanenceDoneAdmin.has_change_permission attribute access.
        self.superuser.is_invoice_manager = True
        self.superuser.is_order_manager = True
        self.factory = RequestFactory()
        self.model_admin = PermanenceDoneAdmin(PermanenceDone, admin.site)
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
        )
        self.permanence.producers.add(self.producer)
        self.product = Product.objects.create(
            producer=self.producer,
            long_name_v2="Pommes",
            order_unit=OrderUnit.KG,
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
            order_unit=OrderUnit.KG,
            producer_unit_price=D("2.00"),
            customer_unit_price=D("2.50"),
            unit_deposit=D("0.00"),
            may_order=True,
        )
        self.producer_invoice = ProducerInvoice.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            status=SaleStatus.SEND,
        )

    def _make_customer_and_purchase(self, suffix, qty, price):
        user = User.objects.create_user(username=f"c{suffix}@example.com", password="x")
        customer = Customer.objects.create(user=user, short_basket_name=f"Client {suffix}", may_order=True)
        invoice = CustomerInvoice.objects.create(
            permanence=self.permanence,
            customer=customer,
            customer_charged_id=customer.id,
            status=SaleStatus.SEND,
        )
        purchase = Purchase.objects.create(
            permanence=self.permanence,
            offer_item=self.offer_item,
            producer=self.producer,
            customer=customer,
            customer_invoice=invoice,
            producer_invoice=self.producer_invoice,
            status=SaleStatus.SEND,
            quantity_ordered=qty,
            quantity_invoiced=qty,
            purchase_price=price,
            selling_price=price,
            comment="",
        )
        return purchase

    def _post(self, data):
        from unittest.mock import patch
        from django.http import HttpResponse

        request = self.factory.post("/", data=data)
        request.user = self.superuser
        middleware = SessionMiddleware(lambda r: None)
        middleware.process_request(request)
        request.session.save()
        setattr(request, "_messages", FallbackStorage(request))
        view = self.model_admin.closing_adjust_offer
        original = getattr(view, "__wrapped__", view)
        with patch.object(self.model_admin, "_closing_products_response", return_value=HttpResponse("ok")):
            return original(
                self.model_admin,
                request,
                permanence_id=self.permanence.id,
                permanence=self.permanence,
                offer_item_id=self.offer_item.id,
            )

    def test_nominal_qty_edit_updates_purchase(self):
        purchase = self._make_customer_and_purchase("1", D("1.0000"), D("2.00"))
        response = self._post({
            f"qty_{purchase.id}": "1.5000",
            f"price_{purchase.id}": "2.00",
            f"comment_{purchase.id}": "",
            "offer_producer_unit_price": "2.00",
            "offer_unit_deposit": "0.00",
            "offer_long_name": "Pommes",
        })
        self.assertEqual(response.status_code, 200)
        purchase.refresh_from_db()
        self.assertEqual(purchase.quantity_invoiced, D("1.5000"))
        self.assertEqual(purchase.purchase_price.amount, D("3.00"))

    def test_rule_of_3_redistributes_quantities(self):
        from unittest.mock import patch
        from django.http import HttpResponse

        p1 = self._make_customer_and_purchase("a", D("1.0000"), D("2.00"))
        p2 = self._make_customer_and_purchase("b", D("1.0000"), D("2.00"))
        captured = {}

        def fake_render(request, template_name, context):
            captured["context"] = context
            return HttpResponse("ok")

        with patch.object(self.model_admin.admin_site, "each_context", return_value={}), \
             patch("repanier.admin.permanence_done.render", side_effect=fake_render):
            response = self._post({
                "preview": "1",
                f"qty_{p1.id}": "1.0000",
                f"price_{p1.id}": "2.00",
                f"comment_{p1.id}": "",
                f"qty_{p2.id}": "1.0000",
                f"price_{p2.id}": "2.00",
                f"comment_{p2.id}": "",
                "offer_producer_unit_price": "2.00",
                "offer_unit_deposit": "0.00",
                "offer_long_name": "Pommes",
                "rule_of_3_target": "6.00",
            })

        self.assertEqual(response.status_code, 200)
        ctx = captured["context"]
        purchases = list(ctx["purchases"])
        self.assertEqual(sum((p.quantity_invoiced for p in purchases), D("0.0000")), D("3.0000"))
        self.assertEqual(sum((p.purchase_price.amount for p in purchases), D("0.00")), D("6.00"))
        # preview does not persist
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual(p1.quantity_invoiced, D("1.0000"))




