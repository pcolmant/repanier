from django.http import HttpResponseRedirect


class PerPageAdminMixin:
    per_page_choices = [25, 50, 100, 200]
    per_page_default = 50
    per_page_session_key = None
    per_page_change_list_template = None

    def get_per_page_session_key(self):
        return self.per_page_session_key or f"{self.model._meta.app_label}_{self.model._meta.model_name}_per_page"

    def changelist_view(self, request, extra_context=None):
        if self.per_page_change_list_template:
            self.change_list_template = self.per_page_change_list_template
        allowed = self.per_page_choices
        session_key = self.get_per_page_session_key()
        per_page = request.GET.get("per_page")
        if per_page is not None:
            q = request.GET.copy()
            q.pop("per_page", None)
            q.pop("all", None)
            try:
                value = int(per_page)
                if value in allowed:
                    request.session[session_key] = value
            except (TypeError, ValueError):
                pass
            url = request.path
            qs = q.urlencode()
            return HttpResponseRedirect(f"{url}?{qs}" if qs else url)
        self.list_per_page = request.session.get(session_key, self.per_page_default)
        if self.list_per_page not in allowed:
            self.list_per_page = self.per_page_default
        extra_context = extra_context or {}
        extra_context["admin_per_page_choices"] = allowed
        extra_context["admin_per_page_current"] = self.list_per_page
        return super().changelist_view(request, extra_context=extra_context)
