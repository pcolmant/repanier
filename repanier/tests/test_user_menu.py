"""Tests of the navbar user menu (the repanier_user tag).

The menu renders from repanier/user_menu.html instead of building markup
strings in Python: the tests pin the structure of both entries (anonymous
sign-in button, authenticated dropdown, basket shortcut) and the balance
item every customer sees.
"""
from unittest.mock import patch
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser, User
from django.template import Context, Template
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils.translation import gettext

from repanier.fields.RepanierMoneyField import RepanierMoney
from repanier.models.customer import Customer
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanence import Permanence


def render_user_menu(request, permanence_id=0):
    tpl = Template(
        "{% load repanier_tags %}"
        "{% repanier_user permanence_id=permanence_id %}"
    )
    return tpl.render(
        Context({"request": request, "permanence_id": permanence_id})
    )


class UserMenuTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        cls.customer = Customer.objects.create(
            user=cls.user, short_basket_name="Client", may_order=True
        )

    def request_for(self, user, customer_id=None):
        request = RequestFactory().get("/dummy/")
        request.user = user
        # RepanierAuthBackend attaches customer_id to the authenticated
        # user (None for a staff without customer): emulate the same
        # state on a RequestFactory user, attribute always present.
        request.user.customer_id = customer_id
        return request

    def test_anonymous_gets_the_sign_in_button(self):
        html = render_user_menu(self.request_for(AnonymousUser()))
        # Same translation context as the rendered template (fr here)
        self.assertIn(str(gettext("Sign in")), html)
        self.assertIn(reverse("repanier:login_form"), html)
        self.assertIn('id="li_my_name"', html)
        # No dropdown, no basket, nothing authenticated-only
        self.assertNotIn("dropdown-menu", html)
        self.assertNotIn("li_my_basket", html)

    def test_authenticated_customer_gets_the_dropdown(self):
        request = self.request_for(self.user, customer_id=self.customer.id)
        html = render_user_menu(request)
        # The toggle carries the short name of the member, his display
        # identity - the username (an e-mail address since the e-mail
        # only sign in) never crowds the navbar
        self.assertIn(self.customer.short_basket_name, html)
        self.assertNotIn(self.user.username, html)
        self.assertIn(reverse("repanier:send_mail_to_coordinators_view"), html)
        self.assertIn(reverse("repanier:my_profile_view"), html)
        self.assertIn(
            reverse("repanier:customer_history_view", args=(self.customer.id,)),
            html,
        )
        self.assertIn(reverse("repanier:logout"), html)
        # A customer without invoices sees the plain history entry
        self.assertIn(str(gettext("Basket history")), html)
        # ... and the separator above the logout entry
        self.assertIn("dropdown-divider", html)

    def test_basket_shortcut_follows_the_permanence(self):
        request = self.request_for(self.user, customer_id=self.customer.id)
        with_basket = render_user_menu(request, permanence_id=7)
        self.assertIn("li_my_basket", with_basket)
        self.assertIn(
            reverse("repanier:order_view", args=(7,)) + "?is_basket=yes",
            with_basket,
        )
        without_basket = render_user_menu(request)
        self.assertNotIn("li_my_basket", without_basket)

    def test_basket_shortcut_toggles_back_on_the_basket_screen(self):
        order_path = reverse("repanier:order_view", args=(7,))
        request = RequestFactory().get(order_path, {"is_basket": "yes"})
        request.user = self.user
        request.user.customer_id = self.customer.id
        html = render_user_menu(request, permanence_id=7)
        # From the basket screen the shortcut leads back to the plain
        # order screen instead of reloading the same page
        self.assertIn(f'href="{order_path}"', html)
        self.assertNotIn(f'href="{order_path}?is_basket=yes"', html)

    def test_basket_shortcut_points_to_the_basket_from_the_order_screen(self):
        order_path = reverse("repanier:order_view", args=(7,))
        request = RequestFactory().get(order_path)
        request.user = self.user
        request.user.customer_id = self.customer.id
        html = render_user_menu(request, permanence_id=7)
        self.assertIn(f'href="{order_path}?is_basket=yes"', html)

    def test_basket_shortcut_shows_the_amount_off_the_order_screen(self):
        # On the member basket screens (invoice, history) the view
        # passes the permanence carried by the third URL segment: the
        # navbar shows that basket's amount server-side.
        import datetime

        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status="300",  # SaleStatus.OPENED
            highest_status="300",
        )
        CustomerInvoice.objects.create(
            permanence=permanence,
            customer=self.customer,
            status="300",
            total_price_with_tax=RepanierMoney("14.05"),
        )
        request = RequestFactory().get("/fr/repanier/customer-invoice/1/1/339/")
        request.user = self.user
        request.user.customer_id = self.customer.id
        html = render_user_menu(request, permanence_id=permanence.id)
        self.assertIn("li_my_basket", html)
        # A real amount computed server-side is visible at once
        self.assertNotIn('style="display:none;"', html)
        self.assertIn("bi bi-cart", html)
        # The computed amount replaced the zero placeholder
        self.assertNotIn("0,00", html)
        self.assertIn("14", html)
        self.assertIn(f'href="{reverse("repanier:order_view", args=(permanence.id,))}?is_basket=yes"', html)
        # The history link keeps carrying the permanence
        self.assertIn(
            reverse("repanier:customer_history_view", args=(self.customer.id, permanence.id)),
            html,
        )

    def test_two_opened_permanences_keep_their_own_amount(self):
        # Two permanences open at once: the member owns two baskets.
        # Each order screen shows its own permanence amount.
        import datetime

        first = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status="300",  # SaleStatus.OPENED
            highest_status="300",
        )
        second = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status="300",
            highest_status="300",
        )
        CustomerInvoice.objects.create(
            permanence=first,
            customer=self.customer,
            status="300",
            total_price_with_tax=RepanierMoney("14.05"),
        )
        CustomerInvoice.objects.create(
            permanence=second,
            customer=self.customer,
            status="300",
            total_price_with_tax=RepanierMoney("7.20"),
        )
        for permanence, amount in ((first, "14"), (second, "7")):
            request = RequestFactory().get(
                reverse("repanier:order_view", args=(permanence.id,))
            )
            request.user = self.user
            request.user.customer_id = self.customer.id
            html = render_user_menu(request, permanence_id=permanence.id)
            self.assertIn(amount, html)
            # From the plain order screen the shortcut leads to the
            # basket screen
            self.assertIn(f'href="{reverse("repanier:order_view", args=(permanence.id,))}?is_basket=yes"', html)

    def test_two_opened_permanences_follow_the_visited_one(self):
        # Two permanences open at once: on the member basket screens,
        # the navbar shows the basket of the permanence carried by the
        # third URL segment (the one the member came from).
        import datetime

        first = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status="300",  # SaleStatus.OPENED
            highest_status="300",
        )
        second = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status="300",
            highest_status="300",
        )
        CustomerInvoice.objects.create(
            permanence=first,
            customer=self.customer,
            status="300",
            total_price_with_tax=RepanierMoney("14.05"),
        )
        CustomerInvoice.objects.create(
            permanence=second,
            customer=self.customer,
            status="300",
            total_price_with_tax=RepanierMoney("7.20"),
        )
        request = RequestFactory().get("/fr/repanier/customer-invoice/1/1/")
        request.user = self.user
        request.user.customer_id = self.customer.id
        html = render_user_menu(request, permanence_id=first.id)
        self.assertIn("14,05", html)
        self.assertNotIn("7,20", html)
        self.assertIn(f'href="{reverse("repanier:order_view", args=(first.id,))}?is_basket=yes"', html)
        # Coming from the other permanence, the other basket shows
        html = render_user_menu(request, permanence_id=second.id)
        self.assertIn("7,20", html)
        self.assertNotIn("14,05", html)

    def test_basket_shortcut_hidden_on_other_screens(self):
        # Tasks, profile, home... keep the navbar free of the basket
        # shortcut: it belongs to the order and member-basket screens.
        import datetime

        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status="300",  # SaleStatus.OPENED
            highest_status="300",
        )
        CustomerInvoice.objects.create(
            permanence=permanence,
            customer=self.customer,
            status="300",
            total_price_with_tax=RepanierMoney("14.05"),
        )
        request = RequestFactory().get("/fr/repanier/task/")
        request.resolver_match = SimpleNamespace(url_name="task_view")
        request.user = self.user
        request.user.customer_id = self.customer.id
        html = render_user_menu(request)
        self.assertNotIn("li_my_basket", html)

    def test_basket_shortcut_hides_an_invoiced_permanence(self):
        # Once the order is invoiced it is no longer ongoing: no basket
        # shortcut, even on the pages of that old permanence.
        import datetime

        permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status="800",  # SaleStatus.INVOICED
            highest_status="800",
        )
        CustomerInvoice.objects.create(
            permanence=permanence,
            customer=self.customer,
            status="800",
            total_price_with_tax=RepanierMoney("14.05"),
        )
        request = RequestFactory().get("/fr/repanier/customer-invoice/1/1/")
        request.resolver_match = SimpleNamespace(url_name="customer_invoice_view")
        request.user = self.user
        request.user.customer_id = self.customer.id
        html = render_user_menu(request)
        self.assertNotIn("li_my_basket", html)

    def test_basket_shortcut_defaults_to_zero_without_invoice(self):
        request = RequestFactory().get(reverse("repanier:order_view", args=(7,)))
        request.user = self.user
        request.user.customer_id = self.customer.id
        html = render_user_menu(request, permanence_id=7)
        # Neutral placeholder while the cart is empty: cart icon and
        # zero amount, no status dot
        self.assertIn("bi bi-cart", html)
        self.assertIn("0,00", html)
        self.assertNotIn("basket-status-dot", html)
        # The placeholder stays hidden until the order screens reveal it
        self.assertIn('style="display:none;"', html)

    def test_who_is_who_entry_follows_the_setting(self):
        request = self.request_for(self.user, customer_id=self.customer.id)
        with patch("django.conf.settings.REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO", True):
            html = render_user_menu(request)
            self.assertIn(reverse("repanier:who_is_who_view"), html)
        with patch("django.conf.settings.REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO", False):
            html = render_user_menu(request)
            self.assertNotIn(reverse("repanier:who_is_who_view"), html)

    def test_a_staff_without_customer_keeps_the_username(self):
        staff = User.objects.create_user(
            username="boss@example.com", email="boss@example.com", password="x"
        )
        html = render_user_menu(self.request_for(staff))
        # Without a customer account the label falls back on the
        # e-mail address, keeping only the part before the @
        self.assertIn("boss", html)
        self.assertNotIn("boss@example.com", html)

    def test_a_member_with_a_long_short_name_keeps_the_username(self):
        lacome = User.objects.create_user(
            username="dupont@dm.be", email="dupont@dm.be", password="x"
        )
        customer = Customer.objects.create(
            user=lacome, short_basket_name="Dupont de la Motte Ruyter", may_order=True
        )
        html = render_user_menu(self.request_for(lacome, customer_id=customer.id))
        # A "short" name longer than the e-mail address buys nothing:
        # the navbar keeps the shorter label, the part before the @
        self.assertIn("dupont", html)
        self.assertNotIn("dupont@dm.be", html)
        self.assertNotIn("Dupont de la Motte Ruyter", html)

    def test_a_staff_member_always_carries_his_short_name(self):
        chef = User.objects.create_user(
            username="a@b.co", email="a@b.co", password="x", is_staff=True
        )
        responsibility = Customer.objects.create(
            user=chef, short_basket_name="Responsable Auxiliaire", may_order=True
        )
        request = self.request_for(chef, customer_id=responsibility.id)
        request.user.is_staff = True
        html = render_user_menu(request)
        # The staff roles identify by name, even longer than the e-mail
        self.assertIn("Responsable Auxiliaire", html)
        self.assertNotIn("a@b.co", html)
