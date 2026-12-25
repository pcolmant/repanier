"""The confirmation lifecycle matrix: for every configuration (base
order, reopen, child of a split payment chain, admin paths, merge),
the impact on the order taking (floor, seal, stock reservation) and on
the invoicing (what the producers are asked, what the customers are
charged).

Matrix:

| # | Configuration                     | Order taking                          | Invoicing                        |
|---|-----------------------------------|---------------------------------------|----------------------------------|
| 1 | confirmed, modified up            | flag off, floor+seal kept, countdown  | floor billed at the closing      |
| 2 | confirmed, modified down          | refused, the floor is kept            | floor billed                     |
| 3 | confirmed at the closing          | order survives the closing            | quantity_ordered -> invoiced     |
| 4 | never confirmed at the closing    | order cancelled                       | nothing billed                   |
| 5 | reopened, content unchanged       | confirmation kept as is               | same as before                   |
| 6 | reopened, admin modified          | re-signed by the admin                | adjusted quantities billed       |
| 7 | child of a split (invoice time)   | own seal, inherited timestamp         | child billed separately          |
| 8 | child reopened                    | parent link broken, independent       | re-invoiced on its own           |
| 9 | admin forces a confirmation       | floor set, journal entry admin        | order survives the closing       |
|10 | rule of 3 at SEND                 | re-signed on the invoiced quantities  | adjusted quantities billed       |
|11 | merge of confirmed orders         | target re-signed                      | cumulated quantities billed      |
"""
import datetime
from decimal import Decimal as D

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from repanier.const import OrderConfirmedBy, SaleStatus
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.order_confirmation import OrderConfirmation
from repanier.models.permanence import Permanence
from repanier.models.purchase import PurchaseWoReceiver
from repanier.task import task_order
from repanier.tools import create_or_update_one_cart_item
from repanier.tests.test_ajax_views import AjaxFixtureMixin
from repanier.tests.test_producer_payment_chain import ProducerChainFixtureMixin

MUST_CONFIRM = override_settings(REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER=True)


def order(customer, offer_item, qty):
    return create_or_update_one_cart_item(
        customer=customer, offer_item_id=offer_item.id, q_order=qty, comment=""
    )


@MUST_CONFIRM
@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class OrderTakingMatrixTest(AjaxFixtureMixin, TestCase):
    """Rows 1 to 5 of the matrix: the order taking and the closing."""

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
            customer_must_confirm_order=True,
        )
        cls.build_fixture()

    def _invoice(self):
        return CustomerInvoice.objects.get(id=self.customer_invoice.id)

    def _confirm(self, invoice, actor=OrderConfirmedBy.MEMBER):
        invoice.confirm_order(actor=actor)
        invoice.save()
        invoice.refresh_from_db()
        return invoice

    def test_1_confirmed_then_modified_up_keeps_the_floor_and_the_seal(self):
        order(self.customer, self.offer_item, D("2"))
        invoice = self._confirm(self._invoice())
        seal = invoice.order_seal
        confirmed_at = invoice.order_confirmed_at
        # The member adds two more pieces, the confirmation is lost...
        order(self.customer, self.offer_item, D("4"))
        invoice.cancel_confirm_order()
        invoice.save()
        invoice.refresh_from_db()
        self.assertFalse(invoice.is_order_confirm_send)
        # ... but the confirmed floor keeps reserving its stock and the
        # seal stays as the reference of what was confirmed.
        purchase = PurchaseWoReceiver.objects.get(customer_invoice_id=invoice.id)
        self.assertEqual(purchase.quantity_ordered, D("4"))
        self.assertEqual(purchase.quantity_confirmed, D("2"))
        self.assertEqual(invoice.order_seal, seal)
        self.assertEqual(invoice.order_confirmed_at, confirmed_at)

    def test_2_confirmed_then_modified_down_is_refused(self):
        order(self.customer, self.offer_item, D("2"))
        invoice = self._confirm(self._invoice())
        # Below the confirmed floor: silently refused.
        order(self.customer, self.offer_item, D("1"))
        purchase = PurchaseWoReceiver.objects.get(customer_invoice_id=invoice.id)
        self.assertEqual(purchase.quantity_ordered, D("2"))

    def test_3_closing_keeps_the_confirmed_order_and_bills_the_floor(self):
        order(self.customer, self.offer_item, D("2"))
        invoice = self._confirm(self._invoice())
        # The member adds two more pieces and never confirms them.
        order(self.customer, self.offer_item, D("4"))
        invoice.cancel_confirm_order()
        invoice.save()
        task_order.close_order(
            self.permanence.id, everything=True, deliveries_id=(), send_mail=False
        )
        self.permanence.refresh_from_db()
        invoice.refresh_from_db()
        purchase = PurchaseWoReceiver.objects.get(customer_invoice_id=invoice.id)
        # The unconfirmed delta dies, the confirmed floor survives and
        # goes to the producer: the invoice is for 2, not 4.
        self.assertEqual(purchase.quantity_ordered, D("2"))
        self.assertEqual(purchase.quantity_confirmed, D("2"))
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertEqual(invoice.status, SaleStatus.SEND)
        # At SEND the seal is still there, and the member may still
        # download the confirmed order.
        self.assertTrue(invoice.order_seal)
        self.assertTrue(invoice.may_download_order_confirmation)

    def test_4_closing_cancels_the_never_confirmed_order(self):
        order(self.customer, self.offer_item, D("3"))
        invoice = self._invoice()
        task_order.close_order(
            self.permanence.id, everything=True, deliveries_id=(), send_mail=False
        )
        invoice.refresh_from_db()
        purchase = PurchaseWoReceiver.objects.get(customer_invoice_id=invoice.id)
        self.assertEqual(purchase.quantity_ordered, D("0"))
        self.assertFalse(invoice.is_order_confirm_send)

    def test_5_after_the_closing_the_seal_survives_the_invoicing(self):
        order(self.customer, self.offer_item, D("2"))
        invoice = self._confirm(self._invoice())
        seal = invoice.order_seal
        task_order.close_order(
            self.permanence.id, everything=True, deliveries_id=(), send_mail=False
        )
        self.permanence.refresh_from_db()
        invoice.refresh_from_db()
        invoice.status = SaleStatus.INVOICED
        invoice.save(update_fields=["status"])
        invoice.refresh_from_db()
        # Booked: the download closes (the document would drift from
        # the seal) but the seal itself is kept as the proof.
        self.assertEqual(invoice.order_seal, seal)
        self.assertFalse(invoice.may_download_order_confirmation)


@MUST_CONFIRM
@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class AdminForceMatrixTest(AjaxFixtureMixin, TestCase):
    """Rows 6, 9 and 10: the admin paths and their invoicing impact."""

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
            customer_must_confirm_order=True,
        )
        cls.build_fixture()

    def _invoice(self):
        return CustomerInvoice.objects.get(id=self.customer_invoice.id)

    def test_9_admin_forces_the_validation_of_an_unconfirmed_order(self):
        order(self.customer, self.offer_item, D("3"))
        invoice = self._invoice()
        self.assertFalse(invoice.is_order_confirm_send)
        # The staff forces the validation: the floor is set, the
        # journal keeps the trace, the order survives the closing.
        invoice.confirm_order(actor=OrderConfirmedBy.ADMIN)
        invoice.save()
        invoice.refresh_from_db()
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.ADMIN)
        purchase = PurchaseWoReceiver.objects.get(customer_invoice_id=invoice.id)
        self.assertEqual(purchase.quantity_confirmed, D("3"))
        task_order.close_order(
            self.permanence.id, everything=True, deliveries_id=(), send_mail=False
        )
        invoice.refresh_from_db()
        self.assertTrue(invoice.is_order_confirm_send)

    def test_10_rule_of_3_re_signs_on_the_invoiced_quantities(self):
        order(self.customer, self.offer_item, D("2"))
        invoice = self._invoice()
        invoice.confirm_order()
        invoice.save()
        member_seal = invoice.order_seal
        task_order.close_order(
            self.permanence.id, everything=True, deliveries_id=(), send_mail=False
        )
        # The rule of 3 adjusts the invoiced quantity (2 -> 1.5) at the
        # SEND status, outside of the order screens.
        PurchaseWoReceiver.objects.filter(customer_invoice_id=invoice.id).update(
            quantity_invoiced=D("1.5")
        )
        re_signed = CustomerInvoice.re_sign_confirmations([invoice.id])
        self.assertEqual(re_signed, 1)
        invoice.refresh_from_db()
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertNotEqual(invoice.order_seal, member_seal)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.ADMIN)
        # The sealed snapshot now carries the adjusted quantity: the
        # downloadable confirmation matches what will be invoiced.
        entries = OrderConfirmation.objects.filter(customer_invoice_id=invoice.id)
        self.assertEqual(entries.count(), 2)
        self.assertEqual(entries.first().snapshot["lines"][0]["quantity"], "1.5000")

    def test_6_reopen_re_signs_what_the_admin_modified_at_the_closing(self):
        order(self.customer, self.offer_item, D("2"))
        invoice = self._invoice()
        invoice.confirm_order()
        invoice.save()
        task_order.close_order(
            self.permanence.id, everything=True, deliveries_id=(), send_mail=False
        )
        # The admin adjusts the invoiced quantity while the permanence
        # is at SEND (admin path: the confirmation is re-signed, not
        # cancelled), then the permanence is reopened.
        PurchaseWoReceiver.objects.filter(customer_invoice_id=invoice.id).update(
            quantity_invoiced=D("5")
        )
        invoice = self._invoice()
        invoice.confirm_order(actor=OrderConfirmedBy.ADMIN)
        invoice.save()
        admin_seal = invoice.order_seal
        CustomerInvoice.re_sign_all_confirmations(self.permanence.id)
        invoice.refresh_from_db()
        # The reopen finds the content already sealed by the admin:
        # the confirmation is kept, the seal is untouched.
        self.assertTrue(invoice.is_order_confirm_send)
        self.assertEqual(invoice.order_seal, admin_seal)
        self.assertEqual(invoice.order_confirmed_by, OrderConfirmedBy.ADMIN)


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class SplitChildConfirmationTest(ProducerChainFixtureMixin, TestCase):
    """Rows 7 and 8: the child of a split payment chain.

    Same fixture as the payment chain tests, but Alice CONFIRMS her
    order before the closing: the confirmed order is split at the
    invoicing time between the parent (producer A, paid) and the child
    (producer B, not paid yet).
    """

    pay_b_at_child = False

    @classmethod
    def open_and_close(cls, product_a, quantity_a, product_b, quantity_b):
        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(), status=SaleStatus.PLANNED
        )
        permanence.producers.add(product_a.producer, product_b.producer)
        task_order.open_order(permanence.id, send_mail=False)
        CustomerInvoice.get_or_create_invoice(
            permanence_id=permanence.id,
            customer_id=cls.alice.id,
            status=SaleStatus.OPENED,
        )
        for product, quantity in (
            (product_a, quantity_a),
            (product_b, quantity_b),
        ):
            offer_item = product.offeritem_set.get(permanence=permanence)
            purchase, updated = create_or_update_one_cart_item(
                customer=cls.alice,
                offer_item_id=offer_item.id,
                q_order=quantity,
                comment="",
            )
            assert updated and purchase is not None
        customer_invoice = CustomerInvoice.objects.get(
            permanence=permanence, customer=cls.alice
        )
        customer_invoice.confirm_order()
        customer_invoice.save()
        task_order.close_order(
            permanence.id, everything=True, deliveries_id=(), send_mail=False
        )
        permanence.refresh_from_db()
        assert permanence.status == SaleStatus.SEND
        return permanence

    def test_7_the_child_invoice_carries_a_seal_of_its_content(self):
        parent_invoice = CustomerInvoice.objects.get(
            permanence=self.parent, customer=self.alice
        )
        child = Permanence.objects.get(master_permanence_id=self.parent.id)
        child_invoice = CustomerInvoice.objects.get(
            permanence=child, customer=self.alice
        )
        # The parent keeps its confirmation...
        self.assertTrue(parent_invoice.is_order_confirm_send)
        self.assertTrue(parent_invoice.order_seal)
        # ... and the child carries its own seal, with the timestamp
        # and the author inherited from the confirmation, and a journal
        # entry describing only its own content (producer B's line).
        self.assertTrue(child_invoice.is_order_confirm_send)
        self.assertTrue(child_invoice.order_seal)
        self.assertEqual(
            child_invoice.order_confirmed_at, parent_invoice.order_confirmed_at
        )
        self.assertEqual(
            child_invoice.order_confirmed_by, parent_invoice.order_confirmed_by
        )
        entries = OrderConfirmation.objects.filter(
            customer_invoice_id=child_invoice.id
        )
        self.assertEqual(entries.count(), 1)
        child_lines = entries.first().snapshot["lines"]
        self.assertEqual(len(child_lines), 1)
        self.assertEqual(child_lines[0]["long_name"], "Bananes")
        self.assertEqual(
            child_invoice.order_seal, entries.first().seal
        )

    def test_8_reopening_the_child_breaks_the_parent_link(self):
        child = Permanence.objects.get(master_permanence_id=self.parent.id)
        self.assertEqual(child.master_permanence_id, self.parent.id)
        user = User.objects.create_superuser(
            username="staff-split@example.com",
            email="staff-split@example.com",
            password="x",
        )
        self.client.force_login(user)
        url = reverse("admin:permanence-reopen-to-scheduled", args=[child.id])
        response = self.client.post(
            url, {"apply": "1", "action": "reopen_to_scheduled"}, follow=True, secure=True
        )
        child.refresh_from_db()
        self.assertEqual(child.status, SaleStatus.PLANNED)
        # The child is now an independent offer: it matches the
        # member-menu filter (master_permanence__isnull=True) and the
        # merge guards no longer block it for being a child.
        self.assertIsNone(child.master_permanence)
        self.assertTrue(
            Permanence.objects.filter(master_permanence__isnull=True, id=child.id).exists()
        )
        # The confirmed order of the child keeps its confirmation.
        child_invoice = CustomerInvoice.objects.get(
            permanence=child, customer=self.alice
        )
        self.assertTrue(child_invoice.is_order_confirm_send)
        self.assertIn(response.status_code, (200, 302))
