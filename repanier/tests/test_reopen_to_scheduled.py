import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.utils.translation import gettext as _

from repanier.const import OrderUnit, SaleStatus, Vat
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.task import task_order
from repanier.tools import create_or_update_one_cart_item


D = Decimal


def utc_today():
    return timezone.now().date()


@override_settings(REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER=False)
class ReopenToScheduledTest(TestCase):
    def setUp(self):
        cache.clear()
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        self.staff = User.objects.create_superuser(
            username="staff@example.com", email="staff@example.com", password="x"
        )
        self.client.force_login(self.staff)

        customer_user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        self.customer = Customer.objects.create(
            user=customer_user, short_basket_name="Client", may_order=True
        )
        customer_user2 = User.objects.create_user(
            username="client2@example.com", email="client2@example.com", password="x"
        )
        self.customer2 = Customer.objects.create(
            user=customer_user2, short_basket_name="Client2", may_order=True
        )
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        self.product = Product.objects.create(
            producer=self.producer,
            long_name_v2="Produit",
            order_unit=OrderUnit.PC,
            producer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
            stock=D("99"),
            is_into_offer=True,
        )
        self.product2 = Product.objects.create(
            producer=self.producer,
            long_name_v2="Produit2",
            order_unit=OrderUnit.PC,
            producer_unit_price=D("3.00"),
            vat_level=Vat.VAT_100,
            stock=D("99"),
            is_into_offer=True,
        )

    def _create_permanence(self):
        permanence = Permanence.objects.create(
            permanence_date=utc_today(),
            status=SaleStatus.PLANNED,
            automatic_closing_date=utc_today(),
        )
        permanence.producers.add(self.producer)
        return permanence

    def _open_and_order(self, permanence, customer, product, qty=D("1")):
        CustomerInvoice.get_or_create_invoice(
            permanence_id=permanence.id,
            customer_id=customer.id,
            status=SaleStatus.OPENED,
        )
        offer_item = OfferItem.objects.get(permanence=permanence, product=product)
        purchase, updated = create_or_update_one_cart_item(
            customer=customer,
            offer_item_id=offer_item.id,
            q_order=qty,
            comment="",
        )
        self.assertTrue(updated)
        return purchase

    def _close_to_send(self, permanence):
        task_order.close_order(
            permanence.id,
            everything=True,
            deliveries_id=(),
            send_mail=False,
        )
        permanence.refresh_from_db()
        self.assertIn(permanence.status, [SaleStatus.CLOSED, SaleStatus.SEND])

    def _messages(self, response):
        return [str(m) for m in getattr(response.wsgi_request, "_messages", [])]

    def test_reopen_to_scheduled_keeps_orders_and_allows_new_orders(self):
        permanence = self._create_permanence()
        task_order.open_order(permanence.id, send_mail=False)
        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.OPENED)

        purchase1 = self._open_and_order(permanence, self.customer, self.product, D("2"))
        self._close_to_send(permanence)
        if permanence.status != SaleStatus.SEND:
            permanence.set_status(old_status=permanence.status, new_status=SaleStatus.SEND)
            permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.SEND)

        url = reverse("admin:permanence-reopen-to-scheduled", args=[permanence.id])
        response = self.client.get(url, follow=True, secure=True)
        self.assertEqual(response.status_code, 200, (response.redirect_chain, self._messages(response)))
        self.assertContains(response, escape(_("This operation is not usual.")))

        response = self.client.post(
            url, {"apply": "1", "action": "reopen_to_scheduled"}, follow=True, secure=True
        )
        self.assertEqual(response.status_code, 200, (response.redirect_chain, self._messages(response)))

        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.PLANNED, self._messages(response))
        self.assertEqual(permanence.highest_status, SaleStatus.SEND)
        self.assertIsNone(permanence.automatic_closing_date)
        self.assertIsNone(permanence.reminder_sent_at)

        purchase1.refresh_from_db()
        self.assertEqual(purchase1.quantity_ordered, D("2"))

        task_order.open_order(permanence.id, send_mail=False)
        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.OPENED)

        purchase1.refresh_from_db()
        self.assertEqual(purchase1.quantity_ordered, D("2"))

        purchase2 = self._open_and_order(permanence, self.customer2, self.product2, D("3"))

        self._close_to_send(permanence)
        if permanence.status != SaleStatus.SEND:
            permanence.set_status(old_status=permanence.status, new_status=SaleStatus.SEND)
            permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.SEND)

        purchase1.refresh_from_db()
        purchase2.refresh_from_db()
        self.assertEqual(purchase1.quantity_ordered, D("2"))
        self.assertEqual(purchase2.quantity_ordered, D("3"))

    def test_reopen_to_scheduled_keeps_member_confirmations(self):
        permanence = self._create_permanence()
        task_order.open_order(permanence.id, send_mail=False)
        self._open_and_order(permanence, self.customer, self.product, D("2"))
        customer_invoice = CustomerInvoice.objects.get(
            permanence=permanence, customer=self.customer
        )
        customer_invoice.confirm_order()
        customer_invoice.save()
        self.assertTrue(customer_invoice.is_order_confirm_send)
        confirmed_at = customer_invoice.order_confirmed_at
        seal = customer_invoice.order_seal

        self._close_to_send(permanence)
        if permanence.status != SaleStatus.SEND:
            permanence.set_status(old_status=permanence.status, new_status=SaleStatus.SEND)
            permanence.refresh_from_db()

        url = reverse("admin:permanence-reopen-to-scheduled", args=[permanence.id])
        response = self.client.get(url, secure=True)
        self.assertContains(
            response,
            escape(
                _(
                    "The confirmed orders keep their confirmation: they are re-signed on the basis of the current quantities. The members may modify their order again."
                )
            ),
        )

        self.client.post(
            url, {"apply": "1", "action": "reopen_to_scheduled"}, follow=True, secure=True
        )
        customer_invoice.refresh_from_db()
        # Unchanged content: the confirmation is kept with its original
        # timestamp, the seal is untouched.
        self.assertTrue(customer_invoice.is_order_confirm_send)
        self.assertEqual(customer_invoice.order_seal, seal)
        self.assertEqual(customer_invoice.order_confirmed_at, confirmed_at)

    def test_back_to_scheduled_keeps_member_confirmations(self):
        permanence = self._create_permanence()
        task_order.open_order(permanence.id, send_mail=False)
        self._open_and_order(permanence, self.customer, self.product, D("1"))
        customer_invoice = CustomerInvoice.objects.get(
            permanence=permanence, customer=self.customer
        )
        customer_invoice.confirm_order()
        customer_invoice.save()
        self.assertTrue(customer_invoice.is_order_confirm_send)
        confirmed_at = customer_invoice.order_confirmed_at
        seal = customer_invoice.order_seal

        url = reverse("admin:permanence-back-to-scheduled", args=[permanence.id])
        response = self.client.get(url, secure=True)
        self.assertContains(
            response,
            escape(
                _(
                    "The confirmed orders keep their confirmation: they are re-signed on the basis of the current quantities. The members may modify their order again."
                )
            ),
        )

        self.client.post(
            url, {"apply": "1", "action": "back_to_scheduled"}, follow=True, secure=True
        )
        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.PLANNED, self._messages(response))
        customer_invoice.refresh_from_db()
        self.assertTrue(customer_invoice.is_order_confirm_send)
        self.assertEqual(customer_invoice.order_seal, seal)
        self.assertEqual(customer_invoice.order_confirmed_at, confirmed_at)

    def test_automatic_closing_cannot_be_reactivated_after_reopen(self):
        permanence = self._create_permanence()
        task_order.open_order(permanence.id, send_mail=False)
        self._open_and_order(permanence, self.customer, self.product, D("1"))
        self._close_to_send(permanence)
        if permanence.status != SaleStatus.SEND:
            permanence.set_status(old_status=permanence.status, new_status=SaleStatus.SEND)
            permanence.refresh_from_db()

        url = reverse("admin:permanence-reopen-to-scheduled", args=[permanence.id])
        response = self.client.post(
            url, {"apply": "1", "action": "reopen_to_scheduled"}, follow=True, secure=True
        )
        self.assertEqual(response.status_code, 200, (response.redirect_chain, self._messages(response)))
        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.PLANNED, self._messages(response))
        self.assertIsNone(permanence.automatic_closing_date)

        from repanier.admin.sale import SaleAdmin
        from django.contrib.admin.sites import AdminSite

        admin = SaleAdmin(Permanence, AdminSite())
        readonly = admin.get_readonly_fields(None, permanence)
        self.assertIn("automatic_closing_date", readonly)
