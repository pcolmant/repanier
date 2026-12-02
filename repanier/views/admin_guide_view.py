from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from repanier.tools import get_repanier_template_name

ADMIN_GUIDE_LANGS = ("fr", "nl", "de", "en", "es", "it")


@staff_member_required
@never_cache
def admin_guide_view(request, lang="fr"):
    if lang not in ADMIN_GUIDE_LANGS:
        raise Http404
    template_name = get_repanier_template_name(f"admin_guide_{lang}.html")
    return render(request, template_name, {"guide_lang": lang, "guide_langs": ADMIN_GUIDE_LANGS})
