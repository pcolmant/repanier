import datetime
from decimal import Decimal as D
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from repanier.const import EmailNature, SaleStatus
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.emaillog import EmailLog
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import Purchase
from repanier.opening_slots import is_valid_slot, next_slot_occurrences, parse_slot
from repanier.task import task_order


def at(hour, minute=0):
    """A fixed 'now' (a Monday) in the site timezone (Europe/Brussels)."""
    tz = timezone.get_current_timezone()
    return timezone.make_aware(datetime.datetime(2026, 12, 7, hour, minute), tz)


class SlotComputationTest(TestCase):
    def test_slots_sorted_by_next_real_occurrence(self):
        # 6h -> 8h today, then 17h today
        now = at(6)
        slots = next_slot_occurrences(now)
        self.assertEqual([s.hour for s in slots], [8, 17])
        self.assertTrue(all(s.date() == now.date() for s in slots))
        # 10h -> 17h today, then 8h tomorrow
        now = at(10)
        slots = next_slot_occurrences(now)
        self.assertEqual(
            [(s.hour, s.date() == now.date()) for s in slots], [(17, True), (8, False)]
        )
        # 19h -> 8h tomorrow, then 17h tomorrow
        now = at(19)
        slots = next_slot_occurrences(now)
        self.assertEqual([s.hour for s in slots], [8, 17])
        self.assertTrue(all(s.date() != now.date() for s in slots))

    def test_parse_and_validate_slot(self):
        now = at(10)
        slots = next_slot_occurrences(now)
        iso = slots[0].astimezone(datetime.timezone.utc).isoformat()
        self.assertTrue(is_valid_slot(parse_slot(iso), now))
        self.assertFalse(
            is_valid_slot(parse_slot("2030-01-01T00:00:00+00:00"), now)
        )
        self.assertIsNone(parse_slot("garbage"))
        self.assertIsNone(parse_slot(""))
        self.assertFalse(is_valid_slot(None, now))


from django.test import override_settings


@override_settings(SECURE_SSL_REDIRECT=False)
class OpenOrderSlotViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(group_name="Test", name="100")
        cls.admin = User.objects.create_superuser(
            username="admin@example.com", email="admin@example.com", password="x"
        )
        user = User.objects.create_user(
            username="m@example.org", email="m@example.org", password="x"
        )
        Customer.objects.create(
            user=user, short_basket_name="Membre", may_order=True
        )
        cls.producer = Producer.objects.create(short_profile_name="Ferme")
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 13), status=SaleStatus.PLANNED
        )
        cls.permanence.producers.add(cls.producer)
        cls.url = reverse(
            "admin:permanence-open-order", args=[cls.permanence.id]
        )

    def setUp(self):
        self.client.force_login(self.admin)
        # force_login triggers the "login notification" mail: ignore it
        mail.outbox = []

    def test_confirm_page_shows_radio_choice_plus_two_action_buttons(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        # One primary action button + cancel
        self.assertIn('name="apply"', html)
        self.assertIn('name="cancel"', html)
        # Three mutually exclusive radios on the same name "mail_choice"
        self.assertEqual(html.count('type="radio" name="mail_choice"'), 3)
        # The two slot radios appear in the order of next_slot_occurrences()
        slots = next_slot_occurrences()
        iso_values = [s.astimezone(datetime.timezone.utc).isoformat() for s in slots]
        positions = [html.find('value="%s"' % v) for v in iso_values]
        self.assertTrue(all(p >= 0 for p in positions))
        self.assertEqual(positions, sorted(positions))
        # "without mail" radio comes first and is the default checked one
        wo_pos = html.find('value="wo-mail"')
        self.assertLess(wo_pos, positions[0])
        self.assertIn('value="wo-mail" checked', html)

    def test_post_apply_with_slot_choice_persists_slot_and_does_not_send(self):
        slot = next_slot_occurrences()[0]
        iso = slot.astimezone(datetime.timezone.utc).isoformat()
        with patch(
            "repanier.admin.permanence_in_preparation.start_background_task"
        ) as start_task:
            response = self.client.post(
                self.url, {"apply": "1", "mail_choice": iso, "action": "open_order"}
            )
        self.assertEqual(response.status_code, 302)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.WAIT_FOR_OPEN)
        self.assertEqual(self.permanence.opening_mail_slot, slot)
        self.assertFalse(self.permanence.opening_mail_to_purchasers_only)
        # The thread is started with the slot, and no mail is sent now
        self.assertEqual(start_task.call_args[0][2:], (self.permanence.id, True, slot))
        self.assertEqual(len(mail.outbox), 0)

    def test_post_apply_with_invalid_slot_choice_is_rejected(self):
        with patch(
            "repanier.admin.permanence_in_preparation.start_background_task"
        ) as start_task:
            response = self.client.post(
                self.url,
                {
                    "apply": "1",
                    "mail_choice": "2030-01-01T00:00:00+00:00",
                    "action": "open_order",
                },
            )
        self.assertEqual(response.status_code, 302)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.PLANNED)
        self.assertIsNone(self.permanence.opening_mail_slot)
        start_task.assert_not_called()

    def test_post_apply_with_wo_mail_choice_opens_without_slot(self):
        with patch(
            "repanier.admin.permanence_in_preparation.start_background_task"
        ) as start_task:
            response = self.client.post(
                self.url, {"apply": "1", "mail_choice": "wo-mail"}
            )
        self.assertEqual(response.status_code, 302)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.WAIT_FOR_OPEN)
        self.assertIsNone(self.permanence.opening_mail_slot)
        self.assertEqual(
            start_task.call_args[0][2:], (self.permanence.id, False, None)
        )

    def test_legacy_button_names_are_still_accepted(self):
        slot = next_slot_occurrences()[0]
        iso = slot.astimezone(datetime.timezone.utc).isoformat()
        with patch(
            "repanier.admin.permanence_in_preparation.start_background_task"
        ) as start_task:
            response = self.client.post(
                self.url, {"apply-slot": iso, "action": "open_order"}
            )
        self.assertEqual(response.status_code, 302)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.opening_mail_slot, slot)
        self.assertEqual(start_task.call_args[0][2:], (self.permanence.id, True, slot))


class TaskOrderSlotTest(TestCase):
    def _planned_permanence(self, with_purchase=False):
        Configuration.objects.create(group_name="Test", name="100")
        producer = Producer.objects.create(short_profile_name="Ferme")
        permanence = Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 13), status=SaleStatus.PLANNED
        )
        permanence.producers.add(producer)
        product = Product.objects.create(
            producer=producer,
            long_name_v2="Produit",
            order_unit="100",
            producer_unit_price=D("2.50"),
            stock=D("99"),
            is_into_offer=True,
        )
        if with_purchase:
            user = User.objects.create_user(
                username="c@example.org", email="c@example.org", password="x"
            )
            customer = Customer.objects.create(
                user=user, short_basket_name="Client", may_order=True
            )
            from repanier.models.invoice import CustomerInvoice

            CustomerInvoice.get_or_create_invoice(
                permanence_id=permanence.id,
                customer_id=customer.id,
                status=SaleStatus.PLANNED,
            )
            offer_item = product.get_or_create_offer_item(permanence)
            Purchase.objects.create(
                permanence=permanence,
                customer=customer,
                producer=producer,
                offer_item=offer_item,
                quantity_ordered=D("1"),
            )
        return permanence

    def test_open_order_with_slot_does_not_send_mail(self):
        permanence = self._planned_permanence()
        slot = next_slot_occurrences()[0]
        with patch("repanier.email.email_offer.send_open_order") as send:
            task_order.open_order(permanence.id, send_mail=True, mail_slot=slot)
        send.assert_not_called()
        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.OPENED)

    def test_open_order_reopen_targets_purchasers_only(self):
        permanence = self._planned_permanence(with_purchase=True)
        with patch("repanier.email.email_offer.send_open_order") as send:
            task_order.open_order(permanence.id, send_mail=True)
        send.assert_called_once_with(permanence.id, only_purchasers=True)

    def test_open_order_first_open_not_purchasers_only(self):
        permanence = self._planned_permanence(with_purchase=False)
        with patch("repanier.email.email_offer.send_open_order") as send:
            task_order.open_order(permanence.id, send_mail=True)
        send.assert_called_once_with(permanence.id, only_purchasers=False)


class BatchCommandTest(TestCase):
    def _opened_permanence(self, status=SaleStatus.OPENED, slot=None, purchasers=False):
        Configuration.objects.create(group_name="Test", name="100")
        producer = Producer.objects.create(short_profile_name="Ferme")
        permanence = Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 13),
            status=status,
            opening_mail_slot=slot,
            opening_mail_to_purchasers_only=purchasers,
        )
        permanence.producers.add(producer)
        return permanence

    def test_batch_sends_due_slot_and_clears_it(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(slot=slot, purchasers=True)
        with patch(
            "repanier.email.email_offer.send_open_order"
        ) as send:
            call_command("send_opening_mail_batch")
        send.assert_called_once_with(permanence.id, only_purchasers=True)
        permanence.refresh_from_db()
        self.assertIsNone(permanence.opening_mail_slot)

    def test_batch_skips_future_slot(self):
        slot = timezone.now() + datetime.timedelta(hours=2)
        permanence = self._opened_permanence(slot=slot)
        with patch("repanier.email.email_offer.send_open_order") as send:
            call_command("send_opening_mail_batch")
        send.assert_not_called()
        permanence.refresh_from_db()
        self.assertEqual(permanence.opening_mail_slot, slot)

    def test_batch_closed_before_slot_gets_no_mail(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(status=SaleStatus.CLOSED, slot=slot)
        with patch("repanier.email.email_offer.send_open_order") as send:
            call_command("send_opening_mail_batch")
        send.assert_not_called()
        permanence.refresh_from_db()
        self.assertIsNone(permanence.opening_mail_slot)

    def test_batch_wait_for_open_is_retried_later(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(status=SaleStatus.WAIT_FOR_OPEN, slot=slot)
        with patch("repanier.email.email_offer.send_open_order") as send:
            call_command("send_opening_mail_batch")
        send.assert_not_called()
        permanence.refresh_from_db()
        self.assertEqual(permanence.opening_mail_slot, slot)

    def test_batch_never_sends_twice_emaillog_dedup(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(slot=slot)
        EmailLog.objects.create(
            permanence=permanence,
            nature=EmailNature.OPENING,
            recipient_email="m@example.org",
        )
        with patch("repanier.email.email_offer.send_open_order") as send:
            call_command("send_opening_mail_batch")
        send.assert_not_called()
        permanence.refresh_from_db()
        self.assertIsNone(permanence.opening_mail_slot)

    def test_batch_send_failure_keeps_slot_for_retry(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(slot=slot)
        with patch(
            "repanier.email.email_offer.send_open_order",
            side_effect=OSError("smtp down"),
        ):
            call_command("send_opening_mail_batch")
        permanence.refresh_from_db()
        self.assertEqual(permanence.opening_mail_slot, slot)

    def test_recover_stuck_requeues_stuck_wait_for_open(self):
        old = timezone.now() - datetime.timedelta(minutes=30)
        permanence = self._opened_permanence(status=SaleStatus.WAIT_FOR_OPEN)
        Permanence.objects.filter(id=permanence.id).update(is_updated_on=old)
        with patch(
            "repanier.admin.background.start_background_task"
        ) as start_task:
            call_command("send_opening_mail_batch", "--recover-stuck")
        self.assertEqual(start_task.call_count, 1)
        args = start_task.call_args[0]
        self.assertEqual(args[1].__name__, "open_order")
        self.assertEqual(args[2], permanence.id)



class SingleLogoAttachmentTest(TestCase):
    """Regression: the repanier logo must be attached once per sent mail,
    not once per recipient (send_email loops on the same message object)."""

    def test_logo_attached_once_for_many_recipients(self):
        from repanier.email.email import REPANIER_LOGO_CID, RepanierEmail

        recipients = []
        for i in range(3):
            user = User.objects.create_user(
                username=f"reader{i}", email=f"reader{i}@example.com"
            )
            Customer.objects.create(
                user=user, short_basket_name=f"reader{i}", may_order=True
            )
            recipients.append(user.email)

        email = RepanierEmail(
            subject="Opening",
            html_body="<p>Les commandes sont ouvertes</p>",
            to=recipients,
            show_customer_may_unsubscribe=True,
        )
        sent = email.send_email()
        self.assertEqual(sent, set(recipients))
        self.assertEqual(len(mail.outbox), 3)
        for message in mail.outbox:
            logos = [
                a
                for a in message.attachments
                if a.get("Content-ID") == f"<{REPANIER_LOGO_CID}>"
            ]
            self.assertEqual(
                len(logos), 1, f"expected exactly one logo attachment, got {len(logos)}"
            )
