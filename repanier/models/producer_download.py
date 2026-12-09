from django.db import models
from django.utils.translation import gettext_lazy as _


class ProducerDownloadEvent(models.Model):
    """Each successful download of a producer order sheet through the
    signed, login-free link of his closing mail. It tells the
    preparation team who took his order into account (green dot in the
    offers in preparation screen) and feeds the dashboard heatmap of
    the download moments."""

    permanence = models.ForeignKey(
        "Permanence",
        verbose_name=_("Permanence"),
        on_delete=models.CASCADE,
        related_name="producer_download_events",
    )
    producer = models.ForeignKey(
        "Producer",
        verbose_name=_("Producer"),
        on_delete=models.CASCADE,
        related_name="download_events",
    )
    downloaded_at = models.DateTimeField(
        _("Downloaded at"),
        auto_now_add=True,
        db_index=True,
    )

    class Meta:
        verbose_name = _("Producer download event")
        verbose_name_plural = _("Producer download events")
        indexes = [
            models.Index(
                fields=["producer", "permanence", "downloaded_at"],
                name="producer_dl_prod_perm_idx",
            ),
            models.Index(
                fields=["downloaded_at"],
                name="producer_dl_downloaded_idx",
            ),
        ]

    def __str__(self):
        return "{} - {} - {}".format(
            self.producer, self.permanence, self.downloaded_at
        )
