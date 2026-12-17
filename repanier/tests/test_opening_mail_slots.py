import datetime
from decimal import Decimal as D
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from repanier.const import EmailDeliveryStatus, EmailNature, SaleStatus
from repanier.email.email_offer import send_open_orders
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

    def test_confirm_page_hides_the_reopening_note_on_first_opening(self):
        # highest_status is still PLANNED: first opening, the sentence
        # about members who already ordered is not shown.
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("repanier-confirm-note", html)
        self.assertNotIn("repanier-confirm-note-reopening", html)

    def test_confirm_page_shows_the_reopening_note_on_reopening(self):
        # Back to PLANNED after an opening: the note is shown again.
        Permanence.objects.filter(id=self.permanence.id).update(
            highest_status=SaleStatus.OPENED
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("repanier-confirm-note-reopening", html)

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

    def test_post_bare_apply_without_mail_choice_is_rejected(self):
        # The "send the mail now" path is gone: a bare "apply" (no
        # mail_choice) must not open the permanence.
        with patch(
            "repanier.admin.permanence_in_preparation.start_background_task"
        ) as start_task:
            response = self.client.post(
                self.url, {"apply": "1", "action": "open_order"}
            )
        self.assertEqual(response.status_code, 302)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.PLANNED)
        self.assertIsNone(self.permanence.opening_mail_slot)
        start_task.assert_not_called()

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
        self.assertIsNotNone(permanence.opened_on)

    def test_open_order_sends_regular_mail_and_stamps_opened_on(self):
        # Even on a reopen (a purchase already exists), the mail is the
        # regular opening mail: the opened_on timestamp filters the members
        # who already ordered.
        permanence = self._planned_permanence(with_purchase=True)
        with patch("repanier.email.email_offer.send_open_order") as send:
            task_order.open_order(permanence.id, send_mail=True)
        send.assert_called_once_with(permanence.id)
        permanence.refresh_from_db()
        self.assertEqual(permanence.status, SaleStatus.OPENED)
        self.assertIsNotNone(permanence.opened_on)

    def test_open_order_first_open_sends_mail_and_stamps_opened_on(self):
        permanence = self._planned_permanence(with_purchase=False)
        with patch("repanier.email.email_offer.send_open_order") as send:
            task_order.open_order(permanence.id, send_mail=True)
        send.assert_called_once_with(permanence.id)
        permanence.refresh_from_db()
        self.assertIsNotNone(permanence.opened_on)


class BatchCommandTest(TestCase):
    def _opened_permanence(self, status=SaleStatus.OPENED, slot=None):
        Configuration.objects.get_or_create(group_name="Test", name="100")
        producer, _ = Producer.objects.get_or_create(short_profile_name="Ferme")
        permanence = Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, 13),
            status=status,
            opening_mail_slot=slot,
        )
        permanence.producers.add(producer)
        return permanence

    def test_batch_sends_due_slot_and_clears_it(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(slot=slot)
        with patch(
            "repanier.email.email_offer.send_open_orders"
        ) as send:
            call_command("send_opening_mail_batch")
        send.assert_called_once_with([permanence.id])
        permanence.refresh_from_db()
        self.assertIsNone(permanence.opening_mail_slot)

    def test_batch_merges_permanences_sharing_the_same_slot(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        p1 = self._opened_permanence(slot=slot)
        p2 = self._opened_permanence(slot=slot)
        with patch(
            "repanier.email.email_offer.send_open_orders"
        ) as send:
            call_command("send_opening_mail_batch")
        # One merged call for the whole slot: one mail per member, not two.
        send.assert_called_once_with([p1.id, p2.id])
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertIsNone(p1.opening_mail_slot)
        self.assertIsNone(p2.opening_mail_slot)

    def test_batch_sends_different_slots_in_separate_calls(self):
        slot1 = timezone.now() - datetime.timedelta(minutes=10)
        slot2 = timezone.now() - datetime.timedelta(minutes=5)
        p1 = self._opened_permanence(slot=slot1)
        p2 = self._opened_permanence(slot=slot2)
        with patch(
            "repanier.email.email_offer.send_open_orders"
        ) as send:
            call_command("send_opening_mail_batch")
        self.assertEqual(send.call_count, 2)
        self.assertEqual(send.call_args_list[0][0][0], [p1.id])
        self.assertEqual(send.call_args_list[1][0][0], [p2.id])

    def test_batch_skips_future_slot(self):
        slot = timezone.now() + datetime.timedelta(hours=2)
        permanence = self._opened_permanence(slot=slot)
        with patch("repanier.email.email_offer.send_open_orders") as send:
            call_command("send_opening_mail_batch")
        send.assert_not_called()
        permanence.refresh_from_db()
        self.assertEqual(permanence.opening_mail_slot, slot)

    def test_batch_closed_before_slot_gets_no_mail(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(status=SaleStatus.CLOSED, slot=slot)
        with patch("repanier.email.email_offer.send_open_orders") as send:
            call_command("send_opening_mail_batch")
        send.assert_not_called()
        permanence.refresh_from_db()
        self.assertIsNone(permanence.opening_mail_slot)

    def test_batch_wait_for_open_is_retried_later(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(status=SaleStatus.WAIT_FOR_OPEN, slot=slot)
        with patch("repanier.email.email_offer.send_open_orders") as send:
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
        with patch("repanier.email.email_offer.send_open_orders") as send:
            call_command("send_opening_mail_batch")
        send.assert_not_called()
        permanence.refresh_from_db()
        self.assertIsNone(permanence.opening_mail_slot)

    def test_batch_send_failure_keeps_slot_for_retry(self):
        slot = timezone.now() - datetime.timedelta(minutes=5)
        permanence = self._opened_permanence(slot=slot)
        with patch(
            "repanier.email.email_offer.send_open_orders",
            side_effect=OSError("smtp down"),
        ):
            call_command("send_opening_mail_batch")
        permanence.refresh_from_db()
        self.assertEqual(permanence.opening_mail_slot, slot)

    def test_now_command_sends_future_slot_immediately(self):
        slot = timezone.now() + datetime.timedelta(hours=2)
        permanence = self._opened_permanence(slot=slot)
        with patch(
            "repanier.email.email_offer.send_open_orders"
        ) as send:
            call_command("send_opening_mails_now")
        send.assert_called_once_with([permanence.id])
        permanence.refresh_from_db()
        self.assertIsNone(permanence.opening_mail_slot)

    def test_now_command_still_skips_closed_and_dedups(self):
        future = timezone.now() + datetime.timedelta(hours=2)
        past = timezone.now() - datetime.timedelta(minutes=5)
        closed = self._opened_permanence(status=SaleStatus.CLOSED, slot=future)
        done = self._opened_permanence(slot=past)
        EmailLog.objects.create(
            permanence=done,
            nature=EmailNature.OPENING,
            recipient_email="m@example.org",
        )
        with patch(
            "repanier.email.email_offer.send_open_orders"
        ) as send:
            call_command("send_opening_mails_now")
        send.assert_not_called()
        closed.refresh_from_db()
        done.refresh_from_db()
        self.assertIsNone(closed.opening_mail_slot)
        self.assertIsNone(done.opening_mail_slot)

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



class SendOpenOrdersTest(TestCase):
    """Integration tests for the merged opening mail (send_open_orders):
    one mail per eligible member, one block per permanence, members with a
    purchase updated after the last opening (opened_on) are excluded."""

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(group_name="Test", name="100")
        cls.producer = Producer.objects.create(short_profile_name="Ferme")
        cls.product = Product.objects.create(
            producer=cls.producer,
            long_name_v2="Produit",
            order_unit="100",
            producer_unit_price=D("2.50"),
            stock=D("99"),
            is_into_offer=True,
        )

    def setUp(self):
        mail.outbox = []

    def _permanence(self, day, opened_on=None):
        permanence = Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, day),
            status=SaleStatus.OPENED,
            opened_on=opened_on,
        )
        permanence.producers.add(self.producer)
        self.product.get_or_create_offer_item(permanence)
        return permanence

    def _customer(self, name, reader=True, may_order=True, represent=False):
        user = User.objects.create_user(
            username="%s@example.org" % name,
            email="%s@example.org" % name,
            password="x",
            date_joined=timezone.now() - datetime.timedelta(days=365),
        )
        user.last_login = timezone.now() - datetime.timedelta(days=365)
        user.save()
        customer = Customer.objects.create(
            user=user,
            short_basket_name=name,
            may_order=may_order,
            represent_this_buyinggroup=represent,
        )
        if reader:
            EmailLog.objects.create(
                customer=customer,
                recipient_email=user.email,
                nature=EmailNature.OPENING,
                status=EmailDeliveryStatus.OPENED,
            )
        return customer

    def _purchase(self, permanence, customer, updated_on=None):
        from repanier.models.invoice import CustomerInvoice

        CustomerInvoice.get_or_create_invoice(
            permanence_id=permanence.id,
            customer_id=customer.id,
            status=SaleStatus.OPENED,
        )
        purchase = Purchase.objects.create(
            permanence=permanence,
            customer=customer,
            producer=self.producer,
            offer_item=self.product.get_or_create_offer_item(permanence),
            quantity_ordered=D("1"),
        )
        if updated_on is not None:
            Purchase.objects.filter(pk=purchase.pk).update(is_updated_on=updated_on)
        return purchase

    def _html(self, message):
        return message.alternatives[0][0]

    def test_opening_mail_goes_only_to_eligible_members(self):
        opened_on = timezone.now() - datetime.timedelta(hours=1)
        permanence = self._permanence(13, opened_on=opened_on)
        reader = self._customer("reader")
        self._customer("ghost", reader=False)  # not a reader: filtered out
        self._customer("noorder", may_order=False)  # may not order
        self._customer("grouprep", represent=True)  # the buying group itself
        purchaser = self._customer("purchaser")
        # Ordered after the last opening: already saw the current offer.
        self._purchase(permanence, purchaser)
        send_open_orders([permanence.id])
        self.assertEqual([m.to[0] for m in mail.outbox], [reader.user.email])
        self.assertEqual(
            EmailLog.objects.filter(
                customer=reader, nature=EmailNature.OPENING, status=EmailDeliveryStatus.SENT
            ).count(),
            1,
        )

    def test_purchase_before_opened_on_still_gets_the_mail(self):
        opened_on = timezone.now() - datetime.timedelta(hours=1)
        permanence = self._permanence(13, opened_on=opened_on)
        old_buyer = self._customer("oldbuyer")
        self._purchase(
            permanence, old_buyer, updated_on=opened_on - datetime.timedelta(minutes=1)
        )
        send_open_orders([permanence.id])
        self.assertEqual([m.to[0] for m in mail.outbox], [old_buyer.user.email])

    def test_opened_on_none_disables_the_purchase_exclusion(self):
        permanence = self._permanence(13, opened_on=None)
        buyer = self._customer("buyer")
        self._purchase(permanence, buyer)
        send_open_orders([permanence.id])
        self.assertEqual([m.to[0] for m in mail.outbox], [buyer.user.email])

    def test_reopening_purchaser_before_opened_on_gets_mail_even_if_not_reader(self):
        # Reopening: opened_on is re-stamped at the new OPENED passage. A
        # member who purchased before that stamp (during the previous cycle)
        # is kept by the purchase gate even if he never read an opening mail.
        opened_on = timezone.now() - datetime.timedelta(minutes=30)
        permanence = self._permanence(13, opened_on=opened_on)
        buyer = self._customer("oldbuyer", reader=False)
        self._purchase(
            permanence, buyer, updated_on=opened_on - datetime.timedelta(minutes=10)
        )
        ghost = self._customer("ghost", reader=False)  # no purchase at all
        send_open_orders([permanence.id])
        self.assertEqual([m.to[0] for m in mail.outbox], [buyer.user.email])
        self.assertNotIn(ghost.user.email, [m.to[0] for m in mail.outbox])

    def test_first_opening_purchaser_after_opened_on_is_excluded_despite_the_gate(self):
        # First opening: a member who already ordered after opened_on is
        # excluded by the purchase-after-opened_on rule; the purchase gate
        # does not rescue him.
        opened_on = timezone.now() - datetime.timedelta(hours=1)
        permanence = self._permanence(13, opened_on=opened_on)
        buyer = self._customer("earlybuyer", reader=False)
        self._purchase(permanence, buyer)  # is_updated_on = now > opened_on
        send_open_orders([permanence.id])
        self.assertEqual([m.to[0] for m in mail.outbox], [])

    def test_two_permanences_are_merged_into_one_mail_per_member(self):
        opened_on = timezone.now() - datetime.timedelta(hours=1)
        p1 = self._permanence(13, opened_on=opened_on)
        p2 = self._permanence(14, opened_on=opened_on)
        reader = self._customer("reader")
        buyer_p2 = self._customer("buyer2")
        self._purchase(p2, buyer_p2)  # ordered on p2 after its opening
        send_open_orders([p1.id, p2.id])
        self.assertEqual(len(mail.outbox), 2)
        # The reader gets a single mail with one block per permanence.
        reader_mails = [m for m in mail.outbox if m.to == [reader.user.email]]
        self.assertEqual(len(reader_mails), 1)
        body = self._html(reader_mails[0])
        self.assertIn(p1.get_order_url(), body)
        self.assertIn(p2.get_order_url(), body)
        # A merged mail gets the plural subject, not the permanence names.
        self.assertNotIn(str(p1), reader_mails[0].subject)
        self.assertNotIn(str(p2), reader_mails[0].subject)
        self.assertIn(
            "Plusieurs paniers viennent d'ouvrir", reader_mails[0].subject
        )
        # The two blocks are separated by a blank line ("\n\n") at the join,
        # visible as an empty line in the plain-text part.
        i1 = body.find(p1.get_order_url())
        i2 = body.find(p2.get_order_url())
        self.assertLess(i1, i2)
        self.assertIn("\n\n", body[i1:i2])
        # One EmailLog OPENING row per (member, permanence).
        self.assertEqual(
            EmailLog.objects.filter(
                customer=reader, nature=EmailNature.OPENING, permanence__isnull=False
            ).count(),
            2,
        )
        # The member who ordered on p2 gets p1 only, in his own single mail:
        # single-permanence subject, not the plural one.
        buyer_mails = [m for m in mail.outbox if m.to == [buyer_p2.user.email]]
        self.assertEqual(len(buyer_mails), 1)
        body = self._html(buyer_mails[0])
        self.assertIn(p1.get_order_url(), body)
        self.assertNotIn(p2.get_order_url(), body)
        self.assertIn(str(p1), buyer_mails[0].subject)
        self.assertNotIn("Plusieurs commandes", buyer_mails[0].subject)
        self.assertEqual(
            EmailLog.objects.filter(
                customer=buyer_p2, nature=EmailNature.OPENING, permanence__isnull=False
            ).count(),
            1,
        )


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
