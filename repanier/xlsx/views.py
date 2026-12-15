from urllib.parse import quote

from django.contrib import messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.http import HttpResponseRedirect, QueryDict
from django.shortcuts import render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from repanier.const import EMPTY_STRING


def import_xslx_view(
    admin_ui,
    admin,
    request,
    obj,
    sub_title,
    handle_uploaded_file,
    action,
    form_klass,
):
    """
    View for handling Excel file uploads in Django admin.

    Displays a form for uploading Excel files and processes the upload
    using the provided handle_uploaded_file function.

    Args:
        admin_ui: Django admin interface instance.
        admin: Admin model instance.
        request: Django HTTP request object.
        obj: Object being edited in the admin.
        sub_title: Subtitle for the upload form.
        handle_uploaded_file: Function to process the uploaded file.
            Signature: (request, obj, file_to_import, producer, invoice_reference) -> (error, error_msg)
        action: Admin action name.
        form_klass: Form class for the upload form.

    Returns:
        HttpResponseRedirect: Redirects to the current path after processing.
    """
    def _safe_next(value):
        if value and url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()}):
            return value
        return None

    next_url = _safe_next(request.POST.get("next")) or _safe_next(request.GET.get("next"))
    if not next_url:
        filters = request.GET.get("_changelist_filters")
        if filters:
            next_url = _safe_next(QueryDict(filters).get("next"))

    if "cancel" in request.POST:
        if next_url:
            return HttpResponseRedirect(next_url)
        return HttpResponseRedirect(request.get_full_path())

    if "apply" in request.POST:
        form = form_klass(request.POST, request.FILES)
        if form.is_valid():
            file_to_import = request.FILES["file_to_import"]
            filename = (file_to_import.name or "")
            filename_lower = filename.lower()
            # Accept both .xlsx and .xls extensions
            has_valid_extension = filename_lower.endswith(".xlsx") or filename_lower.endswith(".xls")
            has_valid_size = 0 < (file_to_import.size or 0) <= 1000000
            if has_valid_extension and has_valid_size:
                producer = form.cleaned_data.get("producer")
                invoice_reference = form.cleaned_data.get(
                    "invoice_reference", EMPTY_STRING
                )
                try:
                    error, error_msg = handle_uploaded_file(
                        request, obj, file_to_import, producer, invoice_reference
                    )
                except Exception:
                    error, error_msg = True, _("Invalid or unreadable Excel file.")
                if error:
                    if error_msg is None:
                        admin_ui.message_user(
                            request,
                            _("Error when importing {} : Content not valid.").format(
                                filename
                            ),
                            level=messages.WARNING,
                        )
                    else:
                        admin_ui.message_user(
                            request,
                            _("Error when importing %(file_name)s : %(error_msg)s")
                            % {
                                "file_name": filename,
                                "error_msg": error_msg,
                            },
                            level=messages.ERROR,
                        )
                else:
                    admin_ui.message_user(
                        request,
                        _("Successfully imported {}.").format(filename),
                    )
                    if next_url:
                        return HttpResponseRedirect(next_url)
                    full_path = request.get_full_path()
                    split_path = full_path.split("/")
                    if len(split_path) > 5:
                        return HttpResponseRedirect("/".join(split_path[:5]))
                    return HttpResponseRedirect(full_path)
            else:
                admin_ui.message_user(
                    request,
                    _(
                        "Error when importing {} : File size must be <= 1 Mb and extension must be .xlsx or .xls"
                    ).format(filename),
                    level=messages.ERROR,
                )
        else:
            admin_ui.message_user(
                request, _("No file to import."), level=messages.WARNING
            )
        redirect_url = request.get_full_path()
        if next_url and "next=" not in redirect_url and "next%3D" not in redirect_url:
            sep = "&" if "?" in redirect_url else "?"
            redirect_url = "{}{}next={}".format(redirect_url, sep, quote(next_url))
        return HttpResponseRedirect(redirect_url)
    form = form_klass(
        initial={"_selected_action": request.POST.getlist(ACTION_CHECKBOX_NAME)}
    )
    return render(
        request,
        form.template,
        {
            "sub_title": sub_title,
            "object": obj,
            "form": form,
            "action": action,
            "action_checkbox_name": ACTION_CHECKBOX_NAME,
            "next": next_url or "",
        },
    )
