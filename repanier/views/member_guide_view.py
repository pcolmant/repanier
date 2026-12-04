from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.utils.translation import get_language
from django.views.decorators.cache import never_cache

from repanier.apps import REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO
from repanier.accounting_policy import AccountingPolicy
from repanier.tools import get_repanier_template_name

MEMBER_GUIDE_LANGS = ("fr", "nl", "de", "en", "es", "it")


@never_cache
def member_guide_view(request, lang=None):
    if lang is None:
        lang = (get_language() or "fr").split("-")[0].lower()
    if lang not in MEMBER_GUIDE_LANGS:
        lang = "en"
    template_name = get_repanier_template_name(f"member_guide_{lang}.html")
    return render(
        request,
        template_name,
        {
            "guide_lang": lang,
            "guide_langs": MEMBER_GUIDE_LANGS,
            "display_who_is_who": REPANIER_SETTINGS_DISPLAY_WHO_IS_WHO,
            "is_internal_bank": AccountingPolicy.is_internal_bank(),
        },
    )
