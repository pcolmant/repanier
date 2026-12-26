import logging
import random
import time
import uuid

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from repanier.const import (
    DECIMAL_ZERO,
    DECIMAL_ONE,
    DECIMAL_THREE,
    EMPTY_STRING,
    AuthGroup,
)
from repanier.const import EmailNature
from repanier.email.email import RepanierEmail
from repanier.models import Customer
from repanier.tools import get_repanier_template_name

UserModel = get_user_model()

logger = logging.getLogger(__name__)

UserModel = get_user_model()

# The temporary lock of the sign in: three failed attempts lock the
# account for a quarter of an hour, correct password included. A blind
# guesser slows down to a few passwords per hour, a locked out
# legitimate user always knows when the door reopens.
LOGIN_LOCK_ATTEMPTS = DECIMAL_THREE
LOGIN_LOCK_MINUTES = 15
LOGIN_LOCK_WINDOW_SECONDS = LOGIN_LOCK_MINUTES * 60

# The per-IP throttle: failed attempts from one address are counted in
# the shared file cache, without touching any account state. Above
# this number within the lock window, the door answers the generic
# refusal even for a correct password - a blind guesser's address
# slows down, while the account-level lock stays the targeted guard.
LOGIN_IP_MAX_ATTEMPTS = 30

# One lock warning mail per account per hour at most: a guesser
# re-locking a known address every quarter of an hour must not mail
# the owner every quarter of an hour.
LOGIN_LOCK_MAIL_THROTTLE_SECONDS = 60 * 60

# Any invalid sign in - unknown address, wrong password, locked
# account, throttled address - costs the same random delay, so the
# response time never tells whether the account exists.
LOGIN_FAILURE_DELAY_MIN_SECONDS = 0.5
LOGIN_FAILURE_DELAY_SPREAD_SECONDS = 1.0

# The lock of a private door (superuser) carries no timer: its cache
# key embeds this boot id, so the lock is lifted by a restart of the
# application (a new boot id makes the old keys unreachable) and by
# nothing else. The TTL below is only a janitor for orphaned keys.
LOGIN_SUPERUSER_LOCK_TIMEOUT_SECONDS = 30 * 24 * 60 * 60
_BOOT_ID = uuid.uuid4().hex


def _login_failure_delay():
    return random.uniform(
        LOGIN_FAILURE_DELAY_MIN_SECONDS,
        LOGIN_FAILURE_DELAY_MIN_SECONDS + LOGIN_FAILURE_DELAY_SPREAD_SECONDS,
    )


def _login_account_cache_keys(username):
    """The attempt counter and the lock of an account without a
    customer profile (in practice a superuser) live in the shared
    file cache, per username: one private door locked by a guesser
    must never lock the other doors - the shared Configuration row
    the old code used did exactly that. The lock key embeds the boot
    id, so only an application restart lifts it."""
    return (
        "repanier:login:attempts:{}".format(username),
        "repanier:login:locked:{}:{}".format(_BOOT_ID, username),
    )


def _login_ip_cache_key(request):
    if request is None:
        return None
    ip = request.META.get("REMOTE_ADDR")
    if not ip:
        return None
    return "repanier:login:ip:{}".format(ip)


class RepanierAuthBackend(ModelBackend):
    def __init__(self, *args, **kwargs):
        super().__init__()

    def authenticate(self, request, username=None, password=None, **kwargs):
        # The per-IP throttle comes first: an address which already
        # failed too often in this window gets the generic refusal,
        # whatever the password - and no account state is touched.
        ip_key = _login_ip_cache_key(request)
        if ip_key is not None and (cache.get(ip_key) or 0) >= LOGIN_IP_MAX_ATTEMPTS:
            time.sleep(_login_failure_delay())
            return None
        # The sign in happens with the e-mail address only: the short
        # and long names display an identity, they never open a door.
        user_username = (
            UserModel.objects.filter(email__iexact=username).order_by("id").first()
        )
        if user_username is None:
            # The credential resolves no e-mail address. One private
            # door remains: the accounts without a customer profile -
            # in practice the superusers - may open their session with
            # their username, an identifier never displayed anywhere
            # and unknown to the public, unlike their e-mail address.
            # A member never enters through this door: his account
            # carries a customer profile, his key stays his e-mail
            # address - the imported short names stay closed.
            user_by_name = UserModel.objects.filter(username=username).first()
            if user_by_name is None or Customer.objects.filter(
                user_id=user_by_name.id
            ).exists():
                # Unknown credential: the same random delay as every
                # other invalid sign in, so the response time does not
                # tell whether the account exists.
                time.sleep(_login_failure_delay())
                return None
            user_username = user_by_name
        is_superuser = False
        customer = None
        login_attempt_counter = DECIMAL_ZERO
        login_locked_on = None
        username = user_username.username
        attempts_key = lock_key = None
        customer = Customer.objects.filter(user_id=user_username.id).first()
        if customer is None:
            is_superuser = True
            # No customer profile: the counter and the lock live in
            # the shared file cache, per username - never in the
            # Configuration row shared by every such account.
            attempts_key, lock_key = _login_account_cache_keys(username)
            login_attempt_counter = cache.get(attempts_key) or DECIMAL_ZERO
            login_locked_on = cache.get(lock_key)
        else:
            login_attempt_counter = customer.login_attempt_counter
            login_locked_on = customer.login_locked_on

        if login_locked_on is not None:
            if customer is None:
                # A private door (superuser) never unlocks on a timer:
                # the lock key embeds the boot id, so only a restart of
                # the application lifts it.
                time.sleep(_login_failure_delay())
                raise forms.ValidationError(
                    _(
                        "Your account is locked: the administrator must "
                        "restart the application to reopen it."
                    ),
                    code="login_lock",
                )
            locked_until = login_locked_on + timezone.timedelta(
                minutes=int(LOGIN_LOCK_MINUTES)
            )
            now = timezone.now()
            if now < locked_until:
                time.sleep(_login_failure_delay())
                # The temporary lock: three failed attempts closed the
                # account for a quarter of an hour, correct password
                # included - the guesser waits, the legitimate user sees
                # when the door reopens.
                minutes_left = int((locked_until - now).total_seconds() // 60) + 1
                raise forms.ValidationError(
                    _(
                        "Your account is locked after too many failed attempts: "
                        "try again in %(minutes)d minutes, or ask for a new password "
                        "right now."
                    )
                    % {"minutes": minutes_left},
                    code="login_lock",
                )
            # The lock expired: clean slate, the failed attempts of a
            # quarter hour ago do not poison the new episode.
            self._reset_attempts(customer, username)
            login_locked_on = None
            login_attempt_counter = DECIMAL_ZERO

        user = super().authenticate(request, username=username, password=password)
        if user is None:
            # Failed to log in: the same random delay as every other
            # invalid sign in, whatever the reason.
            time.sleep(_login_failure_delay())
            counter = login_attempt_counter + DECIMAL_ONE
            if customer is not None:
                # The lock engages on the third failed attempt - and
                # the warning mail leaves once per lock episode, not
                # once per attempt.
                Customer.objects.filter(id=customer.id).update(
                    login_attempt_counter=min(counter, 20),
                    **(
                        {"login_locked_on": timezone.now()}
                        if counter >= LOGIN_LOCK_ATTEMPTS and login_locked_on is None
                        else {}
                    ),
                )
            elif is_superuser:
                cache.set(
                    attempts_key, min(counter, 20), timeout=LOGIN_LOCK_WINDOW_SECONDS
                )
                if counter >= LOGIN_LOCK_ATTEMPTS and login_locked_on is None:
                    # No timer lifts this lock: the key embeds the boot
                    # id, so only a restart of the application reopens
                    # the door.
                    cache.set(
                        lock_key,
                        timezone.now(),
                        timeout=LOGIN_SUPERUSER_LOCK_TIMEOUT_SECONDS,
                    )
            if ip_key is not None:
                # The per-IP counter grows on every failure, account
                # state untouched: past the threshold the door answers
                # the generic refusal at the top of this method.
                cache.set(
                    ip_key,
                    (cache.get(ip_key) or 0) + 1,
                    timeout=LOGIN_LOCK_WINDOW_SECONDS,
                )
            if counter >= LOGIN_LOCK_ATTEMPTS:
                if login_locked_on is None:
                    self._warn_account_owner(user_username)
                raise forms.ValidationError(
                    _(
                        "Your account is locked after too many failed attempts: "
                        "try again in %(minutes)d minutes, or ask for a new password "
                        "right now."
                    )
                    % {"minutes": int(LOGIN_LOCK_MINUTES)},
                    code="login_lock",
                )
        else:
            # The password is correct: an authentication that succeeds
            # proves the credentials, whatever the failures that came
            # before. The counter exists to slow down guessing on a
            # wrong password, and the reset flows are not the only
            # path that proves an identity - an administrator resetting
            # a password by hand is one too. Locking a correct password
            # out trapped the customers in a login loop, with no code
            # path left to lift the lock.
            self._reset_attempts(customer, username)
            return self.get_user(user.id)

    def _reset_attempts(self, customer, username=None):
        if customer is not None and (
            customer.login_attempt_counter > DECIMAL_ZERO
            or customer.login_locked_on is not None
        ):
            Customer.objects.filter(id=customer.id).update(
                login_attempt_counter=DECIMAL_ZERO, login_locked_on=None
            )
        elif customer is None and username:
            attempts_key, lock_key = _login_account_cache_keys(username)
            cache.delete(attempts_key)
            cache.delete(lock_key)

    def _warn_account_owner(self, user):
        """One mail per lock episode: the account owner must know that
        something strange is happening - a forgotten password with caps
        lock on, or someone else trying the door. The site coordinator
        receives a copy, so a dormant account asking for help or a
        complaining member arrives with the context already in the
        mailbox."""
        email = None
        to_email = None
        try:
            if user is None:
                return
            to_email = user.email
            if not to_email:
                return
            # One warning mail per account per hour at most: an
            # attacker re-locking a known address every quarter of an
            # hour must not mail the owner every quarter of an hour.
            mail_key = "repanier:login:lockmail:{}".format(user.id or user.username)
            if not cache.add(mail_key, True, timeout=LOGIN_LOCK_MAIL_THROTTLE_SECONDS):
                return
            html_body = render_to_string(
                get_repanier_template_name("registration/login_locked_email.html"),
                {
                    "group_name": settings.REPANIER_SETTINGS_GROUP_NAME,
                    "site_name": settings.REPANIER_SETTINGS_GROUP_NAME,
                    "customer_email": to_email,
                    "login_lock_minutes": int(LOGIN_LOCK_MINUTES),
                    "password_reset_url": "https://{}{}".format(
                        settings.ALLOWED_HOSTS[0],
                        reverse("repanier:password_reset"),
                    ),
                },
            )
            email = RepanierEmail(
                email_nature=EmailNature.LOGIN_LOCK,
                subject="{} - {}".format(
                    settings.REPANIER_SETTINGS_GROUP_NAME,
                    _("Your account is temporarily locked"),
                ),
                html_body=html_body,
                to=[to_email],
                cc=[settings.REPANIER_SETTINGS_COORDINATOR_EMAIL],
                show_customer_may_unsubscribe=False,
                send_even_if_unsubscribed=True,
            )
            email.send_email()
        except Exception as error:
            logger.error("send_login_locked_email error : {}".format(error))
            # A lock warning that reaches neither the member nor the
            # coordinator must at least reach the admins: the same
            # failure report as the other mails of Repanier.
            try:
                if email is None:
                    # The mail itself could not be built: an empty
                    # RepanierEmail still carries the failed attempt -
                    # recipient and coordinator copy - in its report.
                    email = RepanierEmail(
                        email_nature=EmailNature.LOGIN_LOCK,
                        subject=_("Your account is temporarily locked"),
                        html_body=EMPTY_STRING,
                        to=[to_email or EMPTY_STRING],
                        cc=[settings.REPANIER_SETTINGS_COORDINATOR_EMAIL],
                    )
                email._send_error("send_login_locked_email error", error)
            except Exception as nested_error:
                logger.error(
                    "send_login_locked_email error report error : {}".format(
                        nested_error
                    )
                )

    @classmethod
    def sync_user_groups(cls, user, as_staff):
        """Derive the auth groups of ``user`` from the staff role flags.

        Called at staff login (set_staff_right) and on every Staff save
        (repanier.signals.staff.staff_post_save), so a role change takes
        effect immediately without waiting for the next login. Tolerates
        missing groups (fresh or test database). Only touches the m2m
        groups: no user.save() here.

        Role -> group mapping (see Configuration.init_repanier_group):
        - webmaster: every member of the management team (CMS access);
        - repanier_admin: is_repanier_admin (full repanier + staff editing);
        - repanier: is_order_manager / is_invoice_manager (coordination);
        - repanier_products: is_product_manager (producer/product catalog).
        """
        webmaster_group = Group.objects.filter(name=AuthGroup.WEBMASTER).first()
        user.groups.clear()
        # Every member of the management team gets the CMS (webmaster
        # group): the webmaster role is no longer a separate choice.
        if webmaster_group is not None:
            user.groups.add(webmaster_group)
        if as_staff is None:
            return
        if as_staff.is_repanier_admin:
            group_name = AuthGroup.REPANIER_ADMIN
        elif as_staff.is_order_manager or as_staff.is_invoice_manager:
            group_name = AuthGroup.REPANIER
        else:
            group_name = None
        if group_name is not None:
            group = Group.objects.filter(name=group_name).first()
            if group is not None:
                user.groups.add(group)
        if as_staff.is_product_manager:
            products_group = Group.objects.filter(name=AuthGroup.REPANIER_PRODUCTS).first()
            if products_group is not None:
                user.groups.add(products_group)

    @classmethod
    def set_staff_right(cls, request, user=None, as_staff=None):
        auth_logout(request)
        Customer.objects.filter(user_id=user.id).update(as_staff=as_staff)
        user.is_staff = True
        cls.sync_user_groups(user, as_staff)
        user.save()
        auth_login(request, user)

    @classmethod
    def remove_staff_right(cls, user=None):
        if user is not None:
            is_customer_as_staff = Customer.objects.filter(
                user_id=user.id, as_staff__isnull=False
            ).exists()
            if is_customer_as_staff:
                Customer.objects.filter(user_id=user.id).update(as_staff=None)
                user.is_staff = False
                user.groups.clear()
                user.save()
                RepanierAuthBackend.set_user_right(
                    user=user, is_superuser=False, staff=None, customer=user.customer
                )

    @classmethod
    def set_user_right(cls, user, is_superuser, customer, staff):
        if is_superuser:
            user.is_order_manager = True
            user.is_invoice_manager = True
            user.is_repanier_admin = True
            user.is_repanier_staff = True
            user.is_webmaster = True
            user.is_product_manager = True
            user.customer_id = None
            user.staff_id = None
            user.subscribe_to_email = True
        else:
            if staff is None:
                user.is_order_manager = False
                user.is_invoice_manager = False
                user.is_repanier_admin = False
                user.is_repanier_staff = False
                user.is_webmaster = False
                user.is_product_manager = False
                user.customer_id = customer.id
                user.staff_id = None
                user.subscribe_to_email = customer.subscribe_to_email
            else:
                user.is_order_manager = (
                    staff.is_order_manager or staff.is_repanier_admin
                )
                user.is_invoice_manager = (
                    staff.is_invoice_manager or staff.is_repanier_admin
                )
                user.is_repanier_admin = staff.is_repanier_admin
                user.is_repanier_staff = (
                    user.is_order_manager or user.is_invoice_manager
                )
                user.is_webmaster = True  # every staff member, see set_staff_right
                user.is_product_manager = (
                    staff.is_product_manager or staff.is_repanier_admin
                )
                user.staff_id = staff.id
                user.subscribe_to_email = True
                if customer is None:
                    user.customer_id = staff.customer_responsible_id
                else:
                    user.customer_id = customer.id

    def get_user(self, user_id):
        # No instance cache: django.contrib.auth.load_backend keeps one
        # backend instance per process, so a cached user would go stale when
        # the staff rights change (and leak across tests). The user, its
        # customer and the staff profile are fetched fresh on every call,
        # in two queries thanks to select_related.
        user = (
            UserModel.objects.filter(pk=user_id)
            .only("id", "password", "is_staff", "is_superuser")
            .first()
        )
        if user is None:
            return None
        if user.is_superuser:
            RepanierAuthBackend.set_user_right(
                user=user, is_superuser=True, staff=None, customer=None
            )
            return user
        customer = (
            Customer.objects.filter(user_id=user.id)
            .select_related("as_staff")
            .only(
                "id",
                "is_active",
                "as_staff",
                "subscribe_to_email",
                "as_staff__id",
                "as_staff__is_active",
                "as_staff__is_order_manager",
                "as_staff__is_invoice_manager",
                "as_staff__is_repanier_admin",
                "as_staff__is_product_manager",
            )
            .first()
        )
        if customer is None or not customer.is_active:
            return None
        staff = customer.as_staff  # joined by select_related, no extra query
        if customer.as_staff_id is not None and (staff is None or not staff.is_active):
            return None
        RepanierAuthBackend.set_user_right(
            user=user,
            is_superuser=False,
            staff=staff,
            customer=customer,
        )
        return user


def may_manage_invoices(user):
    """Invoice-manager level access.

    The financial screens (member/producer invoices, member balances, bank
    movements, accounting exports and their downloads) are reserved to the
    invoice manager. The Repanier administrator flag implies the invoice
    manager flag (see RepanierAuthBackend.set_user_right); the Django
    superuser has every right.
    """
    return bool(user.is_superuser or getattr(user, "is_invoice_manager", False))
