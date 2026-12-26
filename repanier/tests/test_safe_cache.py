"""SafeFileBasedCache: a broken cache dir degrades to a cache miss.

The file cache must never 500 a page because of a filesystem error
(wrong owner, full disk...): operations fall back to the empty-cache
behaviour, a marker file records the degradation, and recovery is
detected automatically on the next successful operation.
"""
import logging
import os
import shutil
import tempfile

from django.test import TestCase, override_settings
from repanier.cache import SafeFileBasedCache
from repanier.logging_handlers import ThrottledAdminEmailHandler


def make_cache(location):
    return SafeFileBasedCache(
        location, {"OPTIONS": {"MAX_ENTRIES": 10000, "CULL_FREQUENCY": 3}}
    )


class SafeFileBasedCacheTest(TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="repanier-test-cache-")
        self.throttle_dir = tempfile.mkdtemp(prefix="repanier-test-throttle-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.throttle_dir, ignore_errors=True)
        self.cache = make_cache(self.dir)

    def marker(self):
        return self.cache._marker

    def test_get_returns_default_when_file_unreadable(self):
        with override_settings(REPANIER_ERROR_THROTTLE_DIR=self.throttle_dir):
            self.cache.set("k", "v")
            fname = self.cache._key_to_file("k")
            os.chmod(fname, 0)
            self.addCleanup(os.chmod, fname, 0o600)
            # PermissionError is swallowed: plain cache miss.
            self.assertIsNone(self.cache.get("k"))
            self.assertTrue(os.path.exists(self.marker()))

    def test_set_does_not_raise_when_dir_unwritable(self):
        with override_settings(REPANIER_ERROR_THROTTLE_DIR=self.throttle_dir):
            os.chmod(self.dir, 0)
            self.addCleanup(os.chmod, self.dir, 0o700)
            self.cache.set("k", "v")  # must not raise
            self.assertFalse(self.cache.has_key("k"))
            self.assertIsNone(self.cache.get("k"))
            self.assertFalse(self.cache.delete("k"))
            self.cache.clear()  # must not raise either
            self.assertTrue(os.path.exists(self.marker()))

    def test_recovery_removes_marker_on_next_success(self):
        with override_settings(REPANIER_ERROR_THROTTLE_DIR=self.throttle_dir):
            os.chmod(self.dir, 0)
            self.addCleanup(os.chmod, self.dir, 0o700)
            self.cache.set("k", "v")
            self.assertTrue(os.path.exists(self.marker()))
            os.chmod(self.dir, 0o700)
            self.cache.set("k", "v")
            self.assertEqual(self.cache.get("k"), "v")
            self.assertFalse(os.path.exists(self.marker()))

    def test_marker_is_per_cache_dir(self):
        other = make_cache(tempfile.mkdtemp(prefix="repanier-test-cache-2-"))
        self.addCleanup(shutil.rmtree, other._dir, ignore_errors=True)
        self.assertNotEqual(self.cache._marker, other._marker)

    def test_a_symlinked_marker_is_not_followed(self):
        # The throttle dir is shared (www-data + repaad): a planted
        # symlink must not redirect the marker write to another file.
        with override_settings(REPANIER_ERROR_THROTTLE_DIR=self.throttle_dir):
            target = os.path.join(self.throttle_dir, "target.txt")
            with open(target, "w") as f:
                f.write("untouched")
            os.symlink(target, self.marker())
            os.chmod(self.dir, 0)
            self.addCleanup(os.chmod, self.dir, 0o700)
            self.cache.set("k", "v")  # triggers the degradation marker write
            with open(target) as f:
                self.assertEqual(f.read(), "untouched")
            self.assertTrue(os.path.islink(self.marker()))

    def test_cache_logger_is_wired_to_the_throttled_admin_mail(self):
        cache_logger = logging.getLogger("repanier.cache")
        handlers = [
            h for h in cache_logger.handlers
            if isinstance(h, ThrottledAdminEmailHandler)
        ]
        self.assertTrue(handlers, "repanier.cache must mail admins, throttled")

    @override_settings(
        SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False
    )
    def test_a_page_still_renders_with_a_broken_cache(self):
        broken = tempfile.mkdtemp(prefix="repanier-test-broken-")
        self.addCleanup(shutil.rmtree, broken, ignore_errors=True)
        os.chmod(broken, 0)
        self.addCleanup(os.chmod, broken, 0o700)
        caches = {
            "default": {
                "BACKEND": "repanier.cache.SafeFileBasedCache",
                "LOCATION": broken,
                "TIMEOUT": 3000,
                "OPTIONS": {"MAX_ENTRIES": 10000, "CULL_FREQUENCY": 3},
            }
        }
        # override_settings(CACHES=...) resets the caches registry.
        with override_settings(CACHES=caches):
            response = self.client.get("/fr/repanier/password_reset/")
        self.assertEqual(response.status_code, 200)
