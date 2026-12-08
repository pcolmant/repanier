import datetime
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from repanier.const import EmailDeliveryStatus, EmailNature, SaleStatus
from repanier.email.email_offer import _filter_reader_customers
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.emaillog import EmailLog
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import Purchase


class OpeningMailReaderFilterTest(TestCase):
    def setUp(self):
        self.config = SimpleNamespace(opening_mail_reader_window_days=180)

    def make_customer(self, name, email, last_login=None, date_joined=None):
        user = User.objects.create_user(
            username=name,
            email=email,
            date_joined=date_joined or (timezone.now() - timedelta(days=365)),
        )
        if last_login is not None:
            user.last_login = last_login
            user.save()
        return Customer.objects.create(
            user=user, short_basket_name=name, may_order=True
        )

    def make_open(self, customer, days_ago, nature=EmailNature.OPENING):
        log = EmailLog.objects.create(
            customer=customer,
            recipient_email=customer.user.email,
            nature=nature,
            status=EmailDeliveryStatus.OPENED,
        )
        EmailLog.objects.filter(pk=log.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago)
        )

    def test_config_field_defaults(self):
        self.assertTrue(
            Configuration._meta.get_field("opening_mail_only_to_readers").default
        )
        self.assertEqual(
            Configuration._meta.get_field("opening_mail_reader_window_days").default,
            180,
        )

    def test_reader_with_recent_open_is_kept(self):
        customer = self.make_customer("reader", "reader@example.org")
        self.make_open(customer, days_ago=30)
        self.assertEqual(
            _filter_reader_customers([customer], {}, self.config), [customer]
        )

    def test_open_outside_window_is_excluded(self):
        customer = self.make_customer("old", "old@example.org")
        self.make_open(customer, days_ago=200)
        self.assertEqual(_filter_reader_customers([customer], {}, self.config), [])

    def test_window_config_is_respected(self):
        customer = self.make_customer("win", "win@example.org")
        self.make_open(customer, days_ago=60)
        config = SimpleNamespace(opening_mail_reader_window_days=30)
        self.assertEqual(_filter_reader_customers([customer], {}, config), [])

    def test_recent_login_is_kept(self):
        customer = self.make_customer(
            "active", "active@example.org", last_login=timezone.now() - timedelta(days=10)
        )
        self.assertEqual(
            _filter_reader_customers([customer], {}, self.config), [customer]
        )

    def test_new_member_is_kept(self):
        customer = self.make_customer(
            "newbie", "newbie@example.org", date_joined=timezone.now() - timedelta(days=10)
        )
        self.assertEqual(
            _filter_reader_customers([customer], {}, self.config), [customer]
        )

    def test_task_role_is_kept(self):
        customer = self.make_customer("tasker", "tasker@example.org")
        roles = {customer.id: ["Préparation"]}
        self.assertEqual(
            _filter_reader_customers([customer], roles, self.config), [customer]
        )

    def test_open_of_another_nature_does_not_count_as_reader(self):
        customer = self.make_customer("reminder-only", "reminder@example.org")
        self.make_open(customer, days_ago=30, nature=EmailNature.REMINDER)
        self.assertEqual(_filter_reader_customers([customer], {}, self.config), [])

    def test_plain_inactive_member_is_excluded(self):
        customer = self.make_customer("ghost", "ghost@example.org")
        self.assertEqual(_filter_reader_customers([customer], {}, self.config), [])

    def _permanence(self, day):
        producer = Producer.objects.create(short_profile_name="Ferme %s" % day)
        permanence = Permanence.objects.create(
            permanence_date=datetime.date(2026, 12, day), status=SaleStatus.OPENED
        )
        permanence.producers.add(producer)
        return permanence, producer

    def _purchase(self, permanence, producer, customer):
        from repanier.models.invoice import CustomerInvoice

        CustomerInvoice.get_or_create_invoice(
            permanence_id=permanence.id,
            customer_id=customer.id,
            status=SaleStatus.OPENED,
        )
        product = Product.objects.create(
            producer=producer,
            long_name_v2="Produit",
            order_unit="100",
            producer_unit_price=D("2.50"),
            stock=D("99"),
            is_into_offer=True,
        )
        Purchase.objects.create(
            permanence=permanence,
            customer=customer,
            producer=producer,
            offer_item=product.get_or_create_offer_item(permanence),
            quantity_ordered=D("1"),
        )

    def test_purchaser_on_one_of_the_permanences_is_kept(self):
        p1, producer = self._permanence(13)
        customer = self.make_customer("buyer", "buyer@example.org")
        self._purchase(p1, producer, customer)
        self.assertEqual(
            _filter_reader_customers([customer], {}, self.config, permanence_ids=[p1.id]),
            [customer],
        )

    def test_purchase_on_another_permanence_does_not_keep(self):
        p1, producer = self._permanence(13)
        p2, _ = self._permanence(14)
        customer = self.make_customer("buyer", "buyer@example.org")
        self._purchase(p1, producer, customer)
        self.assertEqual(
            _filter_reader_customers([customer], {}, self.config, permanence_ids=[p2.id]),
            [],
        )

    def test_without_permanence_ids_the_purchase_gate_is_off(self):
        p1, producer = self._permanence(13)
        customer = self.make_customer("buyer", "buyer@example.org")
        self._purchase(p1, producer, customer)
        self.assertEqual(_filter_reader_customers([customer], {}, self.config), [])
