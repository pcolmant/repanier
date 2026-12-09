import json

from django.db import models
from django.utils.translation import gettext_lazy as _

from repanier.const import EMPTY_STRING


class OrderConfirmation(models.Model):
    """Append-only journal of the order confirmations.

    Every time the seal of a customer invoice changes (member
    confirmation, admin re-signature after a modification, reopen
    re-signing), an entry records who confirmed what: the timestamp,
    the actor category and the canonical snapshot of the basket. The
    entries are never updated nor deleted: the journal is the audit
    trail of the confirmations, the invoice seal only carries the last
    one.
    """

    customer_invoice = models.ForeignKey(
        "CustomerInvoice",
        verbose_name=_("Accounting entry"),
        on_delete=models.CASCADE,
        related_name="order_confirmation_events",
    )
    permanence = models.ForeignKey(
        "Permanence",
        verbose_name=_("Permanence"),
        on_delete=models.CASCADE,
        related_name="order_confirmation_events",
        db_index=True,
    )
    confirmed_at = models.DateTimeField(
        _("Order confirmed at"), db_index=True
    )
    # "member" or "admin": a category, never a personal name (the
    # journal must survive anonymization).
    confirmed_by = models.CharField(max_length=10, default="member")
    # SHA-256 of the canonical snapshot: equal to the invoice seal of
    # the entry; lets the "confirmation to check" badge compare the
    # member confirmations with the current seal.
    seal = models.CharField(_("Order seal"), max_length=64, db_index=True)
    # Canonical snapshot of the confirmed basket at that moment, with
    # the display labels (excluded from the seal): the "download the
    # last confirmation" renders the workbook from it.
    snapshot = models.JSONField(_("Snapshot"), default=dict)

    class Meta:
        verbose_name = _("Order confirmation")
        verbose_name_plural = _("Order confirmations")
        ordering = ("-confirmed_at", "-id")
        indexes = [
            models.Index(
                fields=["customer_invoice", "-confirmed_at"],
                name="order_conf_inv_at_idx",
            ),
        ]

    def __str__(self):
        return "{}, {}".format(self.customer_invoice, self.confirmed_at)

    @classmethod
    def record(cls, customer_invoice, actor, seal, confirmed_at, snapshot):
        return cls.objects.create(
            customer_invoice_id=customer_invoice.id,
            permanence_id=customer_invoice.permanence_id,
            confirmed_by=actor,
            seal=seal,
            confirmed_at=confirmed_at,
            snapshot=snapshot,
        )

    @classmethod
    def member_seal_exists(cls, customer_invoice_id, seal):
        return cls.objects.filter(
            customer_invoice_id=customer_invoice_id,
            confirmed_by="member",
            seal=seal,
        ).exists()
