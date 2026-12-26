"""Regression tests for the ajax_picture upload endpoint.

Security fix reported privately by Ugur Celik (ucsurf, https://uc.surf,
2026-12-25): the endpoint must require authentication, must never store the
caller-supplied file extension, and must never store non-image bytes
(polyglot GIF89a + <script> named .html used to be saved verbatim into
MEDIA_ROOT and served from MEDIA_URL as active content).
"""
import io
import struct
import tempfile
import zlib

from PIL import Image
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.functional import empty

from repanier.picture.views import (
    UPLOAD_MAX_PER_HOUR_BY_DESTINATION,
    UPLOAD_MAX_PER_HOUR_DEFAULT,
)
from repanier.tests.test_admin_permissions import create_member


def make_gif(extra=b""):
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buf, format="GIF")
    return buf.getvalue() + extra


def make_png_header(width, height):
    """A minimal PNG announcing the given dimensions in its IHDR chunk:
    Pillow reads the header without decoding the (absent) pixel data."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunk = struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr
    chunk += struct.pack(">I", zlib.crc32(b"IHDR" + ihdr) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk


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
        # The per-user upload counter lives in the shared file cache
        cache.clear()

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

    def test_upload_to_outside_the_whitelist_is_rejected(self):
        # Neither an arbitrary directory, nor a nested path: only the
        # destinations of the picture widgets are accepted.
        for bad in ("collect-static", "pictures/x", "static"):
            url = reverse("repanier:ajax_picture", args=[bad, 48])
            resp = self.client.post(
                url,
                {
                    "file": SimpleUploadedFile(
                        "a.gif", make_gif(), content_type="image/gif"
                    )
                },
            )
            self.assertEqual(resp.status_code, 403, bad)
        self.assertFalse(default_storage.exists("collect-static/a.gif"))

    def test_oversized_file_is_rejected_before_pillow_opens_it(self):
        big = SimpleUploadedFile(
            "big.gif", b"\x00" * (3 * 1024 * 1024 + 1), content_type="image/gif"
        )
        resp = self.client.post(self.url, {"file": big})
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(default_storage.exists("pictures/big.gif"))

    def test_decompression_bomb_is_rejected_before_the_full_decode(self):
        # A PNG header announcing 30000x30000 pixels: the dimension and
        # pixel checks run on the header, before image.load() would
        # decode (or explode on) the pixels.
        bomb = make_png_header(30000, 30000)
        resp = self.client.post(
            self.url,
            {
                "file": SimpleUploadedFile(
                    "bomb.png", bomb, content_type="image/png"
                )
            },
        )
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(default_storage.exists("pictures/bomb.png"))

    def test_per_user_upload_rate_limit(self):
        # The counter is per user AND per destination: a profile photo
        # (customer) allows very few uploads, encoding product sheets
        # (product) gets headroom.
        cache.set(
            "repanier:upload:{}:pictures".format(self.member.id),
            UPLOAD_MAX_PER_HOUR_BY_DESTINATION["pictures"],
            timeout=3600,
        )
        resp = self.client.post(
            self.url,
            {"file": SimpleUploadedFile("a.gif", make_gif(), content_type="image/gif")},
        )
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(default_storage.exists("pictures/a.gif"))
        # Another destination has its own counter: still allowed there
        other_url = reverse("repanier:ajax_picture", args=["customer", 48])
        resp = self.client.post(
            other_url,
            {"file": SimpleUploadedFile("a.gif", make_gif(), content_type="image/gif")},
        )
        self.assertEqual(resp.status_code, 200)

    def test_the_destination_limits_match_their_use(self):
        # A profile photo: 5 per hour. Product sheets: 100 per hour.
        self.assertLess(
            UPLOAD_MAX_PER_HOUR_BY_DESTINATION["customer"],
            UPLOAD_MAX_PER_HOUR_DEFAULT,
        )
        self.assertGreater(
            UPLOAD_MAX_PER_HOUR_BY_DESTINATION["product"],
            UPLOAD_MAX_PER_HOUR_DEFAULT,
        )

    def test_member_cannot_upload_to_catalog_destinations(self):
        # A plain member may upload a profile photo (customer) but must
        # not write into the catalog/round destinations (audit follow-up).
        for dest in ("product", "producer", "permanence", "label"):
            url = reverse("repanier:ajax_picture", args=[dest, 48])
            resp = self.client.post(
                url,
                {
                    "file": SimpleUploadedFile(
                        "a.gif", make_gif(), content_type="image/gif"
                    )
                },
            )
            self.assertEqual(resp.status_code, 403, dest)
            self.assertFalse(default_storage.exists("{}/a.gif".format(dest)))

    def test_catalog_staff_may_upload_to_product(self):
        from repanier.auth_backend import RepanierAuthBackend
        from repanier.tests.test_admin_permissions import create_staff_member

        staff = create_staff_member("catalog@example.com", is_product_manager=True)
        RepanierAuthBackend.set_user_right(
            user=staff,
            is_superuser=False,
            customer=staff.customer,
            staff=staff.customer.as_staff,
        )
        self.client.force_login(staff)
        url = reverse("repanier:ajax_picture", args=["product", 48])
        resp = self.client.post(
            url,
            {"file": SimpleUploadedFile("a.gif", make_gif(), content_type="image/gif")},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(default_storage.exists("product/a.gif"))

    def test_customer_subdir_is_allowed_only_for_the_own_profile(self):
        own = self.member.customer.id
        other = own + 1000
        # Own subdir: accepted (this is where the profile widget posts).
        url = reverse("repanier:ajax_picture", args=["customer/{}".format(own), 48])
        resp = self.client.post(
            url,
            {"file": SimpleUploadedFile("me.gif", make_gif(), content_type="image/gif")},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(default_storage.exists("customer/{}/me.gif".format(own)))
        # Someone else's subdir, or a non-numeric one: refused.
        for bad in ("customer/{}".format(other), "customer/abc", "pictures/x"):
            url = reverse("repanier:ajax_picture", args=[bad, 48])
            resp = self.client.post(
                url,
                {
                    "file": SimpleUploadedFile(
                        "x.gif", make_gif(), content_type="image/gif"
                    )
                },
            )
            self.assertEqual(resp.status_code, 403, bad)
