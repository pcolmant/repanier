from django.core.management.base import BaseCommand
from django.db import transaction

from repanier.const import BankAccountBusinessReason
from repanier.models.bankaccount import BankAccount
from repanier.models.customer import Customer

GROUP_REASONS = [
    BankAccountBusinessReason.GROUP_EXPENSE,
    BankAccountBusinessReason.GROUP_INCOME,
]


class Command(BaseCommand):
    help = (
        "Rattache les mouvements bancaires GROUP_INCOME / GROUP_EXPENSE "
        "(business_reason 480/485) laissés sans client au compte du groupe "
        "(Customer.represent_this_buyinggroup=True), afin qu'ils soient repris "
        "dans le calcul de l'ancre bancaire (LATEST_TOTAL) à la prochaine "
        "facturation. Idempotent. --dry-run n'écrit rien."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Affiche les mouvements concernés sans modifier la base.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        group_customer = Customer.get_or_create_group()
        qs = (
            BankAccount.objects.filter(
                business_reason__in=GROUP_REASONS,
                customer__isnull=True,
            )
            .order_by("operation_date", "id")
            .only("id", "operation_date", "business_reason", "bank_amount_in", "bank_amount_out")
        )
        count = qs.count()
        self.stdout.write(
            f"{count} mouvement(s) GROUP_INCOME/GROUP_EXPENSE sans client "
            f"(compte du groupe: {group_customer})."
        )
        if dry_run:
            for movement in qs:
                self.stdout.write(
                    f"  [dry-run] id={movement.id} date={movement.operation_date} "
                    f"reason={movement.business_reason} "
                    f"in={movement.bank_amount_in} out={movement.bank_amount_out}"
                )
            self.stdout.write(self.style.WARNING("Dry-run: aucune modification."))
            return
        with transaction.atomic():
            for movement in qs:
                movement.customer = group_customer
                movement.producer = None
                movement.save(skip_explicit_validation=True)
                self.stdout.write(f"  id={movement.id} -> customer={group_customer.id}")
        self.stdout.write(
            self.style.SUCCESS(f"{count} mouvement(s) rattaché(s) au compte du groupe.")
        )
