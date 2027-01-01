import hashlib
import os
import time
import traceback

from django.conf import settings
from django.utils.log import AdminEmailHandler

DEFAULT_THROTTLE_DIR = "/var/tmp/repanier-error-throttle"
DEFAULT_THROTTLE_TTL = 3600  # seconds


class ThrottledAdminEmailHandler(AdminEmailHandler):
    """AdminEmailHandler that sends at most one email per error signature
    per TTL (default: one hour).

    The signature is a sha1 of the exception type, the last traceback frame
    (where the exception was raised) and the request path, so the same
    error on the same URL is reported once per hour while distinct errors
    still each get their own email.

    The throttle marker is a plain file in the throttle dir -- NOT the
    Django cache, whose files are created 0600 by their creator and are
    therefore not readable/writable by both the repaad and www-data users.
    The dir should be created with:
      sudo install -d -o www-data -g www-data -m 2775 <dir>
    """

    def __init__(self, *args, throttle_dir=None, ttl_seconds=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.throttle_dir = throttle_dir or getattr(
            settings, "REPANIER_ERROR_THROTTLE_DIR", DEFAULT_THROTTLE_DIR
        )
        self.ttl_seconds = ttl_seconds if ttl_seconds is not None else getattr(
            settings, "REPANIER_ERROR_THROTTLE_TTL", DEFAULT_THROTTLE_TTL
        )

    def _signature(self, record):
        if record.exc_info and record.exc_info[0] is not None:
            exc_type = record.exc_info[0].__name__
            last_frame = ""
            tb = traceback.extract_tb(record.exc_info[2])
            if tb:
                last = tb[-1]
                last_frame = f"{last.filename}:{last.lineno}:{last.name}"
        else:
            exc_type = "NoException"
            last_frame = ""
        request = getattr(record, "request", None)
        path = getattr(request, "path", "") if request is not None else ""
        raw = f"{exc_type}|{last_frame}|{path}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def _is_throttled(self, signature):
        marker = os.path.join(self.throttle_dir, signature)
        try:
            mtime = os.path.getmtime(marker)
        except OSError:
            mtime = 0.0
        now = time.time()
        if now - mtime < self.ttl_seconds:
            return True
        try:
            os.makedirs(self.throttle_dir, exist_ok=True)
            if mtime:
                # follow_symlinks=False: never touch the target of a planted symlink
                os.utime(marker, None, follow_symlinks=False)
            else:
                # O_NOFOLLOW: the throttle dir is shared (www-data + repaad),
                # a planted symlink must not redirect this write elsewhere.
                fd = os.open(
                    marker,
                    os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
                    0o600,
                )
                with os.fdopen(fd, "w") as f:
                    f.write(str(now))
        except (OSError, NotImplementedError):
            # If the marker cannot be written, fail open (send the mail):
            # never block error reporting because of a throttle-dir issue.
            pass
        return False

    def emit(self, record):
        # Deliberate fail-closed 503s (repository /directory/* endpoints when
        # nothing is signed/imported yet) are expected states, not faults:
        # Django logs every >=400 response and 5xx as ERROR on django.request,
        # which would mail the admins for each monitor hit. Never mail those.
        if getattr(record, "status_code", None) == 503:
            request = getattr(record, "request", None)
            path = getattr(request, "path", "") if request is not None else ""
            if path.startswith("/directory/"):
                return
        try:
            signature = self._signature(record)
        except Exception:
            signature = None
        if signature is not None and self._is_throttled(signature):
            return
        super().emit(record)
