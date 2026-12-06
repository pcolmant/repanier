import logging
import os
import sys
import tempfile
import time
from unittest.mock import patch

from django.core import mail
from django.test import RequestFactory, TestCase, override_settings

from repanier.logging_handlers import ThrottledAdminEmailHandler


def make_record(path="/fr/repanier/order/136/"):
    try:
        raise PermissionError(13, "Permission denied")
    except PermissionError:
        exc_info = sys.exc_info()
    request = RequestFactory().get(path)
    return logging.LogRecord(
        name="django.request",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="Internal Server Error: %s",
        args=(path,),
        exc_info=exc_info,
    ), request


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ADMINS=[("prd-test", "admin@example.org")],
    REPANIER_ERROR_THROTTLE_DIR="/tmp/repanier-test-throttle",
)
class ThrottledAdminEmailHandlerTest(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="repanier-throttle-")
        self.handler = ThrottledAdminEmailHandler(
            throttle_dir=self.tmp, ttl_seconds=3600
        )

    def emit(self, path):
        record, request = make_record(path)
        record.request = request
        self.handler.emit(record)

    def test_same_error_twice_sends_one_mail(self):
        self.emit("/fr/repanier/order/136/")
        self.emit("/fr/repanier/order/136/")
        self.assertEqual(len(mail.outbox), 1)

    def test_different_error_signature_sends_second_mail(self):
        self.emit("/fr/repanier/order/136/")
        self.emit("/fr/repanier/order/528/")
        self.assertEqual(len(mail.outbox), 2)

    def test_mail_resent_after_ttl(self):
        self.emit("/fr/repanier/order/136/")
        self.assertEqual(len(mail.outbox), 1)
        base = time.time()
        with patch("repanier.logging_handlers.time.time") as mock_time:
            mock_time.return_value = base + 3601
            self.emit("/fr/repanier/order/136/")
        self.assertEqual(len(mail.outbox), 2)

    def test_marker_file_written(self):
        self.emit("/fr/repanier/order/136/")
        self.assertEqual(len(os.listdir(self.tmp)), 1)
