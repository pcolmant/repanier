import logging
import re
import threading
from urllib.parse import parse_qsl

from django.conf import settings as django_settings
from django.http import HttpResponseBadRequest, QueryDict
from django.utils.http import urlencode

from repanier.const import EMPTY_STRING

threading_local = threading.local()

# Expression régulière pré-compilée pour détecter les boucles de redirection (ex: go_repanier en boucle ou empilement de next=)
REDIRECT_LOOP_PATTERN = re.compile(r"go_repanier|next=.*next=|%2Fgo_repanier", re.IGNORECASE)


def _set_request(request):
    threading_local.repanier_request = request


def get_request():
    return getattr(threading_local, "repanier_request", None)


def set_threading_local(name, value):
    repanier_local = getattr(threading_local, "repanier_local", None)
    if repanier_local is None:
        threading_local.repanier_local = {}
    threading_local.repanier_local[name] = value


def get_threading_local(name, default_value=None):
    repanier_local = getattr(threading_local, "repanier_local", {})
    return repanier_local.get(name, default_value)


def _set_filters(request):
    qs = request.META["QUERY_STRING"]
    if qs:
        if "_changelist_filters=" in qs:
            query_dict = QueryDict(qs)
            repanier_filters = query_dict["_changelist_filters"]
        else:
            repanier_filters = qs
    else:
        repanier_filters = ""
    threading_local.repanier_filters = repanier_filters


def _get_filters():
    return getattr(threading_local, "repanier_filters", "")


def get_preserved_filters():
    filters = _get_filters()
    return urlencode({"_changelist_filters": filters}) if filters else ""


def get_preserved_filters_as_dict():
    filters_as_dict = QueryDict(_get_filters(), mutable=True)
    return filters_as_dict


def get_preserved_filters_from_dict(filters_as_dict):
    return (
        urlencode({"_changelist_filters": filters_as_dict.urlencode()})
        if filters_as_dict
        else ""
    )


def get_query_preserved_filters():
    filters = get_preserved_filters()
    return "?{}".format(filters) if filters else ""


def get_query_filters():
    filters = _get_filters()
    return "?{}".format(filters) if filters else ""


def add_filter(path):
    return "{}{}".format(path, get_query_preserved_filters())


def get_request_params():
    params_inside_filters = dict(parse_qsl(_get_filters()))
    params_inside_url = get_request().resolver_match.kwargs
    params = params_inside_filters | params_inside_url
    return params


def is_ajax():
    request = get_request()
    return request.META.get("HTTP_X_REQUESTED_WITH") == "XMLHttpRequest"


def admin_filter_middleware(get_response):
    # One-time configuration and initialization.

    def middleware(request):
        # Protection anti-boucle de redirection optimisée (pour les bots sur go_repanier)
        if "go_repanier" in request.path:
            query_string = request.META.get("QUERY_STRING", "")
            if REDIRECT_LOOP_PATTERN.search(query_string):
                return HttpResponseBadRequest("Malformed redirect loop detected.")

        _set_request(request)
        user = getattr(request, "user", None)
        if user is not None and user.is_staff:
            _set_filters(request)

        response = get_response(request)

        return response

    return middleware


def repanier_language_middleware(get_response):
    """Every opening of a member session - a sign in by hand or a door
    opened by an extension - plants the language of the member as a
    host-only cookie: each site keeps its own, and a member registered
    by an extension keeps the language copied from his home site. A
    language this site does not run changes nothing: the CMS and the
    browser stay in charge, the fallback of the site applies."""

    def middleware(request):
        was_authenticated = request.user.is_authenticated
        response = get_response(request)
        try:
            if (
                request.user.is_authenticated
                and not was_authenticated
                and not request.user.is_superuser
                and not request.user.is_staff
            ):
                from repanier.models.customer import Customer

                customer = (
                    Customer.objects.filter(
                        user_id=request.user.id, is_group=False, is_active=True
                    )
                    .only("language")
                    .first()
                )
                if customer is not None:
                    language = (customer.language or EMPTY_STRING).strip()
                    if language and language in dict(django_settings.LANGUAGES):
                        response.set_cookie(
                            django_settings.LANGUAGE_COOKIE_NAME,
                            language,
                            max_age=10 * 365 * 24 * 60 * 60,
                        )
        except Exception as error:
            # A language cookie problem never blocks the response.
            logging.getLogger("repanier.middleware").error(
                "repanier language cookie error : {}".format(error)
            )
        return response

    return middleware


def extension_middleware(get_response):
    """The generic dispatcher of the extension middlewares: the
    classes contributed by the installed extensions (the
    ``repanier_middleware`` attribute of their AppConfig, dotted
    paths to ``MiddlewareMixin``-style classes) are chained here, in
    INSTALLED_APPS order. The core ``MIDDLEWARE`` setting carries this
    single entry; the extensions declare their own middleware, the
    core never names them."""
    from repanier.extensions import extension_middlewares

    handler = get_response
    for middleware_class in reversed(extension_middlewares()):
        handler = middleware_class(handler)

    def middleware(request):
        return handler(request)

    return middleware
