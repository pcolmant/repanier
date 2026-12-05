from decimal import Decimal

from django.core.management.base import BaseCommand

from repanier.const import EMPTY_STRING
from repanier.models.invoice import CustomerProducerInvoice, ProducerInvoice


def _amount(value):
    if value is None:
        return Decimal("0")
    return getattr(value, "amount", value) or Decimal("0")


class Command(BaseCommand):
    help = (
        "Audit read-only: for each producer invoice, check that it is linked to "
        "and covered by member purchases (CustomerProducerInvoice). Per invoice: "
        "calculated amount, claimed amount (to_be_invoiced_balance, or calculated "
        "when no claim was entered), sum of member bookings, gap, members involved. "
        "Global summary at the end. --producer=<text> restricts to one producer "
        "(icontains on short_profile_name)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--producer",
            type=str,
            default=EMPTY_STRING,
            help="Restreint à un producteur (icontains sur short_profile_name).",
        )

    def handle(self, *args, **options):
        qs = (
            ProducerInvoice.objects.select_related("producer", "permanence")
            .order_by("permanence__permanence_date", "id")
        )
        if options["producer"]:
            qs = qs.filter(producer__short_profile_name__icontains=options["producer"])

        total_calc = Decimal("0")
        total_claimed = Decimal("0")
        total_covered = Decimal("0")
        gap_count = 0
        invoice_count = 0

        for pi in qs:
            invoice_count += 1
            cpi_qs = CustomerProducerInvoice.objects.filter(
                permanence_id=pi.permanence_id, producer_id=pi.producer_id
            ).select_related("customer")
            covered = sum(
                (_amount(c.total_purchase_with_tax) for c in cpi_qs), Decimal("0")
            )
            calc = _amount(pi.calculated_invoiced_balance)
            claimed = _amount(pi.to_be_invoiced_balance)
            if claimed == Decimal("0"):
                claimed = calc
            gap = claimed - covered
            total_calc += calc
            total_claimed += claimed
            total_covered += covered

            self.stdout.write(
                f"facture producteur id={pi.id} permanence={pi.permanence_id} "
                f"({pi.permanence.permanence_date}) statut={pi.status} "
                f"producteur={pi.producer.short_profile_name}"
            )
            self.stdout.write(
                f"  calculé={calc}  reclame={claimed}  couvert_membres={covered} "
                f"({cpi_qs.count()} membre(s))  ecart={gap}"
            )
            if gap > Decimal("0.01"):
                gap_count += 1
                self.stdout.write(
                    self.style.WARNING(f"  ALERTE: facture non couverte de {gap}")
                )
                for c in cpi_qs:
                    self.stdout.write(
                        f"    membre {c.customer_id} ({c.customer.short_basket_name}): "
                        f"achat producteur={_amount(c.total_purchase_with_tax)} "
                        f"impute client={_amount(c.total_selling_with_tax)}"
                    )
            else:
                for c in cpi_qs:
                    self.stdout.write(
                        f"    membre {c.customer_id} ({c.customer.short_basket_name}): "
                        f"achat producteur={_amount(c.total_purchase_with_tax)}"
                    )

        self.stdout.write("")
        self.stdout.write("=== Résumé ===")
        self.stdout.write(f"Factures producteur analysées: {invoice_count}")
        self.stdout.write(f"Total calculé (Repanier): {total_calc}")
        self.stdout.write(f"Total réclamé (factures): {total_claimed}")
        self.stdout.write(f"Total couvert par les membres: {total_covered}")
        self.stdout.write(f"Écart global réclamé - couvert: {total_claimed - total_covered}")
        if gap_count:
            self.stdout.write(
                self.style.WARNING(
                    f"{gap_count} facture(s) non couverte(s) par les membres."
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS("Toutes les factures sont couvertes par les membres.")
            )
