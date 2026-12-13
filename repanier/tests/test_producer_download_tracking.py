import datetime
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from repanier.const import SaleStatus
from repanier.models.invoice import ProducerInvoice
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.producer_download import ProducerDownloadEvent
from repanier.tests.test_exports_access import create_staff_member
from repanier.views.dashboard_view import _producer_download_heatmap
from repanier.xlsx.export_file import make_producer_order_token


HEATMAP_SLOTS = [
    (6, 8), (8, 10), (10, 12), (12, 14),
    (14, 16), (16, 18), (18, 20), (20, 22),
]


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class ProducerDownloadTrackingTest(TestCase):
    """The signed download link of the producer closing mail leaves an
    acknowledgment trail: each successful download is logged, the offers
    in preparation screen marks the producers who fetched their order
    sheet, and the dashboard shows when they do it."""

    @classmethod
    def setUpTestData(cls):
        cls.permanence = Permanence.objects.create(
            permanence_date=datetime.date.today(),
            status=SaleStatus.SEND,
        )
        cls.producer = Producer.objects.create(
            short_profile_name="Ferme Zero",
            email="ferme@example.org",
        )
        cls.permanence.producers.add(cls.producer)

    def _download_url(self):
        return reverse(
            "repanier:producer_order_download",
            args=(
                self.permanence.id,
                self.producer.id,
                make_producer_order_token(self.permanence.id, self.producer.id),
            ),
        )

    def _download(self):
        with patch(
            "repanier.xlsx.xlsx_order.generate_producer_xlsx"
        ) as generate:
            generate.return_value = __import__("openpyxl").Workbook()
            return self.client.get(self._download_url())

    @staticmethod
    def _event_with_time(permanence, producer, when):
        # downloaded_at is auto_now_add: create first, stamp then.
        event = ProducerDownloadEvent.objects.create(
            permanence=permanence, producer=producer
        )
        ProducerDownloadEvent.objects.filter(pk=event.pk).update(
            downloaded_at=when
        )
        return event

    def test_each_download_is_logged(self):
        self.assertEqual(self._download().status_code, 200)
        self.assertEqual(
            ProducerDownloadEvent.objects.filter(
                permanence=self.permanence, producer=self.producer
            ).count(),
            1,
        )
        self.assertEqual(self._download().status_code, 200)
        self.assertEqual(
            ProducerDownloadEvent.objects.filter(
                permanence=self.permanence, producer=self.producer
            ).count(),
            2,
        )

    def test_a_failed_download_is_not_logged(self):
        token = make_producer_order_token(self.permanence.id, self.producer.id)
        url = reverse(
            "repanier:producer_order_download",
            args=(self.permanence.id, self.producer.id, token[:-2] + "zz"),
        )
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(ProducerDownloadEvent.objects.count(), 0)

    def test_dot_appears_once_the_order_sheet_is_downloaded(self):
        ProducerInvoice.objects.create(
            permanence=self.permanence,
            producer=self.producer,
            status=SaleStatus.SEND,
        )
        html = self.permanence.get_producers()
        self.assertNotIn("producer-download-dot", html)
        self.assertEqual(self._download().status_code, 200)
        html = self.permanence.get_producers()
        self.assertIn("producer-download-dot", html)
        self.assertIn("Téléchargé le", html)

    def test_heatmap_counts_first_downloads_by_local_weekday_and_slot(self):
        # Two downloads of the same order sheet: only the first counts.
        first_local = timezone.localtime().replace(
            hour=17, minute=30, second=0, microsecond=0
        )
        self._event_with_time(self.permanence, self.producer, first_local)
        self._event_with_time(
            self.permanence,
            self.producer,
            first_local + datetime.timedelta(hours=2),
        )
        heatmap = _producer_download_heatmap()
        self.assertEqual(heatmap["total"], 1)
        day = first_local.isoweekday() - 1
        slot = next(
            i
            for i, (start, end) in enumerate(HEATMAP_SLOTS)
            if start <= first_local.hour < end
        )
        # rows = hour slots, cells = days (columns)
        cell = heatmap["rows"][slot]["cells"][day]
        self.assertEqual(cell["count"], 1)
        # The bubble carries who, where and when.
        self.assertEqual(cell["items"][0]["producer"], "Ferme Zero")
        self.assertIn(str(self.permanence.permanence_date.year), cell["items"][0]["permanence"])
        self.assertIn("17:30", cell["items"][0]["when"])
        # Older than the window: ignored.
        self._event_with_time(
            self.permanence,
            Producer.objects.create(short_profile_name="Vieux"),
            timezone.now() - datetime.timedelta(days=95),
        )
        self.assertEqual(_producer_download_heatmap()["total"], 1)

    def test_bubble_caps_the_producer_list(self):
        first_local = timezone.localtime().replace(
            hour=10, minute=30, second=0, microsecond=0
        )
        for i in range(7):
            producer = Producer.objects.create(
                short_profile_name="Producteur {}".format(i)
            )
            self._event_with_time(self.permanence, producer, first_local)
        day = first_local.isoweekday() - 1
        slot = 2  # 10:00-12:00
        # rows = hour slots, cells = days (columns)
        cell = _producer_download_heatmap()["rows"][slot]["cells"][day]
        self.assertEqual(cell["count"], 7)
        self.assertEqual(len(cell["items"]), 6)
        self.assertEqual(cell["more"], 1)

    def test_dashboard_page_shows_the_heatmap(self):
        staff_user = create_staff_member(
            "dash@example.org", "dash@example.org"
        )
        self.client.force_login(staff_user)
        self.assertEqual(self._download().status_code, 200)
        response = self.client.get(reverse("repanier:dashboard"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("dl-heatmap", content)
        # The hover bubble names the producer who downloaded.
        self.assertIn("dl-bubble", content)
        self.assertIn("Ferme Zero", content)

    def test_dashboard_page_without_download_shows_the_placeholder(self):
        staff_user = create_staff_member(
            "dash2@example.org", "dash2@example.org"
        )
        self.client.force_login(staff_user)
        response = self.client.get(reverse("repanier:dashboard"))
        self.assertEqual(response.status_code, 200)
        # The grid itself is only rendered once at least one first
        # download exists. The class names appear in the embedded CSS
        # either way: assert on the rendered cells.
        self.assertNotIn('<span class="dl-cell', response.content.decode())
