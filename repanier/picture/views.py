import os
import re
from io import BytesIO

from PIL import Image
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import HttpResponse, JsonResponse
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from repanier.tools import sint
from .const import SIZE_XS, SIZE_S, SIZE_M, SIZE_L
from .forms import FileForm

# Security fix, reported privately by Ugur Celik (ucsurf, https://uc.surf,
# 2026-12-25): this endpoint used to be reachable without authentication and
# stored the upload under the caller-supplied file extension, so a GIF/PNG
# polyglot named .html/.svg landed in MEDIA_ROOT and was served from
# MEDIA_URL as active content (stored XSS). Now: login required, upload_to
# restricted to safe path segments, the stored extension is derived from the
# image format detected by Pillow (never from the client file name), and the
# image is re-encoded through Pillow so no non-image bytes are ever stored.

# Image formats Pillow may detect, mapped to the stored extension. The
# client-supplied content type and file name extension are never trusted.
IMAGE_FORMAT_EXTENSIONS = {
    "PNG": ".png",
    "JPEG": ".jpg",
    "GIF": ".gif",
}

UPLOAD_TO_SEGMENT_RE = re.compile(r"[a-z0-9_-]+")


@require_POST
@login_required
@csrf_protect
def ajax_picture(request, upload_to=None, form_class=FileForm, size=SIZE_XS):
    form = form_class(request.POST, request.FILES)
    if form.is_valid():
        size = sint(size)
        if size not in [SIZE_XS, SIZE_S, SIZE_M, SIZE_L]:
            msg = "{}".format(_("Wrong picture size."))
            return JsonResponse({"error": msg}, status=403)

        # upload_to comes from the URL path: keep only plain, safe segments.
        segments = [s for s in (upload_to or "tmp").split("/") if s not in ("", ".")]
        if not segments or any(not UPLOAD_TO_SEGMENT_RE.fullmatch(s) for s in segments):
            msg = "{}".format(_("Wrong upload destination."))
            return JsonResponse({"error": msg}, status=403)
        upload_to = "/".join(segments)

        disk = os.statvfs(settings.MEDIA_ROOT)
        if disk.f_blocks > 0 and ((disk.f_bfree + 1.0) / disk.f_blocks) < 0.2:
            msg = "{}".format(
                _(
                    "Please contact the administrator of the web server: there is not enough disk space."
                )
            )
            return JsonResponse({"error": msg}, status=403)
        file_ = form.cleaned_data["file"]

        try:
            image = Image.open(file_)
            image.load()  # full decode: rejects truncated / non-image content
        except Exception:
            msg = "{}".format(_("The system does not recognize the format."))
            return JsonResponse({"error": msg}, status=403)

        extension = IMAGE_FORMAT_EXTENSIONS.get(image.format)
        if extension is None:
            msg = "{}".format(_("The system does not recognize the format."))
            return JsonResponse({"error": msg}, status=403)

        if image.size[0] > size or image.size[1] > size:
            msg = "{}".format(_("The file size is too big."))
            return JsonResponse({"error": msg}, status=403)

        # Re-encode through Pillow: only real image data is stored, any
        # trailing payload of a polyglot file is dropped.
        if image.format == "JPEG" and image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        buffer = BytesIO()
        image.save(buffer, format=image.format)

        file_name = os.path.splitext(file_.name)[0]
        safe_name = "{}{}".format(slugify(file_name) or "picture", extension)
        name = os.path.join(upload_to, safe_name)

        if default_storage.exists(name):
            msg = "{}".format(
                _(
                    "A picture with the same file name already exists. This picture will not replace it."
                )
            )
            return JsonResponse(
                {"url": default_storage.url(name), "filename": name, "msg": msg}
            )
        file_name = default_storage.save(name, ContentFile(buffer.getvalue()))
        url = default_storage.url(file_name)
        return JsonResponse({"url": url, "filename": file_name})

    return HttpResponse(status=403)
