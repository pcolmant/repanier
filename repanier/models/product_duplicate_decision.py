from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class ProductDuplicateDecision(models.Model):
    DECISION_MERGED = "merged"
    DECISION_NOT_DUPLICATE = "not_duplicate"
    DECISION_IGNORED = "ignored"
    DECISION_CHOICES = (
        (DECISION_MERGED, _("Merged")),
        (DECISION_NOT_DUPLICATE, _("Not a duplicate")),
        (DECISION_IGNORED, _("Ignored")),
    )

    SOURCE_MERGE = "merge"
    SOURCE_FIND_DUPLICATES = "find_duplicates"
    SOURCE_LEARNING = "learning"
    SOURCE_CHOICES = (
        (SOURCE_MERGE, _("Merge")),
        (SOURCE_FIND_DUPLICATES, _("Find duplicates")),
        (SOURCE_LEARNING, _("Learning")),
    )

    producer = models.ForeignKey(
        "Producer",
        on_delete=models.CASCADE,
        related_name="duplicate_decisions",
    )
    left_product = models.ForeignKey(
        "Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    right_product = models.ForeignKey(
        "Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    canonical_product = models.ForeignKey(
        "Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    duplicate_product = models.ForeignKey(
        "Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    decision = models.CharField(max_length=20, choices=DECISION_CHOICES)
    source = models.CharField(max_length=30, choices=SOURCE_CHOICES)
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    features_snapshot = models.JSONField(default=dict, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-decided_at", "-id")
        verbose_name = _("Product duplicate decision")
        verbose_name_plural = _("Product duplicate decisions")

    def __str__(self):
        return f"{self.decision} ({self.producer_id})"
