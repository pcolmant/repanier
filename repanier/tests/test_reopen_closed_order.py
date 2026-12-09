import datetime
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from repanier.const import SaleStatus
from repanier.models.invoice import CustomerInvoice, ProducerInvoice
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer


class ReopenClosedOrderCommandTest(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        from django.core.cache import cache
        from repanier.models.customer import Customer

        cache.clear()
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        user = User.objects.create_user(username="c@example.com", password="x")
        customer = Customer.objects.create(
            user=user, short_basket_name="Client", may_order=True
        )
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
            automatic_closing_date=datetime.date.today(),
            reminder_sent_at=timezone.now(),
        )
        self.permanence.producers.add(self.producer)
        CustomerInvoice.objects.create(
            permanence=self.permanence,
            customer=customer,
            customer_charged=customer,
            status=SaleStatus.SEND,
            is_order_confirm_send=True,
        )
        ProducerInvoice.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            status=SaleStatus.SEND,
        )

    def test_dry_run_does_not_change_status(self):
        out = StringIO()
        call_command("reopen_closed_order", str(self.permanence.id), "--dry-run", stdout=out)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.SEND)

    def test_reopen_clears_automatic_closing_by_default(self):
        out = StringIO()
        call_command("reopen_closed_order", str(self.permanence.id), stdout=out)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.OPENED)
        self.assertIsNone(self.permanence.automatic_closing_date)
        self.assertIsNone(self.permanence.reminder_sent_at)
        self.assertTrue(
            CustomerInvoice.objects.filter(
                permanence_id=self.permanence.id, status=SaleStatus.OPENED
            ).exists()
        )
        self.assertTrue(
            ProducerInvoice.objects.filter(
                permanence_id=self.permanence.id, status=SaleStatus.OPENED
            ).exists()
        )

    def test_reopen_keeps_member_confirmations(self):
        out = StringIO()
        call_command("reopen_closed_order", str(self.permanence.id), stdout=out)
        self.assertIn("confirmations re-signed: 1", out.getvalue())
        # The confirmed orders keep their confirmation.
        self.assertTrue(
            CustomerInvoice.objects.filter(
                permanence_id=self.permanence.id, is_order_confirm_send=True
            ).exists()
        )

    def test_reopen_can_set_automatic_closing_date(self):
        out = StringIO()
        call_command(
            "reopen_closed_order",
            str(self.permanence.id),
            "--automatic-closing",
            "2026-12-05 18:00",
            stdout=out,
        )
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.OPENED)
        self.assertEqual(
            self.permanence.automatic_closing_date,
            datetime.date(2026, 12, 5),
        )