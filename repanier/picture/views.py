import os
from io import BytesIO

from PIL import Image
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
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

# The only destinations the picture widgets use: the upload_to path
# parameter is matched against this whitelist, never trusted as-is.
ALLOWED_UPLOAD_TO = frozenset(
    {"pictures", "customer", "product", "label", "permanence", "producer", "tmp"}
)

# Upload limits: a file bigger than this is rejected before Pillow even
# opens it (nginx already caps the request body at 3M), and an image
# whose header announces more pixels than this is rejected before the
# full decode - a decompression bomb never reaches image.load().
UPLOAD_MAX_BYTES = 3 * 1024 * 1024
UPLOAD_MAX_PIXELS = 4096 * 4096

# Per-user rate limit, counted in the shared file cache, per
# destination: encoding product sheets (product) needs headroom,
# a profile photo (customer) needs very little. One member cannot fill
# the disk with uploads, whatever the destination.
UPLOAD_MAX_PER_HOUR_BY_DESTINATION = {
    "customer": 5,
    "product": 100,
    "producer": 50,
    "permanence": 50,
    "label": 50,
    "pictures": 50,
    "tmp": 20,
}
UPLOAD_MAX_PER_HOUR_DEFAULT = 20
UPLOAD_WINDOW_SECONDS = 60 * 60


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

        # upload_to comes from the URL path: exactly one segment, from
        # the whitelist of the destinations the picture widgets use.
        segments = [s for s in (upload_to or "tmp").split("/") if s not in ("", ".")]
        if len(segments) != 1 or segments[0] not in ALLOWED_UPLOAD_TO:
            msg = "{}".format(_("Wrong upload destination."))
            return JsonResponse({"error": msg}, status=403)
        upload_to = segments[0]

        # Per-user rate limit, counted in the shared file cache, per
        # destination.
        max_uploads = UPLOAD_MAX_PER_HOUR_BY_DESTINATION.get(
            upload_to, UPLOAD_MAX_PER_HOUR_DEFAULT
        )
        upload_key = "repanier:upload:{}:{}".format(request.user.id, upload_to)
        uploads = cache.get(upload_key) or 0
        if uploads >= max_uploads:
            msg = "{}".format(_("Too many uploads, please try again later."))
            return JsonResponse({"error": msg}, status=403)
        cache.set(upload_key, uploads + 1, timeout=UPLOAD_WINDOW_SECONDS)

        disk = os.statvfs(settings.MEDIA_ROOT)
        if disk.f_blocks > 0 and ((disk.f_bfree + 1.0) / disk.f_blocks) < 0.2:
            msg = "{}".format(
                _(
                    "Please contact the administrator of the web server: there is not enough disk space."
                )
            )
            return JsonResponse({"error": msg}, status=403)
        file_ = form.cleaned_data["file"]

        # Reject an oversized file before Pillow even opens it.
        if file_.size > UPLOAD_MAX_BYTES:
            msg = "{}".format(_("The file size is too big."))
            return JsonResponse({"error": msg}, status=403)

        try:
            image = Image.open(file_)
        except Exception:
            msg = "{}".format(_("The system does not recognize the format."))
            return JsonResponse({"error": msg}, status=403)

        # The header alone gives the format and the dimensions: both are
        # checked BEFORE the full decode, so a decompression bomb is
        # refused without ever being decoded.
        extension = IMAGE_FORMAT_EXTENSIONS.get(image.format)
        if extension is None:
            msg = "{}".format(_("The system does not recognize the format."))
            return JsonResponse({"error": msg}, status=403)
        width, height = image.size
        if width * height > UPLOAD_MAX_PIXELS or width > size or height > size:
            msg = "{}".format(_("The file size is too big."))
            return JsonResponse({"error": msg}, status=403)

        try:
            image.load()  # full decode: rejects truncated / non-image content
        except Exception:
            msg = "{}".format(_("The system does not recognize the format."))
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
