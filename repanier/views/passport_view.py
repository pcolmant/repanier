# The profile endpoint of the Repanier passport: the home site of a
# member answers - server to server, never in a browser - the profile
# another site of the family needs to register him. Only a site
# holding the shared family key can ask, and only an active member
# profile travels: group, staff, superuser and locked accounts stay
# out. Everything answers 404, the endpoint never confirms whether an
# account exists.

import json
import logging

from django.core import signing
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from repanier.const import EMPTY_STRING
from repanier.middleware import _passport_user
from repanier.passport_network import (
    PASSPORT_NETWORK_MAX_AGE,
    SUBDOMAIN_PATTERN,
    get_network_signer,
)

passport_logger = logging.getLogger("repanier.passport")

PROFILE_FIELDS = [
    "short_basket_name",
    "long_basket_name",
    "language",
    "phone1",
    "phone2",
    "bank_account1",
    "bank_account2",
    "address",
    "city",
    "may_order",
]


def _profile_of(customer):
    profile = {"email": customer.user.email.strip().lower()}
    for field in PROFILE_FIELDS:
        value = getattr(customer, field)
        profile[field] = value if value is not None else EMPTY_STRING
    return profile


def _profile_not_found():
    return HttpResponse("Not found.", status=404)


@csrf_exempt
@require_http_methods(["POST"])
def passport_profile_view(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return _profile_not_found()
    token = (payload.get("token") or EMPTY_STRING).strip()
    try:
        value = get_network_signer().unsign(token, max_age=PASSPORT_NETWORK_MAX_AGE)
    except signing.BadSignature:
        return _profile_not_found()
    email, _separator, caller = value.partition("|")
    email = email.strip().lower()
    # The caller segment of the token is self-asserted by the key
    # holder (the family key is the authority - per-site credentials
    # are the follow-up hardening), but it must name a site of the
    # family, not a free-form label: personal data leaving the site
    # deserves a truthful trail - who asked for whose profile, when.
    caller = caller.strip().lower()
    if not caller or not SUBDOMAIN_PATTERN.match(caller):
        return _profile_not_found()
    user = _passport_user(email)
    if user is None:
        # The account does not exist, or the passport may not open it
        # (group, staff, superuser, lock, inactive, anonymized): the
        # endpoint tells nothing, it only answers the profiles it may
        # answer.
        return _profile_not_found()
    from repanier.models.customer import Customer

    customer = Customer.objects.filter(user_id=user.id).first()
    if customer is None:
        return _profile_not_found()
    profile = _profile_of(customer)
    passport_logger.info(
        "repanier passport : profile of {} exported to [{}]".format(email, caller)
    )
    return JsonResponse(
        {"passport_profile": get_network_signer().sign(json.dumps(profile))}
    )


@csrf_exempt
@require_http_methods(["POST"])
def passport_verify_view(request):
    """The answer of a home site to the family routine: is this
    e-mail still an active member here? The question travels signed
    with the family key, and the answer always comes signed too -
    even the negative one: a site which answers never says why, and
    a site which stays silent (network, wrong key, refused token)
    is never confused with a site which says no."""
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return _profile_not_found()
    token = (payload.get("token") or EMPTY_STRING).strip()
    try:
        value = get_network_signer().unsign(token, max_age=PASSPORT_NETWORK_MAX_AGE)
    except signing.BadSignature:
        return _profile_not_found()
    email, _separator, caller = value.partition("|")
    email = email.strip().lower()
    caller = caller.strip().lower()
    if not email:
        return _profile_not_found()
    # Same rule as the profile endpoint: the caller must name a site
    # of the family.
    if not caller or not SUBDOMAIN_PATTERN.match(caller):
        return _profile_not_found()
    user = _passport_user(email)
    answer = json.dumps({"member": user is not None})
    return JsonResponse(
        {"passport_member": get_network_signer().sign(answer)}
    )
