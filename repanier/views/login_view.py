from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import REDIRECT_FIELD_NAME, login as auth_login
from django.contrib.auth.forms import AuthenticationForm
from django.http import HttpResponseRedirect
from django.shortcuts import resolve_url
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from repanier.auth_backend import RepanierAuthBackend
from repanier.const import EMPTY_STRING
from repanier.models.staff import Staff
from repanier.tools import sint, get_repanier_template_name


def _sanitize_redirect_url(redirect_to, request):
    """Réduit une cible de redirection fournie par le client à un chemin sûr.

    La cible (?next=...) est une donnée distante :
    - pas de boucle de redirection ni d'autoréférence anormale ;
    - seules les URL de même origine sont acceptées ;
    - la cible acceptée est reconstruite en chemin uniquement
      (path + query + fragment, sans scheme ni netloc) : la redirection
      ne peut jamais quitter le site ;
    - sinon retour vers LOGIN_REDIRECT_URL.
    """
    if not redirect_to or "go_repanier" in redirect_to or redirect_to.count("next=") > 1:
        return resolve_url(settings.LOGIN_REDIRECT_URL)

    if not url_has_allowed_host_and_scheme(
        url=redirect_to, allowed_hosts={request.get_host()}
    ):
        return resolve_url(settings.LOGIN_REDIRECT_URL)

    parts = urlsplit(redirect_to)
    if not parts.path:
        return resolve_url(settings.LOGIN_REDIRECT_URL)
    return urlunsplit(
        (EMPTY_STRING, EMPTY_STRING, parts.path, parts.query, parts.fragment)
    )


def _get_redirect_response(redirect_to, request):
    """Builds the login redirection, activating the edit mode of the
    CMS toolbar.

    The name of the url parameter is read from the Django settings
    chain directly: get_cms_setting prefixes the name it receives
    with CMS_ and then falls back on its own DEFAULTS table, whose
    keys moved between the cms versions serving the sites - a
    KeyError there broke the login of every superuser, and the table
    does not even carry the toolbar settings anymore in cms 5. The
    historical default of the setting, on every version, is "edit".
    """
    redirect_to = _sanitize_redirect_url(redirect_to, request)
    toolbar_param = getattr(settings, "CMS_TOOLBAR_URL__EDIT_ON", "edit")

    separator = "&" if "?" in redirect_to else "?"
    return HttpResponseRedirect(f"{redirect_to}{separator}{toolbar_param}")


@sensitive_post_parameters()
@csrf_protect
@never_cache
def login_view(
    request,
    redirect_field_name=REDIRECT_FIELD_NAME,
    authentication_form=AuthenticationForm,
    extra_context=None,
):
    """
    Displays the login form and handles the login action.
    """
    template_name = get_repanier_template_name("registration/login.html")
    redirect_to = request.POST.get(
        redirect_field_name, request.GET.get(redirect_field_name, EMPTY_STRING)
    )
    redirect_to = _sanitize_redirect_url(redirect_to, request)

    staff_responsibilities = None
    user = request.user
    # The extra sign-in links contributed by the installed extensions
    # (e.g. a federated door), rendered by the generic login_extra_links
    # block of the template.
    login_extra_links = []

    if request.method == "POST":
        form = authentication_form(request, data=request.POST)

        if form.is_valid():
            auth_login(request, form.get_user())
            user = request.user

            if user.is_authenticated:
                staff_qs = Staff.objects.filter(
                    customer_responsible_id=user.customer_id, is_active=True
                )
                if not staff_qs.exists():
                    return HttpResponseRedirect(redirect_to)

                if staff_qs.count() == 1:
                    # A single staff row: no role chooser, the role is
                    # activated directly.
                    RepanierAuthBackend.set_staff_right(
                        request=request, user=user, as_staff=staff_qs.first()
                    )
                    return _get_redirect_response(redirect_to, request)

                staff_responsibilities = staff_qs.all()
                # The staff member lands on the role chooser, which the
                # login template renders without the form: a fresh form
                # comes here, the invalid post below keeps its own.
                form = authentication_form(request)

    else:
        if user.is_authenticated:
            as_staff_id = sint(request.GET.get("as_id", 0))

            if as_staff_id == 0:
                if user.is_superuser:
                    return _get_redirect_response(redirect_to, request)
                return HttpResponseRedirect(redirect_to)

            as_staff = Staff.objects.filter(
                id=as_staff_id,
                customer_responsible_id=user.customer_id,
                is_active=True,
            ).first()

            if as_staff is None:
                return HttpResponseRedirect(redirect_to)

            RepanierAuthBackend.set_staff_right(
                request=request, user=user, as_staff=as_staff
            )
            return _get_redirect_response(redirect_to, request)

        # OIDC-style login hint: an extension (the passport door) forwards
        # the e-mail the member already typed on the target site, so he
        # does not have to type it again here.
        login_hint = (request.GET.get("login_hint") or EMPTY_STRING).strip()[:254]
        form = authentication_form(
            request, initial={"username": login_hint} if login_hint else None
        )

    if user.is_anonymous:
        from django.utils.safestring import mark_safe

        how_to_register = mark_safe(settings.REPANIER_SETTINGS_CONFIG.how_to_register_v2 or "")
        from repanier import extensions

        login_context = extensions.login_context(request)
        login_extra_links = login_context.get("login_extra_links", [])
    else:
        how_to_register = EMPTY_STRING

    context = {
        "form": form,
        redirect_field_name: redirect_to,
        "how_to_register": how_to_register,
        "staff_responsibilities": staff_responsibilities,
        "login_extra_links": login_extra_links,
    }
    if extra_context is not None:
        context.update(extra_context)

    return TemplateResponse(request, template_name, context)
