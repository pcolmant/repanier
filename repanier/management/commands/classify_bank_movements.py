from django.core.management.base import BaseCommand
from django.db import transaction

from repanier.const import (
    EMPTY_STRING,
    BankAccountBusinessReason,
    BankMovement,
)
from repanier.models.bankaccount import BankAccount

# Internal accounting entries, never real bank payments: excluded from
# customer-side classification.
INTERNAL_STATUSES = [
    BankMovement.PROFIT,
    BankMovement.TAX,
    BankMovement.COMPENSATION,
    BankMovement.MEMBERSHIP_FEE,
]


class Command(BaseCommand):
    help = (
        "Classify bank movements left without business_reason so they are "
        "counted in the classified net used by the dashboard group balance.\n"
        "--side=producer: CALCULATED_INVOICE movements with a producer -> "
        "PRODUCER_PAYMENT.\n"
        "--side=customer: movements with a regular customer (group account "
        "excluded, internal PROFIT/TAX/... entries excluded) -> CUSTOMER_PAYMENT "
        "for cash-in, CUSTOMER_REFUND for cash-out.\n"
        "Already classified movements are untouched. Idempotent. "
        "--dry-run writes nothing. --producer/--customer restrict the scope."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Affiche les mouvements concernés sans modifier la base.",
        )
        parser.add_argument(
            "--side",
            choices=["producer", "customer", "all"],
            default="all",
            help="Quels mouvements classer (défaut: all).",
        )
        parser.add_argument(
            "--producer",
            type=str,
            default=EMPTY_STRING,
            help="Restreint le côté producteur (icontains sur short_profile_name).",
        )
        parser.add_argument(
            "--customer",
            type=str,
            default=EMPTY_STRING,
            help="Restreint le côté client (icontains sur short_basket_name).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Nombre max de mouvements à classer par côté (0 = illimité).",
        )

    def _producer_qs(self, producer_filter, limit):
        qs = BankAccount.objects.filter(
            operation_status=BankMovement.CALCULATED_INVOICE,
            producer__isnull=False,
            business_reason=EMPTY_STRING,
        ).select_related("producer").order_by("operation_date", "id")
        if producer_filter:
            qs = qs.filter(producer__short_profile_name__icontains=producer_filter)
        if limit:
            qs = qs[:limit]
        return qs

    def _customer_qs(self, customer_filter, limit):
        qs = (
            BankAccount.objects.filter(
                customer__isnull=False,
                customer__represent_this_buyinggroup=False,
                business_reason=EMPTY_STRING,
            )
            .exclude(operation_status__in=INTERNAL_STATUSES)
            .select_related("customer")
            .order_by("operation_date", "id")
        )
        if customer_filter:
            qs = qs.filter(customer__short_basket_name__icontains=customer_filter)
        if limit:
            qs = qs[:limit]
        return qs

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        side = options["side"]
        limit = options["limit"]

        jobs = []
        if side in ("producer", "all"):
            jobs.append(
                ("producer", self._producer_qs(options["producer"], limit), None)
            )
        if side in ("customer", "all"):
            jobs.append(
                ("customer", self._customer_qs(options["customer"], limit), None)
            )

        for side_name, qs, _ in jobs:
            count = qs.count()
            self.stdout.write(f"[{side_name}] {count} mouvement(s) non classé(s).")
            if dry_run:
                for movement in qs:
                    self.stdout.write(
                        f"  [dry-run] id={movement.id} date={movement.operation_date} "
                        f"customer={movement.customer_id} producer={movement.producer_id} "
                        f"status={movement.operation_status} in={movement.bank_amount_in} "
                        f"out={movement.bank_amount_out} comment={movement.operation_comment[:60]}"
                    )
                continue
            with transaction.atomic():
                for movement in qs:
                    if side_name == "producer":
                        movement.business_reason = (
                            BankAccountBusinessReason.PRODUCER_PAYMENT
                        )
                    else:
                        amount_in = getattr(
                            movement.bank_amount_in, "amount", movement.bank_amount_in
                        ) or 0
                        amount_out = getattr(
                            movement.bank_amount_out, "amount", movement.bank_amount_out
                        ) or 0
                        if amount_in > 0:
                            movement.business_reason = (
                                BankAccountBusinessReason.CUSTOMER_PAYMENT
                            )
                        elif amount_out > 0:
                            movement.business_reason = (
                                BankAccountBusinessReason.CUSTOMER_REFUND
                            )
                        else:
                            continue
                    movement.save(skip_explicit_validation=True)
            self.stdout.write(
                self.style.SUCCESS(f"[{side_name}] {count} mouvement(s) classé(s).")
            )

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry-run: aucune modification."))
