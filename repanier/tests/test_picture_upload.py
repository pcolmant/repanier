"""Regression tests for the ajax_picture upload endpoint.

Security fix reported privately by Ugur Celik (ucsurf, https://uc.surf,
2026-12-25): the endpoint must require authentication, must never store the
caller-supplied file extension, and must never store non-image bytes
(polyglot GIF89a + <script> named .html used to be saved verbatim into
MEDIA_ROOT and served from MEDIA_URL as active content).
"""
import io
import tempfile

from PIL import Image
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.functional import empty

from repanier.tests.test_admin_permissions import create_member


def make_gif(extra=b""):
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buf, format="GIF")
    return buf.getvalue() + extra


@override_settings(
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class AjaxPictureUploadTest(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="repanier-test-media-")
        media_override = override_settings(MEDIA_ROOT=self.tmp)
        media_override.enable()
        self.addCleanup(media_override.disable)
        # FileSystemStorage caches location/base_location: force a fresh
        # storage instance so it picks up the overridden MEDIA_ROOT.
        default_storage._wrapped = empty
        self.addCleanup(self._reset_storage)
        self.member = create_member("pic@example.com")
        self.client.force_login(self.member)
        self.url = reverse("repanier:ajax_picture", args=["pictures", 48])

    def _reset_storage(self):
        default_storage._wrapped = empty

    def test_anonymous_cannot_upload(self):
        self.client.logout()
        resp = self.client.post(
            self.url,
            {"file": SimpleUploadedFile("a.gif", make_gif(), content_type="image/gif")},
        )
        # login_required redirects to the login page
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(default_storage.exists("pictures/a.gif"))

    def test_polyglot_with_html_extension_is_neutralized(self):
        # A GIF polyglot named poc.html is detected as GIF by Pillow: it is
        # stored under the format-derived .gif extension, re-encoded, and the
        # trailing script never reaches the disk. No .html is ever stored.
        polyglot = make_gif(extra=b"<script>alert(1)</script>")
        resp = self.client.post(
            self.url,
            {
                "file": SimpleUploadedFile(
                    "poc.html", polyglot, content_type="image/gif"
                )
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["filename"].endswith(".gif"))
        self.assertFalse(default_storage.exists("pictures/poc.html"))
        with default_storage.open(data["filename"], "rb") as f:
            self.assertNotIn(b"<script>", f.read())

    def test_non_allowlisted_image_format_is_rejected(self):
        buf = io.BytesIO()
        Image.new("RGB", (10, 10), "blue").save(buf, format="BMP")
        resp = self.client.post(
            self.url,
            {
                "file": SimpleUploadedFile(
                    "pic.bmp", buf.getvalue(), content_type="image/bmp"
                )
            },
        )
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(default_storage.exists("pictures/pic.bmp"))

    def test_non_image_content_is_rejected(self):
        resp = self.client.post(
            self.url,
            {
                "file": SimpleUploadedFile(
                    "fake.gif", b"this is not an image", content_type="image/gif"
                )
            },
        )
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(default_storage.exists("pictures/fake.gif"))

    def test_valid_gif_is_stored_reencoded_without_the_trailing_payload(self):
        polyglot = make_gif(extra=b"<script>alert(1)</script>")
        resp = self.client.post(
            self.url,
            {
                "file": SimpleUploadedFile(
                    "avatar.gif", polyglot, content_type="image/gif"
                )
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        # The stored extension comes from the detected image format,
        # never from the client file name.
        self.assertTrue(data["filename"].endswith(".gif"))
        with default_storage.open(data["filename"], "rb") as f:
            stored = f.read()
        # Re-encoded through Pillow: the trailing script is gone and the
        # stored file is still a valid image.
        self.assertNotIn(b"<script>", stored)
        Image.open(io.BytesIO(stored)).load()

    def test_upload_to_path_traversal_is_rejected(self):
        url = reverse("repanier:ajax_picture", args=["..", 48])
        resp = self.client.post(
            url,
            {"file": SimpleUploadedFile("a.gif", make_gif(), content_type="image/gif")},
        )
        self.assertEqual(resp.status_code, 403)

    def test_unknown_size_is_rejected(self):
        url = reverse("repanier:ajax_picture", args=["pictures", 9999])
        resp = self.client.post(
            url,
            {"file": SimpleUploadedFile("a.gif", make_gif(), content_type="image/gif")},
        )
        self.assertEqual(resp.status_code, 403)
