import datetime
from unittest.mock import patch

from django.test import TestCase

from repanier.const import SaleStatus
from repanier.models.permanence import Permanence
from repanier.task import task_order


class TaskOrderResilienceTest(TestCase):
    def setUp(self):
        self.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.PLANNED,
        )

    def test_open_order_resumes_when_wait_for_open(self):
        self.permanence.status = SaleStatus.WAIT_FOR_OPEN
        self.permanence.save(update_fields=["status"])
        with patch("repanier.email.email_offer.send_open_order") as send_mail:
            task_order.open_order(self.permanence.id, send_mail=True)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.OPENED)
        send_mail.assert_called_once_with(self.permanence.id)

    def test_close_order_resumes_from_wait_for_send_only_sends(self):
        self.permanence.status = SaleStatus.WAIT_FOR_SEND
        self.permanence.save(update_fields=["status"])
        with patch("repanier.task.task_order.send_order") as send_order:
            task_order.close_order(self.permanence.id, everything=True, deliveries_id=(), send_mail=False)
        send_order.assert_called_once()
        args = send_order.call_args.args
        self.assertEqual(args[0].id, self.permanence.id)

    def test_close_order_resumes_from_closed_then_sends(self):
        self.permanence.status = SaleStatus.CLOSED
        self.permanence.save(update_fields=["status"])
        with patch("repanier.task.task_order.send_order") as send_order:
            task_order.close_order(self.permanence.id, everything=True, deliveries_id=(), send_mail=False)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.WAIT_FOR_SEND)
        send_order.assert_called_once()

    def test_close_order_noop_when_already_send(self):
        self.permanence.status = SaleStatus.SEND
        self.permanence.save(update_fields=["status"])
        with patch("repanier.task.task_order.send_order") as send_order:
            task_order.close_order(self.permanence.id, everything=True, deliveries_id=(), send_mail=False)
        send_order.assert_not_called()
