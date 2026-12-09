from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from repanier.const import SaleStatus
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.invoice import CustomerInvoice, ProducerInvoice
from repanier.models.permanence import Permanence
from repanier.models.purchase import Purchase


class Command(BaseCommand):
    help = (
        "Reopen a closed permanence order without calling existing business "
        "methods, for compatibility with older Repanier versions. "
        "Parameter: permanence_id."
    )

    CLOSED_STATUSES = [
        SaleStatus.WAIT_FOR_CLOSED,
        SaleStatus.CLOSED,
        SaleStatus.WAIT_FOR_SEND,
        SaleStatus.SEND,
    ]

    def add_arguments(self, parser):
        parser.add_argument(
            "permanence_id",
            type=int,
            help="Identifier of the permanence to reopen.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be changed without writing to the database.",
        )
        closing_group = parser.add_mutually_exclusive_group()
        closing_group.add_argument(
            "--automatic-closing",
            dest="automatic_closing",
            metavar="DATETIME",
            help=(
                "Set automatic closing date/time, e.g. '2026-12-05 18:00'. "
                "The permanence stores a date; the time is kept for clarity "
                "and should match the instance automatic closing time."
            ),
        )
        closing_group.add_argument(
            "--no-automatic-closing",
            action="store_true",
            help="Clear automatic closing date and reminder.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        permanence_id = options["permanence_id"]
        dry_run = options["dry_run"]
        automatic_closing = options.get("automatic_closing")
        no_automatic_closing = options.get("no_automatic_closing")

        closing_date = None
        if automatic_closing:
            dt = parse_datetime(automatic_closing)
            if dt is None:
                d = parse_date(automatic_closing)
                if d is None:
                    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
                        try:
                            from datetime import datetime as dt_cls

                            parsed = dt_cls.strptime(automatic_closing, fmt)
                            if fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M"):
                                dt = parsed
                            else:
                                d = parsed.date()
                            break
                        except ValueError:
                            pass
            if dt is not None:
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt, timezone.get_current_timezone())
                closing_date = dt.date()
                self.stdout.write(
                    f"  automatic closing requested: {dt.isoformat()} (stored date: {closing_date})"
                )
            elif d is not None:
                closing_date = d
                self.stdout.write(f"  automatic closing requested date: {closing_date}")
            else:
                raise CommandError(
                    "Invalid --automatic-closing value. Use e.g. '2026-12-05 18:00' or '2026-12-05'."
                )

        permanence = (
            Permanence.objects.select_for_update()
            .filter(id=permanence_id)
            .first()
        )
        if permanence is None:
            raise CommandError(f"Permanence {permanence_id} does not exist.")

        old_status = permanence.status
        closed_values = [str(s) for s in self.CLOSED_STATUSES]
        if str(old_status) not in closed_values:
            raise CommandError(
                f"Permanence {permanence_id} has status {old_status}; "
                f"expected one of {', '.join(closed_values)}."
            )

        now = timezone.now()
        new_status = str(SaleStatus.OPENED)

        purchase_qs = Purchase.objects.filter(
            permanence_id=permanence_id,
            status__in=closed_values,
        )
        customer_invoice_qs = CustomerInvoice.objects.filter(
            permanence_id=permanence_id,
            status__in=closed_values,
        )
        producer_invoice_qs = ProducerInvoice.objects.filter(
            permanence_id=permanence_id,
            status__in=closed_values,
        )
        delivery_board_qs = DeliveryBoard.objects.filter(
            permanence_id=permanence_id,
            status__in=closed_values,
        )

        counts = {
            "purchases": purchase_qs.count(),
            "customer_invoices": customer_invoice_qs.count(),
            "producer_invoices": producer_invoice_qs.count(),
            "delivery_boards": delivery_board_qs.count(),
            "confirmed_orders": customer_invoice_qs.filter(
                is_order_confirm_send=True, is_group=False
            ).count(),
        }

        self.stdout.write(
            f"Permanence {permanence_id}: {old_status} -> {new_status}"
        )
        for name, count in counts.items():
            self.stdout.write(f"  {name}: {count}")

        if automatic_closing:
            auto_closing_date_value = closing_date
            reminder_sent_at_value = None
        else:
            auto_closing_date_value = None
            reminder_sent_at_value = None

        self.stdout.write(
            f"  automatic_closing_date: {auto_closing_date_value}"
        )

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry-run: no change applied."))
            transaction.set_rollback(True)
            return

        purchase_qs.update(status=new_status)
        customer_invoice_qs.update(status=new_status)
        producer_invoice_qs.update(status=new_status)
        delivery_board_qs.update(status=new_status, is_updated_on=timezone.now())
        # The confirmed orders keep their confirmation, re-signed on
        # the basis of the current quantities.
        re_signed_confirmations = CustomerInvoice.re_sign_all_confirmations(
            permanence_id
        )
        self.stdout.write(
            f"  confirmations re-signed: {re_signed_confirmations}"
        )

        # A child permanence (order split at the invoicing) reopened
        # for ordering becomes an independent offer: keeping the link
        # with its booked parent would mix two lifecycles and keep the
        # reopened offer out of the member menus.
        if permanence.master_permanence_id is not None:
            Permanence.objects.filter(id=permanence_id).update(
                master_permanence=None
            )
            self.stdout.write("  master_permanence link broken (child made independent)")

        Permanence.objects.filter(id=permanence_id).update(
            status=new_status,
            is_updated_on=now,
            automatic_closing_date=auto_closing_date_value,
            reminder_sent_at=reminder_sent_at_value,
            # A reopened permanence must not serve a stale order list:
            # the export is regenerated at the next closing.
            export_xlsx="",
            export_generated_on=None,
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Permanence {permanence_id} reopened to {new_status}."
            )
        )
