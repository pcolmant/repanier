"""Tests of the login view redirect sanitization (CodeQL CWE-601).

The ?next= target is remote data: an external URL may never reach the
redirection, and a same-origin absolute URL is reduced to its path.
"""
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils.html import escape
from django.core import mail
from django.utils import timezone
from django.utils.translation import gettext, override

from unittest.mock import patch

from django.core.cache import cache

from repanier.auth_backend import LOGIN_IP_MAX_ATTEMPTS, _login_account_cache_keys
from repanier.models.customer import Customer
from repanier.models.configuration import Configuration

class LoginCacheIsolationMixin:
    """The login lock counters and throttles live in the shared file
    cache: every test starts with a clean cache, like a fresh window.
    The random failure delay of invalid sign ins is neutralized too:
    the tests assert it through the mock, they do not wait for it."""

    def setUp(self):
        cache.clear()
        sleep_patcher = patch("repanier.auth_backend.time.sleep")
        self.sleep_mock = sleep_patcher.start()
        self.addCleanup(sleep_patcher.stop)


# The login view redirects the browser; in these settings the site uses
# https only, which would turn every assertion below into a 301.
@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class LoginRedirectSanitizationTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="client@example.com", email="client@example.com", password="x"
        )
        # RepanierAuthBackend requires a customer
        Customer.objects.create(user=cls.user, short_basket_name="LoginTest", may_order=True)

    def _get(self, next_url):
        self.client.login(username="client@example.com", password="x")
        return self.client.get("/fr/repanier/go_repanier/", data={"next": next_url})

    def test_external_next_is_rejected(self):
        response = self._get("https://evil.example.com/path?a=1")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")

    def test_same_origin_url_is_reduced_to_its_path(self):
        response = self._get("http://testserver/some/page?x=1")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/some/page?x=1")

    def test_relative_next_is_kept_untouched(self):
        response = self._get("/orders/next")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/orders/next")

    def test_no_next_falls_back_to_login_redirect_url(self):
        response = self._get("")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")

    def test_self_reference_is_caught_by_the_loop_guard(self):
        # Any go_repanier/?next=... whose target mentions go_repanier is
        # cut off by the admin_filter_middleware anti loop protection
        # before the view itself (bot protection, pre-existing).
        response = self._get("/fr/repanier/go_repanier/?next=/x&next=/y")
        self.assertEqual(response.status_code, 400)

    def test_duplicated_next_is_rejected_by_the_sanitizer(self):
        # Without the go_repanier trigger, the loop with several next=
        # falls back to the login redirect url.
        response = self._get("/some/page?next=/x&next=/y")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")

    def test_javascript_scheme_is_rejected(self):
        response = self._get("javascript:alert(1)")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")

    def test_query_only_target_keeps_the_default_page(self):
        # A target without a path (?flash=0) would redirect to the
        # current page: keep the login redirect url to avoid a loop.
        response = self._get("?flash=0")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")


# The real site must stay https only, whatever the local ini says:
# force the prod setting so this test also passes in DEV.
@override_settings(SECURE_SSL_REDIRECT=True)
class SslRedirectTest(TestCase):
    def test_http_requests_are_upgraded_to_https(self):
        # The next tests disable SECURE_SSL_REDIRECT only to observe what
        # the view computes; the real site must stay https only.
        response = self.client.get("/fr/repanier/go_repanier/", data={"next": "/x"})
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response["Location"].startswith("https://"))


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class ToolbarEditParamTest(TestCase):
    """The login of a superuser redirects with the toolbar edit mode
    on. Its url parameter used to be read through get_cms_setting,
    which crashed the login of every superuser on the sites whose cms
    version carries other defaults - the KeyError of the incident."""

    def _redirect_of(self, user, **overrides):
        with override_settings(**overrides):
            self.client.force_login(user=user)
            return self.client.get("/fr/repanier/go_repanier/", data={"next": "/next/page"})

    def test_the_superuser_redirect_carries_the_edit_param(self):
        boss = User.objects.create_superuser(
            username="boss@example.com", email="boss@example.com", password="x"
        )
        response = self._redirect_of(boss)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/next/page?edit")

    def test_an_overridden_edit_param_is_honored(self):
        boss = User.objects.create_superuser(
            username="boss@example.com", email="boss@example.com", password="x"
        )
        response = self._redirect_of(boss, CMS_TOOLBAR_URL__EDIT_ON="on")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/next/page?on")


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class LoginAttemptCounterTest(LoginCacheIsolationMixin, TestCase):
    """The attempt counter slows down guessing on a wrong password -
    it never locks a correct password out: an administrator resetting a
    password by hand does not run the mail reset flow, and no code
    path cleared the counter left behind by the failures."""

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.user = User.objects.create_user(
            username="locked@example.com", email="locked@example.com", password="right-password"
        )
        cls.customer = Customer.objects.create(
            user=cls.user, short_basket_name="Locked", may_order=True
        )
        # Four failed attempts left the account at the lock threshold
        Customer.objects.filter(id=cls.customer.id).update(login_attempt_counter=5)

    def _post_login(self, password):
        return self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": "locked@example.com", "password": password},
            follow=True,
        )

    def test_a_correct_password_opens_the_locked_account(self):
        response = self._post_login("right-password")
        # The login view redirects the customer: the session is his,
        # not the login screen again
        self.assertNotIn("go_repanier", response.request["PATH_INFO"])
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.login_attempt_counter, 0)

    def test_a_wrong_password_locks_a_legacy_counter(self):
        """The reset guidance of the old counter is gone: a wrong
        password on an account left above the threshold by the
        production incident locks the account for a quarter of an
        hour - and the owner is warned once."""
        Customer.objects.filter(id=self.customer.id).update(login_attempt_counter=5)
        response = self._post_login("wrong-password")
        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.login_locked_on)
        # The lock mail warns the owner and copies the site coordinator
        # - once per lock episode
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            {m.to[0] for m in mail.outbox},
            {"locked@example.com", settings.REPANIER_SETTINGS_COORDINATOR_EMAIL},
        )


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class LoginTemporaryLockTest(LoginCacheIsolationMixin, TestCase):
    """Three failed attempts close the account for a quarter of an
    hour, correct password included - the guesser waits, the
    legitimate user reads when the door reopens and receives one
    warning mail per lock episode."""

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.user = User.objects.create_user(
            username="toto@example.com", email="toto@example.com", password="right-password"
        )
        cls.customer = Customer.objects.create(
            user=cls.user, short_basket_name="Toto", may_order=True
        )

    def _post_login(self, password):
        return self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": "toto@example.com", "password": password},
            follow=True,
        )

    def _lock_message(self):
        # One single generic message for every failed sign in - a
        # distinct "locked" wording would tell an attacker that the
        # account exists (audit follow-up). The lock warning mail
        # informs the owner instead.
        from repanier.auth_backend import LOGIN_FAILURE_MESSAGE

        with override("fr"):
            return escape(str(LOGIN_FAILURE_MESSAGE))

    def _mail_to(self, email):
        return next(mail for mail in mail.outbox if mail.to == [email])

    def test_two_failures_stay_harmless(self):
        self._post_login("wrong-1")
        self._post_login("wrong-2")
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.login_attempt_counter, 2)
        self.assertIsNone(self.customer.login_locked_on)
        # The third attempt is the good one: the door opens
        response = self._post_login("right-password")
        self.assertNotIn("go_repanier", response.request["PATH_INFO"])
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.login_attempt_counter, 0)

    def test_the_third_failure_locks_and_mails_once(self):
        self._post_login("wrong-1")
        self._post_login("wrong-2")
        response = self._post_login("wrong-3")
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.login_locked_on)
        # The screen tells when the door reopens
        self.assertContains(response, self._lock_message())
        # The warning mail leaves once per lock episode, carrying the
        # caps lock guidance and the link to the password reset
        self.assertEqual(len(mail.outbox), 2)
        locked_mail = self._mail_to("toto@example.com")
        self.assertEqual(locked_mail.subject.count(settings.REPANIER_SETTINGS_GROUP_NAME), 1)
        # The coordinator reads who is concerned in the mail itself,
        # whichever recipient he looks at
        self.assertIn("toto@example.com", locked_mail.body)
        self.assertIn("/repanier/password_reset/", locked_mail.alternatives[0][0])
        self.assertNotIn("List-Unsubscribe", locked_mail.extra_headers)
        # The site coordinator receives a copy for context
        self.assertIn(
            "/repanier/password_reset/",
            self._mail_to(settings.REPANIER_SETTINGS_COORDINATOR_EMAIL)
            .alternatives[0][0],
        )
        # Transactional: an unsubscribed member is warned too
        Customer.objects.filter(id=self.customer.id).update(subscribe_to_email=False)
        mail.outbox.clear()
        # A fresh lock episode with the member now unsubscribed: the
        # warning leaves anyway - it is a security mail, not an
        # announcement. The cache is cleared so the per-hour mail
        # throttle of the first episode does not swallow this one.
        cache.clear()
        Customer.objects.filter(id=self.customer.id).update(
            login_locked_on=None, login_attempt_counter=0
        )
        self._post_login("wrong-1")
        self._post_login("wrong-2")
        self._post_login("wrong-3")
        self.assertEqual(len(mail.outbox), 2)
        self.assertIsNotNone(self._mail_to("toto@example.com"))

    def test_during_the_lock_even_the_correct_password_waits(self):
        self._post_login("wrong-1")
        self._post_login("wrong-2")
        self._post_login("wrong-3")
        self.assertEqual(len(mail.outbox), 2)
        self.customer.refresh_from_db()
        locked_on = self.customer.login_locked_on
        # The correct password bounces during the lock, without a new
        # mail and without growing anything
        response = self._post_login("right-password")
        self.assertContains(response, self._lock_message())
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.login_locked_on, locked_on)
        self.assertEqual(len(mail.outbox), 2)

    def test_the_lock_expires_and_the_door_reopens(self):
        self._post_login("wrong-1")
        self._post_login("wrong-2")
        self._post_login("wrong-3")
        # Sixteen minutes later: the counter and the lock are gone
        Customer.objects.filter(id=self.customer.id).update(
            login_locked_on=timezone.now() - timezone.timedelta(minutes=16)
        )
        response = self._post_login("right-password")
        self.assertNotIn("go_repanier", response.request["PATH_INFO"])
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.login_attempt_counter, 0)
        self.assertIsNone(self.customer.login_locked_on)

    def test_a_legacy_counter_locks_on_the_next_failure(self):
        """The production incident left counters above the threshold
        without any lock timestamp: the first new failure after the
        temporary lock chantier locks - and the owner is warned."""
        Customer.objects.filter(id=self.customer.id).update(login_attempt_counter=5)
        response = self._post_login("wrong-1")
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.login_locked_on)
        self.assertContains(response, self._lock_message())
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            {m.to[0] for m in mail.outbox},
            {"toto@example.com", settings.REPANIER_SETTINGS_COORDINATOR_EMAIL},
        )
        response = self._post_login("right-password")
        # The legacy customer with the correct password still enters -
        # until he fails once again, which is now locked
        # (the previous post locked the account)
        self.assertContains(response, self._lock_message())

    def test_a_warning_that_cannot_be_sent_reaches_the_admins(self):
        self._post_login("wrong-1")
        self._post_login("wrong-2")
        with patch(
            "repanier.auth_backend.RepanierEmail.send_email",
            side_effect=Exception("smtp down"),
        ):
            response = self._post_login("wrong-3")
        # The lock applies even when the warning cannot leave
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.login_locked_on)
        self.assertContains(response, self._lock_message())
        # No lock mail left, but the admins hold the failure report
        self.assertEqual(len(mail.outbox), 1)
        error_mail = mail.outbox[0]
        self.assertEqual(error_mail.to, [settings.ADMIN_EMAIL])
        self.assertIn("send_login_locked_email error", error_mail.subject)
        # The report says which member and which coordinator copy
        # were concerned
        self.assertIn("toto@example.com", error_mail.body)
        self.assertIn(settings.REPANIER_SETTINGS_COORDINATOR_EMAIL, error_mail.body)

    def test_a_warning_that_cannot_be_built_reaches_the_admins(self):
        self._post_login("wrong-1")
        self._post_login("wrong-2")
        with patch(
            "repanier.auth_backend.render_to_string",
            side_effect=Exception("template error"),
        ):
            self._post_login("wrong-3")
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.login_locked_on)
        # The fallback report still names the failed attempt
        self.assertEqual(len(mail.outbox), 1)
        error_mail = mail.outbox[0]
        self.assertEqual(error_mail.to, [settings.ADMIN_EMAIL])
        self.assertIn("send_login_locked_email error", error_mail.subject)
        self.assertIn("toto@example.com", error_mail.body)


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class EmailOnlySignInTest(LoginCacheIsolationMixin, TestCase):
    """The sign in happens with the e-mail address only: the long
    name, an identity displayed everywhere, never opens a door."""

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.user = User.objects.create_user(
            username="dupont@example.com",
            email="dupont@example.com",
            password="right-password",
            last_name="Dupont",
        )
        cls.customer = Customer.objects.create(
            user=cls.user, short_basket_name="Dupo", may_order=True
        )

    def _post_login(self, username):
        return self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": username, "password": "right-password"},
            follow=True,
        )

    def test_the_long_name_is_not_a_login(self):
        self._post_login("Dupont")
        # Nobody entered: the session carries no user
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_the_short_name_is_not_a_login_either(self):
        # The shape inherited from the CSV import: the username still
        # carries the short name. Falling back on the username at the
        # sign in would open his door through the name displayed in
        # his basket - the e-mail address stays the only key.
        imported = User.objects.create_user(
            username="Titi", email="titi@example.com", password="right-password"
        )
        Customer.objects.create(
            user=imported, short_basket_name="Titi", may_order=True
        )
        self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": "Titi", "password": "right-password"},
            follow=True,
        )
        self.assertNotIn("_auth_user_id", self.client.session)
        # ... while his e-mail opens his door normally
        self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": "titi@example.com", "password": "right-password"},
            follow=True,
        )
        self.assertIn("_auth_user_id", self.client.session)

    def test_the_superuser_opens_with_his_private_username(self):
        # The accounts without a customer profile - in practice the
        # superusers - keep a private door: their username, an
        # identifier never displayed anywhere. Their public e-mail
        # address provokes no guessing at the sign in screen.
        superuser = User.objects.create_user(
            username="pi", email="public-contact@example.com", password="right-password"
        )
        User.objects.filter(id=superuser.id).update(is_superuser=True)
        self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": "pi", "password": "right-password"},
            follow=True,
        )
        self.assertIn("_auth_user_id", self.client.session)

    def test_a_wrong_password_on_the_private_door_counts_per_username(self):
        # The private door leans on the same lock machinery as the
        # public one, but its counter lives in the shared cache, keyed
        # by username: the Configuration row stays out of it, so one
        # locked private door never locks the other ones.
        superuser = User.objects.create_user(
            username="pi", email="public-contact@example.com", password="right-password"
        )
        User.objects.filter(id=superuser.id).update(is_superuser=True)
        self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": "pi", "password": "wrong-password"},
            follow=True,
        )
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(cache.get("repanier:login:attempts:pi"), 1)
        self.assertIsNone(cache.get(_login_account_cache_keys("pi")[1]))
        configuration = Configuration.objects.first()
        self.assertEqual(configuration.login_attempt_counter, 0)
        self.assertIsNone(configuration.login_locked_on)

    def test_the_email_address_stays_the_only_key(self):
        self._post_login("dupont@example.com")
        self.assertIn("_auth_user_id", self.client.session)


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class AdminSignInNotificationTest(LoginCacheIsolationMixin, TestCase):
    """Every opening of a superuser session - whatever the door, the
    sign in form or /admin/ - leaves a short mail to the admins: the
    site, the account, the visible address, the moment. A connection
    of the admin is rare and sensitive: an odd hour warning is an
    alarm he can act on. A member connection leaves no admin mail.
    """

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.superuser = User.objects.create_user(
            username="pi", email="private-box@example.com", password="right-password"
        )
        User.objects.filter(id=cls.superuser.id).update(is_superuser=True)
        cls.member = User.objects.create_user(
            username="member@example.com",
            email="member@example.com",
            password="right-password",
        )
        Customer.objects.create(
            user=cls.member, short_basket_name="Membre", may_order=True
        )

    def _sign_in(self, username):
        return self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": username, "password": "right-password"},
            follow=True,
        )

    def test_each_superuser_sign_in_reaches_the_admins(self):
        self._sign_in("pi")
        admin_mails = [
            m for m in mail.outbox if settings.ADMIN_EMAIL in m.to
        ]
        self.assertEqual(len(admin_mails), 1)
        # The account and the site travel in the mail, so the admin
        # knows which door opened without asking anybody
        self.assertIn("pi", admin_mails[0].subject + admin_mails[0].body)

    def test_a_member_sign_in_leaves_no_admin_mail(self):
        self._sign_in("member@example.com")
        self.assertFalse(
            [m for m in mail.outbox if settings.ADMIN_EMAIL in m.to]
        )


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class SingleStaffRowLoginTest(LoginCacheIsolationMixin, TestCase):
    """The role chooser only appears when the member holds several
    active staff rows; with a single row the role is activated
    directly."""

    @classmethod
    def setUpTestData(cls):
        from repanier.models.staff import Staff

        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.user = User.objects.create_user(
            username="solo@example.com",
            email="solo@example.com",
            password="right-password",
        )
        cls.customer = Customer.objects.create(
            user=cls.user, short_basket_name="Solo", may_order=True
        )
        cls.staff = Staff.objects.create(
            customer_responsible=cls.customer,
            is_active=True,
            is_order_manager=True,
            long_name_v2="Solo role",
        )

    def test_single_staff_row_is_activated_without_chooser(self):
        response = self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": "solo@example.com", "password": "right-password"},
        )
        self.assertEqual(response.status_code, 302)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.as_staff_id, self.staff.id)


@override_settings(
    SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
)
class LoginLockoutHardeningTest(LoginCacheIsolationMixin, TestCase):
    """The lockout must not become a denial of service: the private
    doors (accounts without a customer profile) count per username in
    the shared cache - never in the Configuration row they used to
    share - the failures of one address are throttled per IP, and the
    warning mail leaves at most once per account per hour."""

    @classmethod
    def setUpTestData(cls):
        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )
        cls.pi = User.objects.create_user(
            username="pi", email="pi-box@example.com", password="right-password"
        )
        User.objects.filter(id=cls.pi.id).update(is_superuser=True)
        cls.pierre = User.objects.create_user(
            username="pierre", email="pierre-box@example.com", password="right-password"
        )
        User.objects.filter(id=cls.pierre.id).update(is_superuser=True)
        cls.user = User.objects.create_user(
            username="toto@example.com", email="toto@example.com", password="right-password"
        )
        cls.customer = Customer.objects.create(
            user=cls.user, short_basket_name="Toto", may_order=True
        )

    def _post_login(self, username, password):
        return self.client.post(
            "/fr/repanier/go_repanier/",
            data={"username": username, "password": password},
            follow=True,
        )

    def test_one_locked_private_door_never_locks_the_others(self):
        for attempt in ("wrong-1", "wrong-2", "wrong-3"):
            self._post_login("pi", attempt)
        # pi is locked, in his own cache keys only
        self.assertIsNotNone(cache.get(_login_account_cache_keys("pi")[1]))
        self.assertEqual(cache.get("repanier:login:attempts:pi"), 3)
        self.assertIsNone(cache.get(_login_account_cache_keys("pierre")[1]))
        # The Configuration row shared by the old code stays clean
        configuration = Configuration.objects.first()
        self.assertEqual(configuration.login_attempt_counter, 0)
        self.assertIsNone(configuration.login_locked_on)
        # pierre still opens his door with the correct password
        self._post_login("pierre", "right-password")
        self.assertIn("_auth_user_id", self.client.session)

    def test_a_locked_private_door_unlocks_after_its_timeout(self):
        # A private door (superuser) locks for 24 hours, not until the
        # next restart: a permanent lock on the admin account would be
        # a trivial denial of service (audit follow-up).
        for attempt in ("wrong-1", "wrong-2", "wrong-3"):
            self._post_login("pi", attempt)
        # Even the correct password bounces while the lock stands, with
        # the same generic message as every other failed sign in.
        from repanier.auth_backend import LOGIN_FAILURE_MESSAGE

        response = self._post_login("pi", "right-password")
        self.assertNotIn("_auth_user_id", self.client.session)
        with override("fr"):
            self.assertContains(response, escape(str(LOGIN_FAILURE_MESSAGE)))
        # After the 24-hour timeout the lock is gone: the door opens.
        _attempts_key, lock_key = _login_account_cache_keys("pi")
        cache.set(
            lock_key,
            timezone.now() - timezone.timedelta(hours=25),
            timeout=60,
        )
        self._post_login("pi", "right-password")
        self.assertIn("_auth_user_id", self.client.session)

    def test_every_invalid_sign_in_costs_the_random_delay(self):
        # Unknown address, wrong password, throttled address: the
        # same sleep runs on every invalid sign in, so the response
        # time never tells whether the account exists.
        self._post_login("nobody@example.com", "whatever")
        self.assertEqual(self.sleep_mock.call_count, 1)
        self._post_login("toto@example.com", "wrong-password")
        self.assertEqual(self.sleep_mock.call_count, 2)
        cache.set("repanier:login:ip:127.0.0.1", LOGIN_IP_MAX_ATTEMPTS, timeout=900)
        self._post_login("toto@example.com", "right-password")
        self.assertEqual(self.sleep_mock.call_count, 3)
        # A valid sign in costs no delay
        cache.delete("repanier:login:ip:127.0.0.1")
        self._post_login("toto@example.com", "right-password")
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(self.sleep_mock.call_count, 3)

    def test_the_ip_throttle_refuses_before_the_password(self):
        # The address already failed too often in this window: even a
        # correct password gets the generic refusal, and the account
        # counter is not touched.
        cache.set(
            "repanier:login:ip:127.0.0.1",
            LOGIN_IP_MAX_ATTEMPTS,
            timeout=900,
        )
        self._post_login("toto@example.com", "right-password")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.login_attempt_counter, 0)
        self.assertIsNone(self.customer.login_locked_on)

    def test_the_lock_mail_leaves_once_per_account_per_hour(self):
        for attempt in ("wrong-1", "wrong-2", "wrong-3"):
            self._post_login("toto@example.com", attempt)
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.login_locked_on)
        self.assertEqual(len(mail.outbox), 2)
        # A second lock episode within the hour: the account locks
        # again, but the warning mail does not leave twice.
        mail.outbox.clear()
        Customer.objects.filter(id=self.customer.id).update(
            login_locked_on=None, login_attempt_counter=0
        )
        for attempt in ("wrong-4", "wrong-5", "wrong-6"):
            self._post_login("toto@example.com", attempt)
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.login_locked_on)
        self.assertEqual(len(mail.outbox), 0)
