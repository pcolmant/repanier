"""The reservation countdown: the unconfirmed delta (above the
confirmed floor) reserves the stock for one hour after the last
modification, then stops blocking it - reverted to the floor, with the
confirmation restored when the reverted content hashes back to the
kept seal. No scheduled job: the expiry is read-time (stock) and
contact-time (revert).
"""
import datetime
from decimal import Decimal as D

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from repanier.const import OrderConfirmedBy
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.tools import get_expired_reservations
from repanier.tests.test_ajax_views import AjaxFixtureMixin

MUST_CONFIRM = override_settings(REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER=True)


@MUST_CONFIRM
@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class ReservationExpiryTest(AjaxFixtureMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.build_fixture()
        other_user = cls._create_user("other@example.com")
        cls.other_customer = cls._create_customer(other_user, "Other")

    @classmethod
    def _create_user(cls, email):
        from django.contrib.auth.models import User

        return User.objects.create_user(username=email, email=email, password="x")

    @classmethod
    def _create_customer(cls, user, name):
        return Customer.objects.create(
            user=user, short_basket_name=name, may_order=True
        )

    def _order(self, customer, qty):
        from repanier.tools import create_or_update_one_cart_item

        purchase, updated = create_or_update_one_cart_item(
            customer=customer,
            offer_item_id=self.offer_item.id,
            q_order=qty,
            comment="",
        )
        return purchase

    def _invoice(self, customer):
        return CustomerInvoice.objects.get(
            permanence=self.permanence, customer=customer
        )

    @staticmethod
    def _expire(invoice):
        CustomerInvoice.objects.filter(id=invoice.id).update(
            reservation_expires_at=timezone.now() - datetime.timedelta(minutes=1)
        )
        invoice.refresh_from_db()

    def test_a_modification_arms_the_countdown(self):
        self._order(self.customer, D("2"))
        invoice = self._invoice(self.customer)
        invoice.confirm_order()
        invoice.save()
        self.assertIsNone(invoice.reservation_expires_at)
        # The member modifies: the confirmation is cancelled and the
        # countdown is armed for the unconfirmed delta.
        self._order(self.customer, D("5"))
        invoice = self._invoice(self.customer)
        invoice.cancel_confirm_order()
        invoice.save()
        invoice.refresh_from_db()
        self.assertIsNotNone(invoice.reservation_expires_at)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.MEMBER)

    def test_an_expired_delta_reverts_to_the_floor_and_is_restored(self):
        self._order(self.customer, D("2"))
        invoice = self._invoice(self.customer)
        invoice.confirm_order()
        invoice.save()
        confirmed_at = invoice.order_confirmed_at
        seal = invoice.order_seal
        # The member increases to 5, the confirmation is cancelled, and
        # he never confirms again: the countdown runs out.
        self._order(self.customer, D("5"))
        invoice = self._invoice(self.customer)
        invoice.cancel_confirm_order()
        invoice.save()
        self._expire(invoice)
        self.assertTrue(invoice.is_reservation_expired)

        result = invoice.expire_reservation()
        invoice.refresh_from_db()
        self.assertEqual(result, "restored")
        # Back to the confirmed floor...
        purchase = self.customer_invoice.purchase_set.first()
        self.assertEqual(purchase.quantity_ordered, D("2"))
        # ... and byte-for-byte the confirmed order: the confirmation
        # is restored with its original timestamp.
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertEqual(invoice.order_seal, seal)
        self.assertEqual(invoice.order_confirmed_at, confirmed_at)
        self.assertIsNone(invoice.reservation_expires_at)

    def test_a_never_confirmed_order_is_cancelled_when_expired(self):
        self._order(self.customer, D("3"))
        invoice = self._invoice(self.customer)
        self._expire(invoice)
        self.assertTrue(invoice.is_reservation_expired)
        result = invoice.expire_reservation()
        invoice.refresh_from_db()
        self.assertEqual(result, "reverted")
        purchase = self.customer_invoice.purchase_set.first()
        self.assertEqual(purchase.quantity_ordered, D("0"))
        self.assertFalse(invoice.is_order_confirm_send)
        self.assertIsNone(invoice.reservation_expires_at)

    def test_an_expired_delta_with_a_changed_context_stays_unconfirmed(self):
        self._order(self.customer, D("2"))
        invoice = self._invoice(self.customer)
        invoice.confirm_order()
        invoice.save()
        # The member increases and the price context changes too: the
        # reverted content cannot hash back to the seal.
        self._order(self.customer, D("5"))
        invoice = self._invoice(self.customer)
        invoice.cancel_confirm_order()
        invoice.price_list_multiplier = D("1.5")
        invoice.save()
        self._expire(invoice)
        result = invoice.expire_reservation()
        invoice.refresh_from_db()
        self.assertEqual(result, "reverted")
        self.assertFalse(invoice.is_order_confirm_send)
        purchase = self.customer_invoice.purchase_set.first()
        self.assertEqual(purchase.quantity_ordered, D("2"))

    def test_the_stock_of_expired_reservations_is_free_for_the_others(self):
        # The offer item holds 3 pieces; the member reserves them all
        # without confirming.
        self.offer_item.product.stock = D("3")
        self.offer_item.product.save()
        self._order(self.customer, D("3"))
        invoice = self._invoice(self.customer)
        self.assertFalse(invoice.is_reservation_expired)
        self.assertEqual(
            get_expired_reservations(self.permanence.id).get(self.offer_item.id),
            None,
        )
        # The countdown runs out: the delta expires and frees the stock.
        self._expire(invoice)
        self.assertEqual(
            get_expired_reservations(self.permanence.id).get(self.offer_item.id),
            D("3"),
        )
        # The other member can order the full stock: the expired
        # reservation no longer blocks it.
        self._order(self.other_customer, D("3"))

    def test_the_extension_is_offered_only_within_the_last_ten_minutes(self):
        self._order(self.customer, D("3"))
        invoice = self._invoice(self.customer)
        # One hour ahead: too early.
        self.assertFalse(invoice.may_extend_reservation)
        CustomerInvoice.objects.filter(id=invoice.id).update(
            reservation_expires_at=timezone.now() + datetime.timedelta(minutes=9)
        )
        invoice.refresh_from_db()
        self.assertTrue(invoice.may_extend_reservation)
        # The countdown ran out: too late.
        self._expire(invoice)
        self.assertFalse(invoice.may_extend_reservation)

    def test_the_extension_shifts_the_deadline_once(self):
        self._order(self.customer, D("3"))
        invoice = self._invoice(self.customer)
        CustomerInvoice.objects.filter(id=invoice.id).update(
            reservation_expires_at=timezone.now() + datetime.timedelta(minutes=5)
        )
        invoice.refresh_from_db()
        deadline = invoice.reservation_expires_at
        self.assertTrue(invoice.may_extend_reservation)

        self.client.login(username="client@example.com", password="x")
        response = self.client.get(
            reverse("repanier:reservation_extend_ajax"),
            {"pe": self.permanence.id},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        invoice.refresh_from_db()
        self.assertEqual(
            invoice.reservation_expires_at, deadline + datetime.timedelta(hours=1)
        )
        self.assertIsNotNone(invoice.reservation_extended_at)
        # Once used: never again, even through a new call.
        self.assertFalse(invoice.may_extend_reservation)
        extended_deadline = invoice.reservation_expires_at
        self.client.get(
            reverse("repanier:reservation_extend_ajax"),
            {"pe": self.permanence.id},
            follow=True,
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.reservation_expires_at, extended_deadline)

    def test_the_extension_is_refused_too_early(self):
        self._order(self.customer, D("3"))
        invoice = self._invoice(self.customer)
        deadline = invoice.reservation_expires_at
        self.client.login(username="client@example.com", password="x")
        self.client.get(
            reverse("repanier:reservation_extend_ajax"),
            {"pe": self.permanence.id},
            follow=True,
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.reservation_expires_at, deadline)
        self.assertIsNone(invoice.reservation_extended_at)

    def test_closing_reverts_the_unconfirmed_delta_to_the_floor(self):
        from repanier.task import task_order

        self._order(self.customer, D("2"))
        invoice = self._invoice(self.customer)
        invoice.confirm_order()
        invoice.save()
        self._order(self.customer, D("5"))
        invoice = self._invoice(self.customer)
        invoice.cancel_confirm_order()
        invoice.save()
        task_order.close_order(
            self.permanence.id,
            everything=True,
            deliveries_id=(),
            send_mail=False,
        )
        purchase = self.customer_invoice.purchase_set.first()
        purchase.refresh_from_db()
        self.assertEqual(purchase.quantity_ordered, D("2"))
        self.assertEqual(purchase.quantity_confirmed, D("2"))
