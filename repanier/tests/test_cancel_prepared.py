"""Tests of the "cancel this permanence" action of the preparation screen.

Groups create permanences by mistake and pollute the preparation screen
with empty shells. The red button deletes a scheduled permanence in one
action. A permanence whose orders were opened is not handled here:
getting rid of it passes through closing the orders - or going back to
scheduled - and cancelling the delivery from the payment screen, where
everything stays reversible.
"""
import datetime
import re
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import quote, urlsplit

from django.contrib.admin import site as default_admin_site
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.conf import settings
from repanier.accounting_policy import AccountingPolicy
from repanier.admin.permanence_done import PermanenceDoneAdmin
from repanier.admin.permanence_in_preparation import (
    PermanenceInPreparationAdmin,
)
from repanier.const import AccountingMode, BankMovement, OrderUnit, SaleStatus, Vat
from repanier.models.bankaccount import BankAccount
from repanier.models.configuration import Configuration
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.offeritem import OfferItem
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.models.purchase import Purchase
from repanier.task import task_order
from repanier.tools import create_or_update_one_cart_item

D = Decimal
OTHER_MEMBERSHIP_START = datetime.date(2010, 1, 1)


def utc_today():
    """The clock close_order() runs on: timezone.now().date(), always UTC."""
    return timezone.now().date()


class CancelPreparedTest(TestCase):
    def build_permanence(self, with_order):
        """A member may have ordered before the group notices the mistake."""
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        # The group charges a 10.00 membership fee valid 12 months.
        # save() reloads the settings caches: close_order reads them
        # from there, not from the row alone.
        configuration = Configuration.objects.first()
        configuration.membership_fee = D("10.00")
        configuration.membership_fee_duration = D("12")
        configuration.save()
        user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        self.customer = Customer.objects.create(
            user=user,
            short_basket_name="Client",
            may_order=True,
            membership_fee_valid_until=OTHER_MEMBERSHIP_START,
        )
        self.producer = Producer.objects.create(short_profile_name="Ferme")
        self.permanence = Permanence.objects.create(
            permanence_date=utc_today(), status=SaleStatus.PLANNED
        )
        self.permanence.producers.add(self.producer)
        product = Product.objects.create(
            producer=self.producer,
            long_name_v2="Produit",
            order_unit=OrderUnit.PC,
            producer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
            stock=D("99"),
        )
        product.is_into_offer = True
        product.save()
        if with_order:
            task_order.open_order(self.permanence.id, send_mail=False)
            offer_item = Product.objects.get(id=product.id).offeritem_set.get(
                permanence=self.permanence
            )
            CustomerInvoice.get_or_create_invoice(
                permanence_id=self.permanence.id,
                customer_id=self.customer.id,
                status=SaleStatus.OPENED,
            )
            purchase, updated = create_or_update_one_cart_item(
                customer=self.customer,
                offer_item_id=offer_item.id,
                q_order=D("1"),
                comment="",
            )
            self.assertTrue(updated)
            return purchase
        return None

    def test_a_scheduled_permanence_without_order_is_deleted_for_good(self):
        self.build_permanence(with_order=False)
        # Opening creates the offer items even without any order: they
        # leave with the shell
        task_order.open_order(self.permanence.id, send_mail=False)
        self.permanence.refresh_from_db()
        task_order.back_to_scheduled(self.permanence)
        self.assertTrue(
            OfferItem.objects.filter(permanence_id=self.permanence.id).exists()
        )
        self.permanence.cancel_prepared()
        # Nothing was ever ordered: no shell stays in any list
        self.assertFalse(Permanence.objects.filter(id=self.permanence.id).exists())
        self.assertFalse(
            OfferItem.objects.filter(permanence_id=self.permanence.id).exists()
        )
        self.assertFalse(
            CustomerInvoice.objects.filter(permanence_id=self.permanence.id).exists()
        )

    def test_a_scheduled_permanence_with_orders_is_cancelled_and_reversible(self):
        # Orders placed while the permanence was opened survive its
        # return to scheduled: they are never deleted to get rid of a
        # mistake, the cancellation goes through the status machinery.
        self.build_permanence(with_order=True)
        task_order.back_to_scheduled(self.permanence)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.PLANNED)

        self.permanence.cancel_prepared()
        self.assertEqual(self.permanence.status, SaleStatus.CANCELLED)

        # The purchases are preserved, cancelled with the permanence
        purchase = Purchase.objects.get(
            permanence_id=self.permanence.id,
            customer_id=self.customer.id,
            offer_item__order_unit=OrderUnit.PC,
        )
        self.assertEqual(purchase.status, SaleStatus.CANCELLED)
        # The forced membership fee went with them: the renewal date
        # restored to the one the member had before the closure
        self.customer.refresh_from_db()
        self.assertEqual(
            self.customer.membership_fee_valid_until, OTHER_MEMBERSHIP_START
        )

        # The cancellation stays reversible, as on the payment screen
        self.permanence.restore_delivery()
        self.assertEqual(self.permanence.status, SaleStatus.SEND)
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, SaleStatus.SEND)
        self.customer.refresh_from_db()
        self.assertGreaterEqual(
            self.customer.membership_fee_valid_until, utc_today()
        )


@override_settings(SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class CancelPreparedViewTest(TestCase):
    def build_and_login(self, status=SaleStatus.PLANNED):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        self.user = User.objects.create_superuser(
            username="staff@example.com", email="staff@example.com", password="x"
        )
        self.client.force_login(user=self.user)
        self.permanence = Permanence.objects.create(
            permanence_date=utc_today(), status=status
        )
        return reverse("admin:permanence-cancel-prepared", args=[self.permanence.id])

    def test_the_confirmation_screen_announces_the_deletion_of_a_shell(self):
        url = self.build_and_login()
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn(
            str(
                gettext(
                    "No order was placed: the permanence is an empty shell, it will be deleted for good."
                )
            ),
            content,
        )
        # The cancellation chain is announced only when orders were
        # placed, not for an empty shell
        self.assertNotIn("restaurer la livraison", content)
        self.assertNotIn("Cette permanence contient", content)

    def test_applying_deletes_the_scheduled_permanence(self):
        url = self.build_and_login()
        response = self.client.post(url, {"apply": "apply"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Permanence.objects.filter(id=self.permanence.id).exists())

    def test_the_screen_shows_the_orders_counter_of_a_scheduled_permanence(self):
        url = self.build_and_login()
        producer = Producer.objects.create(short_profile_name="Ferme")
        self.permanence.producers.add(producer)
        product = Product.objects.create(
            producer=producer,
            long_name_v2="Produit",
            order_unit=OrderUnit.PC,
            producer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
            stock=D("99"),
        )
        product.is_into_offer = True
        product.save()
        task_order.open_order(self.permanence.id, send_mail=False)
        offer_item = Product.objects.get(id=product.id).offeritem_set.get(
            permanence=self.permanence
        )
        user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        customer = Customer.objects.create(
            user=user, short_basket_name="Client", may_order=True
        )
        CustomerInvoice.get_or_create_invoice(
            permanence_id=self.permanence.id,
            customer_id=customer.id,
            status=SaleStatus.OPENED,
        )
        purchase, updated = create_or_update_one_cart_item(
            customer=customer, offer_item_id=offer_item.id, q_order=D("1"), comment=""
        )
        self.assertTrue(updated)
        # Orders survive the return to scheduled: the screen must
        # still show the counter before the confirmation
        task_order.back_to_scheduled(self.permanence)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.PLANNED)
        response = self.client.get(url, follow=True)
        content = response.content.decode("utf-8")
        self.assertIn("Cette permanence contient", content)

    def test_refusing_cancels_nothing(self):
        url = self.build_and_login()
        response = self.client.post(url, {"cancel": "cancel"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.PLANNED)

    def test_an_opened_permanence_is_refused(self):
        url = self.build_and_login()
        producer = Producer.objects.create(short_profile_name="Ferme")
        self.permanence.producers.add(producer)
        product = Product.objects.create(
            producer=producer,
            long_name_v2="Produit",
            order_unit=OrderUnit.PC,
            producer_unit_price=D("2.50"),
            vat_level=Vat.VAT_100,
            stock=D("99"),
        )
        product.is_into_offer = True
        product.save()
        task_order.open_order(self.permanence.id, send_mail=False)
        response = self.client.post(url, {"apply": "apply"}, follow=True)
        self.assertEqual(response.status_code, 200)
        # Refused: the staff closes the orders or goes back to scheduled
        self.assertTrue(Permanence.objects.filter(id=self.permanence.id).exists())
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.OPENED)

    def test_a_closed_permanence_is_refused(self):
        url = self.build_and_login()
        self.permanence.status = SaleStatus.SEND
        self.permanence.save()
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Permanence.objects.filter(id=self.permanence.id).exists())


@override_settings(SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class CancelPreparedRowActionsTest(TestCase):
    """The buttons offered by the preparation screen, per status."""

    def build_and_login(self, status=SaleStatus.PLANNED):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        self.user = User.objects.create_superuser(
            username="staff@example.com", email="staff@example.com", password="x"
        )
        self.client.force_login(user=self.user)
        self.permanence = Permanence.objects.create(
            permanence_date=utc_today(), status=status, highest_status=status
        )
        self.row_actions = PermanenceInPreparationAdmin(
            Permanence, default_admin_site
        ).get_row_actions

    def test_a_scheduled_permanence_offers_the_cancel_button(self):
        self.build_and_login(status=SaleStatus.PLANNED)
        row = self.row_actions(self.permanence)
        self.assertIn("/cancel-prepared/", row)
        self.assertIn("/merge-permanence/", row)
        # The cancel button of a scheduled permanence crosses out a
        # shop - nothing has been delivered - while the cancel delivery
        # button of the closed rows crosses out a truck. Font Awesome 6
        # names the shop glyph with its fa-solid family.
        self.assertIn("fa-solid fa-shop", row)
        self.assertIn("fa-ban", row)
        # Every button carries a tooltip, and it stays terse: at most
        # two translated words, no help sentence anymore.
        self.assertEqual(row.count("data-repanier-tooltip="), 4)
        self.assertNotIn("data-repanier-help=", row)
        for tooltip in re.findall(r'data-repanier-tooltip="([^"]*)"', row):
            self.assertLessEqual(len(tooltip.split()), 2)

    def test_an_opened_permanence_offers_no_cancel_button(self):
        self.build_and_login(status=SaleStatus.OPENED)
        row = self.row_actions(self.permanence)
        self.assertIn("/close-order/", row)
        self.assertNotIn("/cancel-prepared/", row)
        self.assertEqual(row.count("data-repanier-tooltip="), 2)
        self.assertNotIn("data-repanier-help=", row)
        for tooltip in re.findall(r'data-repanier-tooltip="([^"]*)"', row):
            self.assertLessEqual(len(tooltip.split()), 2)

    def test_a_closed_permanence_offers_the_cancel_delivery_of_the_payment_screen(self):
        self.build_and_login(status=SaleStatus.SEND)
        # INTERNAL_BANK (the default mode): the bank flow owns the
        # permanence lifecycle, there is no archive button here.
        with patch.object(
            AccountingPolicy,
            "accounting_mode",
            return_value=AccountingMode.INTERNAL_BANK,
        ):
            row = self.row_actions(self.permanence)
        # The very same action as the payment screen, reversible from
        # there with restore_delivery. A reopen-to-scheduled action is also offered.
        self.assertIn("/merge-permanence/", row)
        self.assertIn("/cancel-delivery/", row)
        self.assertIn("/reopen-to-scheduled/", row)
        self.assertNotIn("/cancel-prepared/", row)
        self.assertNotIn("/archive/", row)
        self.assertNotIn("fa-archive", row)
        self.assertEqual(row.count("data-repanier-tooltip="), 3)
        self.assertNotIn("data-repanier-help=", row)
        for tooltip in re.findall(r'data-repanier-tooltip="([^"]*)"', row):
            self.assertLessEqual(len(tooltip.split()), 2)
        # Only the cancel delivery carries the back parameter.
        self.assertEqual(row.count("back="), 1)

        # Every other accounting mode: the archive button of the payment
        # screen comes here too, right of the cancel button (regression:
        # it used to disappear for the modes managing accounting).
        for mode in (AccountingMode.PRODUCER_SELLER, AccountingMode.SIMPLE_ORDERS):
            with patch.object(
                AccountingPolicy, "accounting_mode", return_value=mode
            ):
                row = self.row_actions(self.permanence)
            self.assertIn("/archive/", row)
            self.assertIn("fa-archive", row)
            self.assertIn("/reopen-to-scheduled/", row)
            self.assertEqual(row.count("data-repanier-tooltip="), 4)
            # The archive button sits to the right of the cancel one
            self.assertLess(
                row.index("/cancel-delivery/"), row.index("/archive/")
            )
            # Actions carrying back parameter of the preparation list:
            # cancel-delivery and archive keep the user on the list.
            self.assertEqual(row.count("back="), 2)
            # The back value is the preparation changelist, url encoded
            self.assertIn(
                quote(
                    reverse("admin:repanier_permanenceinpreparation_changelist"),
                    safe="",
                ),
                row,
            )


class PermanenceDoneRowActionsTest(TestCase):
    """The buttons of the payment and archive screens carry the same
    terse tooltips, at most two translated words each."""

    def build(self, status, latest_total=False):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        self.user = User.objects.create_superuser(
            username="staff@example.com", email="staff@example.com", password="x"
        )
        self.client.force_login(user=self.user)
        self.permanence = Permanence.objects.create(
            permanence_date=utc_today(),
            status=status,
            highest_status=status,
        )
        if latest_total:
            BankAccount.objects.create(
                permanence=self.permanence,
                operation_status=BankMovement.LATEST_TOTAL,
                operation_date=utc_today(),
            )
        self.row_actions = PermanenceDoneAdmin(
            Permanence, default_admin_site
        ).get_row_actions

    def short_tooltips_only(self, row):
        self.assertNotIn("data-repanier-help=", row)
        self.assertGreaterEqual(row.count("data-repanier-tooltip="), 1)
        for tooltip in re.findall(r'data-repanier-tooltip="([^"]*)"', row):
            self.assertLessEqual(len(tooltip.split()), 2)

    def test_the_payment_screen_buttons_carry_their_tooltip(self):
        self.build(status=SaleStatus.SEND)
        # INTERNAL_BANK (the default mode): only the cancel delivery
        # button, the bank flow owns the permanence lifecycle.
        with patch.object(
            AccountingPolicy,
            "accounting_mode",
            return_value=AccountingMode.INTERNAL_BANK,
        ):
            row = self.row_actions(self.permanence)
        self.assertEqual(row.count("data-repanier-tooltip="), 1)
        self.assertIn("/cancel-delivery/", row)
        self.assertNotIn("/archive/", row)
        self.short_tooltips_only(row)
        # Every other accounting mode: cancel delivery + archive
        # (regression: the archive button used to disappear for the
        # modes managing accounting).
        for mode in (AccountingMode.PRODUCER_SELLER, AccountingMode.SIMPLE_ORDERS):
            with patch.object(
                AccountingPolicy, "accounting_mode", return_value=mode
            ):
                row = self.row_actions(self.permanence)
            self.assertEqual(row.count("data-repanier-tooltip="), 2)
            self.assertIn("/cancel-delivery/", row)
            self.assertIn("/archive/", row)
            self.assertIn("fa-archive", row)

    def test_an_invoiced_permanence_with_latest_total_offers_the_cancel_booking(self):
        self.build(status=SaleStatus.INVOICED, latest_total=True)
        row = self.row_actions(self.permanence)
        self.assertEqual(row.count("data-repanier-tooltip="), 1)
        self.assertIn("/cancel-invoicing/", row)
        self.assertIn("fa-cash-register", row)

    def test_an_archived_permanence_only_offers_the_restore(self):
        self.build(status=SaleStatus.ARCHIVED)
        row = self.row_actions(self.permanence)
        self.assertEqual(row.count("data-repanier-tooltip="), 1)
        self.short_tooltips_only(row)

    def test_a_cancelled_delivery_offers_the_uncancel(self):
        self.build(status=SaleStatus.CANCELLED)
        row = self.row_actions(self.permanence)
        self.assertEqual(row.count("data-repanier-tooltip="), 1)
        self.assertIn("/restore-delivery/", row)
        self.short_tooltips_only(row)



@override_settings(SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class CancelDeliveryFromPreparationScreenTest(TestCase):
    """The preparation screen embeds the cancel_delivery action of the
    payment screen: the user must land back on the preparation list."""

    def build_and_login(self):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        self.user = User.objects.create_superuser(
            username="staff@example.com", email="staff@example.com", password="x"
        )
        self.client.force_login(user=self.user)
        self.permanence = Permanence.objects.create(
            permanence_date=utc_today(), status=SaleStatus.SEND, highest_status=SaleStatus.SEND
        )
        self.back = reverse("admin:repanier_permanenceinpreparation_changelist")
        self.url = (
            reverse("admin:permanence-cancel-delivery", args=[self.permanence.id])
            + "?back="
            + quote(self.back, safe="")
        )

    def test_applying_returns_to_the_preparation_list(self):
        self.build_and_login()
        response = self.client.post(self.url, {"apply": "apply"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, self.back)
        # The action itself did run
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.CANCELLED)

    def test_refusing_returns_to_the_preparation_list(self):
        self.build_and_login()
        response = self.client.post(self.url, {"cancel": "cancel"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, self.back)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.SEND)

    def test_without_back_the_payment_list_stays_the_target(self):
        self.build_and_login()
        url = reverse("admin:permanence-cancel-delivery", args=[self.permanence.id])
        response = self.client.post(url, {"apply": "apply"}, follow=True)
        self.assertEqual(response.status_code, 200)
        # The payment change list, possibly with its preserved filters
        target = urlsplit(response.redirect_chain[-1][0]).path
        self.assertEqual(target, "/fr/coordi/repanier/permanencedone/")

    def test_a_forged_back_parameter_is_ignored(self):
        self.build_and_login()
        url = (
            reverse("admin:permanence-cancel-delivery", args=[self.permanence.id])
            + "?back=https://example.org/evil"
        )
        response = self.client.post(url, {"apply": "apply"}, follow=True)
        self.assertEqual(response.status_code, 200)
        target = urlsplit(response.redirect_chain[-1][0]).path
        self.assertEqual(target, "/fr/coordi/repanier/permanencedone/")

    def test_the_confirm_screen_uses_the_admin_layout(self):
        """The confirm screen is dressed with the classes of the Django
        admin itself (title, crumbs, submit-row), not with the custom
        button styles of the old screens."""
        self.build_and_login()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn('<div id="content-main">', html)
        self.assertIn('<div class="submit-row">', html)
        self.assertIn('class="default"', html)
        self.assertIn('name="apply"', html)
        self.assertIn('name="cancel"', html)

    def test_the_admin_pages_load_font_awesome_6(self):
        """The admin icon font comes from the Font Awesome 6 line of
        the CDN: the fa-solid family (fa-shop, ...) only exists there."""
        self.build_and_login()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("font-awesome/6.", html)
        self.assertNotIn("font-awesome/5.", html)
        self.assertNotIn("repanier-submit-info", html)
        # A real breadcrumb, no javascript document.referrer anymore,
        # pointing at the change list owning the view (the payment list)
        self.assertNotIn("document.referrer", html)
        self.assertIn(
            'href="/fr/coordi/repanier/permanencedone/"', html
        )

    def post_through_the_confirm_screen(self, button):
        """The real flow of a browser: load the confirm screen, then
        post to the form action it renders. That action is a relative
        query built by the filter middleware, which wraps the ?back=
        of the initial GET inside _changelist_filters."""
        response = self.client.get(self.url)
        html = response.content.decode("utf-8")
        match = re.search(r'<form action="([^"]*)"', html)
        self.assertTrue(match)
        self.assertIn("_changelist_filters=", match.group(1))
        post_url = (
            reverse("admin:permanence-cancel-delivery", args=[self.permanence.id])
            + match.group(1)
        )
        return self.client.post(post_url, {button: button}, follow=True)

    def test_refusing_through_the_confirm_screen_returns_to_the_preparation_list(self):
        self.build_and_login()
        response = self.post_through_the_confirm_screen("cancel")
        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, self.back)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.SEND)

    def test_applying_through_the_confirm_screen_returns_to_the_preparation_list(self):
        self.build_and_login()
        response = self.post_through_the_confirm_screen("apply")
        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, self.back)
        # The action itself did run
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.CANCELLED)

@override_settings(SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
class ArchiveFromPreparationScreenTest(TestCase):
    """Without accounting management, the preparation screen of a
    closed permanence embeds the archive action of the payment screen:
    the user must land back on the preparation list."""

    def build_and_login(self):
        from django.core.cache import cache

        self._prev_accounting_mode = settings.REPANIER_SETTINGS_ACCOUNTING_MODE
        self._prev_accounting_mode_cache = cache.get("repanier_accounting_mode")
        settings.REPANIER_SETTINGS_ACCOUNTING_MODE = AccountingMode.SIMPLE_ORDERS
        cache.set("repanier_accounting_mode", AccountingMode.SIMPLE_ORDERS, None)
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
            accounting_mode=AccountingMode.SIMPLE_ORDERS,
        )
        self.user = User.objects.create_superuser(
            username="staff@example.com", email="staff@example.com", password="x"
        )
        self.client.force_login(user=self.user)
        self.permanence = Permanence.objects.create(
            permanence_date=utc_today(), status=SaleStatus.SEND, highest_status=SaleStatus.SEND
        )
        self.back = reverse("admin:repanier_permanenceinpreparation_changelist")
        self.url = (
            reverse("admin:permanence-archive", args=[self.permanence.id])
            + "?back="
            + quote(self.back, safe="")
        )

    def tearDown(self):
        from django.core.cache import cache

        if hasattr(self, "_prev_accounting_mode"):
            settings.REPANIER_SETTINGS_ACCOUNTING_MODE = self._prev_accounting_mode
            if self._prev_accounting_mode_cache is None:
                cache.delete("repanier_accounting_mode")
            else:
                cache.set("repanier_accounting_mode", self._prev_accounting_mode_cache, None)
        super().tearDown()

    def test_applying_returns_to_the_preparation_list(self):
        self.build_and_login()
        response = self.client.post(self.url, {"apply": "apply"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, self.back)
        # The action itself did run
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.ARCHIVED)

    def test_refusing_returns_to_the_preparation_list(self):
        self.build_and_login()
        response = self.client.post(self.url, {"cancel": "cancel"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, self.back)
        self.permanence.refresh_from_db()
        self.assertEqual(self.permanence.status, SaleStatus.SEND)

    def test_without_back_the_payment_list_stays_the_target(self):
        self.build_and_login()
        url = reverse("admin:permanence-archive", args=[self.permanence.id])
        response = self.client.post(url, {"apply": "apply"}, follow=True)
        self.assertEqual(response.status_code, 200)
        # The payment change list, possibly with its preserved filters
        target = urlsplit(response.redirect_chain[-1][0]).path
        self.assertEqual(target, "/fr/coordi/repanier/permanencedone/")
