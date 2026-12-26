"""File-based cache that degrades gracefully on filesystem errors.

A cache lookup must never break a page: if the cache directory is not
readable/writable (wrong owner, full disk, ...), every operation falls
back to the "empty cache" behaviour (cache miss) instead of raising, and
the degradation is reported automatically:

- one ERROR log per minute at most (uwsgi log),
- one marker file per cache dir in the throttle dir, so the state is
  readable at a glance:  ls /var/tmp/repanier-error-throttle/ | grep cache-degraded
- one admin mail per hour and per event kind, via the throttled
  ThrottledAdminEmailHandler wired to the "repanier.cache" logger in
  mysite/common_settings.py (the throttle dir must be writable by the
  uwsgi user: sudo install -d -o www-data -g www-data -m 2775 ...).

When the filesystem is healthy again (e.g. after the
/etc/cron.d/repanier-cache-perms cron repaired the permissions),
operations succeed again by themselves: the marker is removed, a
"recovered" mail is sent (throttled) and the cache becomes fully
effective again without any restart.
"""
import hashlib
import logging
import os
import time

from django.conf import settings
from django.core.cache.backends.base import DEFAULT_TIMEOUT
from django.core.cache.backends.filebased import FileBasedCache

logger = logging.getLogger("repanier.cache")

# Minimum delay between two ERROR logs in the uwsgi log. The admin mail is
# throttled separately (once per hour per signature) by the logging handler.
LOG_THROTTLE_SECONDS = 60


class SafeFileBasedCache(FileBasedCache):
    def __init__(self, dir, params):
        self._degraded = False
        self._last_logged = 0.0
        super().__init__(dir, params)

    @property
    def _marker(self):
        throttle_dir = getattr(
            settings, "REPANIER_ERROR_THROTTLE_DIR", "/var/tmp/repanier-error-throttle"
        )
        sig = hashlib.sha1(self._dir.encode("utf-8")).hexdigest()[:12]
        return os.path.join(throttle_dir, "cache-degraded-%s" % sig)

    def _on_error(self, op, exc, key=None):
        was_degraded = self._degraded
        self._degraded = True
        now = time.time()
        if now - self._last_logged >= LOG_THROTTLE_SECONDS:
            self._last_logged = now
            logger.error(
                "file cache degraded on %s (key=%s): %s", op, key or "", exc,
                exc_info=True,
            )
        if not was_degraded:
            # Fail open: reporting must never break the request.
            try:
                os.makedirs(os.path.dirname(self._marker), exist_ok=True)
                # O_NOFOLLOW: the throttle dir is shared (www-data + repaad),
                # a planted symlink must not redirect this write elsewhere.
                fd = os.open(
                    self._marker,
                    os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
                    0o600,
                )
                with os.fdopen(fd, "w") as f:
                    f.write("%s %s %s\n" % (time.time(), op, exc))
            except OSError:
                pass

    def _on_success(self):
        if self._degraded:
            # Some operations (delete, clear) do not raise on a broken dir,
            # so only recover when the dir is really accessible again.
            if not os.access(self._dir, os.R_OK | os.W_OK | os.X_OK):
                return
            self._degraded = False
            try:
                os.remove(self._marker)
            except OSError:
                pass
            logger.warning("file cache recovered for %s", self._dir)

    def _createdir(self):
        try:
            super()._createdir()
        except OSError as exc:
            self._on_error("createdir", exc)

    def get(self, key, default=None, version=None):
        try:
            value = super().get(key, default, version)
        except OSError as exc:
            self._on_error("get", exc, key)
            return default
        self._on_success()
        return value

    def set(self, key, value, timeout=DEFAULT_TIMEOUT, version=None):
        try:
            super().set(key, value, timeout, version)
        except OSError as exc:
            self._on_error("set", exc, key)
            return
        self._on_success()

    def touch(self, key, timeout=DEFAULT_TIMEOUT, version=None):
        try:
            result = super().touch(key, timeout, version)
        except OSError as exc:
            self._on_error("touch", exc, key)
            return False
        self._on_success()
        return result

    def delete(self, key, version=None):
        try:
            result = super().delete(key, version)
        except OSError as exc:
            self._on_error("delete", exc, key)
            return False
        self._on_success()
        return result

    def has_key(self, key, version=None):
        try:
            result = super().has_key(key, version)
        except OSError as exc:
            self._on_error("has_key", exc, key)
            return False
        self._on_success()
        return result

    def clear(self):
        try:
            super().clear()
        except OSError as exc:
            self._on_error("clear", exc)
            return
        self._on_success()
