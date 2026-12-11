"""The purchase admin save: the confirmation is an explicit choice of
the responsible. The checkbox is pre-checked when the order is already
confirmed (saving re-signs it, the common correction path); saving
without it cancels the confirmation flag, the seal stays as the
reference of the confirmed floor.
"""
import datetime
from decimal import Decimal as D

from django.contrib import admin as django_admin
from django.test import RequestFactory, TestCase, override_settings

from repanier.admin.purchase import PurchaseAdmin, PurchaseForm
from repanier.const import OrderConfirmedBy, SaleStatus
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.order_confirmation import OrderConfirmation
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.tools import create_or_update_one_cart_item


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class ConfirmAfterSaveTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.config = Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(), status=SaleStatus.OPENED
        )
        cls.producer = Producer.objects.create(short_profile_name="Ferme")
        cls.permanence.producers.add(cls.producer)
        cls.product = Product.objects.create(
            producer=cls.producer,
            long_name_v2="Poires",
            order_unit="100",
            producer_unit_price=D("2.50"),
            vat_level="100",
            stock=D("99"),
        )
        cls.product.is_into_offer = True
        cls.product.save()
        from django.contrib.auth.models import User

        user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=user, short_basket_name="Client", may_order=True
        )
        cls.offer_item = cls.product.get_or_create_offer_item(cls.permanence)
        CustomerInvoice.get_or_create_invoice(
            permanence_id=cls.permanence.id,
            customer_id=cls.customer.id,
            status=SaleStatus.OPENED,
        )
        create_or_update_one_cart_item(
            customer=cls.customer,
            offer_item_id=cls.offer_item.id,
            q_order=D("2"),
            comment="",
        )
        cls.customer_invoice = CustomerInvoice.objects.get(
            permanence=cls.permanence, customer=cls.customer
        )
        # The cash register (purchase admin) edits at the SEND status.
        cls.permanence.set_status(
            old_status=SaleStatus.OPENED, new_status=SaleStatus.SEND, everything=True
        )
        cls.permanence.refresh_from_db()

    def _purchase(self):
        from repanier.models.purchase import Purchase

        return Purchase.objects.get(
            customer_invoice=self.customer_invoice, offer_item=self.offer_item
        )

    def _form_data(self, quantity, confirm_after_save):
        return {
            "permanence": str(self.permanence.id),
            "customer": str(self.customer.id),
            "producer": str(self.producer.id),
            "offer_item": str(self.offer_item.id),
            "quantity": str(quantity),
            "comment": "",
            "confirm_after_save": "on" if confirm_after_save else "",
        }

    def _save(self, confirm_after_save):
        purchase = self._purchase()
        model_admin = django_admin.site._registry[purchase.__class__]
        request = RequestFactory().post("/coordi/repanier/purchase/")
        # Same construction as the admin: the form is limited to the
        # fields returned by get_fields (fields="__all__" of the
        # declared form never applies in the real usage).
        form_class = model_admin.get_form(request, obj=purchase)
        form = form_class(
            self._form_data(D("5"), confirm_after_save), instance=purchase
        )
        self.assertTrue(form.is_valid(), form.errors)
        model_admin.save_model(request, purchase, form, change=True)

    def test_the_checkbox_is_prechecked_when_the_order_is_confirmed(self):
        self.customer_invoice.confirm_order()
        self.customer_invoice.save()
        form = PurchaseForm(instance=self._purchase())
        self.assertTrue(form.fields["confirm_after_save"].initial)
        # Not confirmed: unchecked.
        self.customer_invoice.cancel_confirm_order()
        self.customer_invoice.save()
        form = PurchaseForm(instance=self._purchase())
        self.assertFalse(form.fields["confirm_after_save"].initial)

    def test_the_checkbox_is_prechecked_when_adding_a_purchase(self):
        # Adding a purchase on behalf of a member signs the
        # confirmation as the responsible by default: the staff may
        # force the validation of a not-yet-confirmed order.
        from types import SimpleNamespace

        from repanier import middleware

        request = RequestFactory().get(
            "/coordi/repanier/purchase/add/",
            {"permanence": self.permanence.id, "customer": self.customer.id},
        )
        request.resolver_match = SimpleNamespace(kwargs={})
        previous = getattr(middleware.threading_local, "repanier_request", None)
        middleware.threading_local.repanier_request = request
        try:
            form = PurchaseForm()
        finally:
            middleware.threading_local.repanier_request = previous
        self.assertTrue(form.fields["confirm_after_save"].initial)

    def test_saving_with_the_checkbox_re_signs_as_admin(self):
        self.customer_invoice.confirm_order()
        self.customer_invoice.save()
        member_seal = self.customer_invoice.order_seal
        self._save(confirm_after_save=True)
        self.customer_invoice.refresh_from_db()
        self.assertTrue(self.customer_invoice.is_order_confirm_send)
        self.assertEqual(
            self.customer_invoice.order_confirmed_by, OrderConfirmedBy.ADMIN
        )
        # The quantity went from 2 to 5: a new seal, a journal entry.
        self.assertNotEqual(self.customer_invoice.order_seal, member_seal)
        entries = OrderConfirmation.objects.filter(
            customer_invoice_id=self.customer_invoice.id
        )
        self.assertEqual(entries.count(), 2)
        self.assertEqual(entries.first().confirmed_by, OrderConfirmedBy.ADMIN)

    def test_saving_without_the_checkbox_cancels_the_confirmation(self):
        self.customer_invoice.confirm_order()
        self.customer_invoice.save()
        seal = self.customer_invoice.order_seal
        confirmed_at = self.customer_invoice.order_confirmed_at
        self._save(confirm_after_save=False)
        self.customer_invoice.refresh_from_db()
        # Same rule as a member modification: the flag is cancelled,
        # the seal and its timestamp stay as the reference of the
        # confirmed floor.
        self.assertFalse(self.customer_invoice.is_order_confirm_send)
        self.assertEqual(self.customer_invoice.order_seal, seal)
        self.assertEqual(self.customer_invoice.order_confirmed_at, confirmed_at)
        # No new journal entry: nothing was re-signed.
        self.assertEqual(
            OrderConfirmation.objects.filter(
                customer_invoice_id=self.customer_invoice.id
            ).count(),
            1,
        )
