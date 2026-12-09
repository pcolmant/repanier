import datetime

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from repanier.models.invoice import CustomerInvoice
from repanier.models.permanence import Permanence


class Command(BaseCommand):
    args = "<none>"
    help = (
        "Expire the reservation countdown of the unconfirmed orders: the"
        " unconfirmed delta (above the confirmed floor) is reverted to the"
        " floor and stops reserving stock. Not needed in the standard cron"
        " any more - the countdown is enforced lazily when the member comes"
        " back and at closing - but it can be run manually."
    )

    def handle(self, *args, **options):
        if not settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
            return

        for permanence in Permanence.objects.filter(status=SaleStatus.OPENED):
            customer_invoice_qs = CustomerInvoice.objects.filter(
                permanence_id=permanence.id,
                is_order_confirm_send=False,
                is_group=False,
                reservation_expires_at__isnull=False,
                reservation_expires_at__lt=timezone.now(),
            )
            for customer_invoice in customer_invoice_qs:
                customer_invoice.expire_reservation()
