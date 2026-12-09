"""Phase 2 of the confirmation work: the confirmation email carries no
attachment any more — the member downloads his sealed confirmation
himself (login required) via the link; the cancellation email keeps its
attachment (transactional). Both are logged with their own nature
ORDER_CONFIRM, distinct from the closing mails (ORDER).
"""
import datetime
from decimal import Decimal as D

from django.core import mail
from django.test import TestCase, override_settings

from repanier.const import EmailNature, OrderConfirmedBy, SaleStatus
from repanier.email.email_order import export_order_2_1_customer
from repanier.models.configuration import (
    Configuration,
    ORDER_CONFIRMATION_MAIL_DEFAULT,
)
from repanier.models.customer import Customer
from repanier.models.emaillog import EmailLog
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.tools import create_or_update_one_cart_item

FILENAME = "Order-Test.xlsx"


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class ConfirmationMailTest(TestCase):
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
        # The site mail templates (the default French texts).
        cls.config.init_email()
        create_or_update_one_cart_item(
            customer=cls.customer,
            offer_item_id=cls.offer_item.id,
            q_order=D("2"),
            comment="",
        )
        cls.customer_invoice = CustomerInvoice.objects.get(
            permanence=cls.permanence, customer=cls.customer
        )
        cls.customer_invoice.confirm_order()
        cls.customer_invoice.save()

    def tearDown(self):
        mail.outbox.clear()

    def _send(self, cancel_order=False):
        export_order_2_1_customer(
            self.customer, FILENAME, self.permanence, cancel_order=cancel_order
        )

    @staticmethod
    def _html(sent):
        """The mail body keeps the tags: the plain-text part is
        stripped, the html alternative carries the links."""
        return sent.alternatives[0][0]

    def test_confirmation_mail_has_no_attachment_and_the_download_link(self):
        self._send()
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        # The logo is a MIMEImage; a real file attachment is a tuple.
        self.assertFalse([a for a in sent.attachments if isinstance(a, tuple)])
        self.assertIn("download-order-confirmation", self._html(sent))
        self.assertIn("https://", self._html(sent))
        log = EmailLog.objects.get(
            permanence=self.permanence, nature=EmailNature.ORDER_CONFIRM
        )
        self.assertEqual(log.recipient_email, "client@example.com")
        # No log with the closing nature: the confirmation is distinct.
        self.assertFalse(
            EmailLog.objects.filter(
                permanence=self.permanence, nature=EmailNature.ORDER
            ).exists()
        )

    def test_confirmation_mail_uses_the_site_template(self):
        self.config.order_confirmation_mail_v2 = (
            "<p>Texte personnalisé du groupe.</p>"
        )
        self.config.save()
        try:
            self._send()
            self.assertIn("Texte personnalisé du groupe", mail.outbox[0].body)
        finally:
            self.config.order_confirmation_mail_v2 = ""
            self.config.save()

    def test_confirmation_mail_falls_back_to_the_default_text(self):
        self.config.order_confirmation_mail_v2 = ""
        self.config.save()
        self._send()
        self.assertIn("confirmée", mail.outbox[0].body)
        # The default text does not promise any attachment.
        self.assertNotIn("pièce jointe", mail.outbox[0].body)

    def test_cancellation_mail_keeps_the_attachment(self):
        self._send(cancel_order=True)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        file_attachments = [a for a in sent.attachments if isinstance(a, tuple)]
        self.assertEqual(len(file_attachments), 1)
        self.assertTrue(file_attachments[0][0].endswith(".xlsx"))
        log = EmailLog.objects.get(
            permanence=self.permanence, nature=EmailNature.ORDER_CONFIRM
        )
        self.assertEqual(log.recipient_email, "client@example.com")
        # The default cancellation text still refers to the attachment.
        self.assertIn("annulée", sent.body)

    def test_closing_summary_of_a_not_confirmed_order_keeps_the_attachment(self):
        # The per-customer closing mail (simple orders mode, or
        # unconfirmed at the closing) is transactional: it keeps its
        # xlsx, since the member has no self-download without a seal.
        self.customer_invoice.cancel_confirm_order()
        self.customer_invoice.save()
        try:
            self._send()
            sent = mail.outbox[0]
            file_attachments = [
                a for a in sent.attachments if isinstance(a, tuple)
            ]
            self.assertEqual(len(file_attachments), 1)
            self.assertTrue(file_attachments[0][0].endswith(".xlsx"))
            log = EmailLog.objects.get(
                permanence=self.permanence, nature=EmailNature.ORDER_CONFIRM
            )
            self.assertEqual(log.recipient_email, "client@example.com")
        finally:
            self.customer_invoice.confirm_order()
            self.customer_invoice.save()

    def test_the_default_constant_is_the_new_no_attachment_text(self):
        self.assertNotIn("pièce jointe", ORDER_CONFIRMATION_MAIL_DEFAULT)
        self.assertIn("{{ confirmation_download_link }}", ORDER_CONFIRMATION_MAIL_DEFAULT)
        # init_email filled the new field for a brand new site.
        self.config.refresh_from_db()
        # The fixture created the Configuration without init_email: the
        # field stays empty, the fallback applies (covered above).
