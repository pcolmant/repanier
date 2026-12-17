import datetime

from django.core.validators import MinValueValidator
from django.db import transaction
from django.db.models import F, Sum, Q, DecimalField
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.formats import date_format, number_format
from django.utils.html import format_html
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _

from django.conf import settings
from django.db import models
from repanier.fields.RepanierMoneyField import RepanierMoney
from repanier.const import (
    DECIMAL_ONE,
    DECIMAL_ZERO,
    EMPTY_STRING,
    LUT_BANK_NOTE,
    ORDER_CONFIRMATION_GRACE,
    OrderConfirmedBy,
    RoundUpTo,
    SaleStatus,
)
from repanier.fields.RepanierMoneyField import ModelRepanierMoneyField
from repanier.models.deliveryboard import DeliveryBoard
from repanier.tools import create_or_update_one_cart_item, round_gov_be


class Invoice(models.Model):
    permanence = models.ForeignKey(
        "Permanence", verbose_name=_("Sale"), on_delete=models.PROTECT, db_index=True
    )
    status = models.CharField(
        max_length=3,
        choices=SaleStatus.choices,
        default=SaleStatus.PLANNED,
        verbose_name=_("Status"),
    )
    date_previous_balance = models.DateField(
        _("Date previous balance"), default=datetime.date.today
    )
    previous_balance = ModelRepanierMoneyField(
        _("Previous balance"), max_digits=8, decimal_places=2, default=DECIMAL_ZERO
    )
    # Calculated with Purchase
    total_price_with_tax = ModelRepanierMoneyField(
        _("Accounted for incl. VAT"), default=DECIMAL_ZERO, max_digits=8, decimal_places=2
    )
    delta_price_with_tax = ModelRepanierMoneyField(
        _("Total amount"),
        help_text=_("Purchase to add amount incl. VAT"),
        default=DECIMAL_ZERO,
        max_digits=8,
        decimal_places=2,
    )
    delta_transport = ModelRepanierMoneyField(
        _("Shipping cost"),
        help_text=_("Transport to add"),
        default=DECIMAL_ZERO,
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    total_vat = ModelRepanierMoneyField(
        _("VAT"), default=DECIMAL_ZERO, max_digits=9, decimal_places=4
    )
    delta_vat = ModelRepanierMoneyField(
        _("VAT to add"), default=DECIMAL_ZERO, max_digits=9, decimal_places=4
    )
    total_deposit = ModelRepanierMoneyField(
        _("Deposit"),
        help_text=_("Surcharge"),
        default=DECIMAL_ZERO,
        max_digits=8,
        decimal_places=2,
    )
    bank_amount_in = ModelRepanierMoneyField(
        _("Cash in"),
        help_text=_("Payment on the account"),
        max_digits=8,
        decimal_places=2,
        default=DECIMAL_ZERO,
    )
    bank_amount_out = ModelRepanierMoneyField(
        _("Cash out"),
        help_text=_("Payment from the account"),
        max_digits=8,
        decimal_places=2,
        default=DECIMAL_ZERO,
    )
    date_balance = models.DateField(_("Balance date"), default=datetime.date.today)
    balance = ModelRepanierMoneyField(
        _("Balance"), max_digits=8, decimal_places=2, default=DECIMAL_ZERO
    )

    def get_delta_price_with_tax(self):
        return self.delta_price_with_tax.amount

    def get_abs_delta_price_with_tax(self):
        return (
            -self.delta_price_with_tax
            if self.delta_price_with_tax.amount < DECIMAL_ZERO
            else self.delta_price_with_tax
        )

    def calculate_order_rounding(self):
        if settings.REPANIER_SETTINGS_ROUND_INVOICES:
            total_price = (
                self.total_price_with_tax.amount
                + self.delta_price_with_tax.amount
                + self.delta_transport.amount
            )
            total_price_gov_be = round_gov_be(total_price)
            self.delta_price_with_tax.amount += total_price_gov_be - total_price

    def __str__(self):
        return _("Accounting entry")

    class Meta:
        abstract = True


class CustomerInvoice(Invoice):
    pickup_slot = models.ForeignKey(
        "PickupSlot",
        verbose_name=_("Pickup slot"),
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="customer_invoices",
    )

    def set_pickup_slot(self, pickup_slot):
        if pickup_slot is not None:
            if pickup_slot.distribution_event.permanence_id != self.permanence_id:
                raise ValueError(
                    "Pickup slot must belong to the invoice permanence."
                )
        self.pickup_slot = pickup_slot
        self.save(update_fields=["pickup_slot"])
    customer = models.ForeignKey(
        "Customer", verbose_name=_("Customer"), on_delete=models.PROTECT
    )
    customer_charged = models.ForeignKey(
        "Customer",
        verbose_name=_("Customer"),
        related_name="invoices_paid",
        blank=True,
        null=True,
        on_delete=models.PROTECT,
        db_index=True,
    )
    delivery = models.ForeignKey(
        "DeliveryBoard",
        verbose_name=_("Delivery board"),
        null=True,
        blank=True,
        default=None,
        on_delete=models.PROTECT,
    )
    # IMPORTANT: default = True -> for the order form, to display nothing at the begin of the order
    # is_order_confirm_send and total_price_with_tax = 0 --> display nothing
    # otherwise display
    # - send a mail with the order to me
    # - confirm the order (if REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER) and send a mail with the order to me
    # - mail send to XYZ
    # - order confirmed (if REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER) and mail send to XYZ
    is_order_confirm_send = models.BooleanField(
        _("Confirmation of the order send"), choices=settings.LUT_CONFIRM, default=False
    )
    order_confirmed_at = models.DateTimeField(
        _("Order confirmed at"), null=True, blank=True, default=None
    )
    # "member" or "admin": who laid the confirmation. A category, never
    # a personal name (the confirmation must survive anonymization).
    order_confirmed_by = models.CharField(
        _("Order confirmed by"), max_length=10, blank=True, default=EMPTY_STRING
    )
    # SHA-256 of the canonical snapshot of the confirmed order: the
    # proof that the downloaded / mailed document reflects the basket
    # confirmed at order_confirmed_at. Kept when the confirmation is
    # cancelled by a modification: it stays the reference of the last
    # member confirmation (the confirmed floor).
    order_seal = models.CharField(
        _("Order seal"), max_length=64, blank=True, default=EMPTY_STRING
    )
    # When the unconfirmed part of the order (the delta above the
    # confirmed floor) stops reserving stock: last modification +
    # ORDER_CONFIRMATION_GRACE. Null = no countdown (confirmed order,
    # reopened round, or legacy invoice awaiting its lazy deadline).
    reservation_expires_at = models.DateTimeField(
        _("Reservation expires at"), null=True, blank=True, default=None, db_index=True
    )
    # One-shot: the member may extend the countdown by one hour, once.
    # The flag survives the modifications and the reopen flows.
    reservation_extended_at = models.DateTimeField(
        _("Reservation extended at"), null=True, blank=True, default=None
    )
    invoice_sort_order = models.IntegerField(
        _("Accounting entry sort order"), default=None, blank=True, null=True, db_index=True
    )
    price_list_multiplier = models.DecimalField(
        _(
            "Delivery point coefficient applied to the producer tariff to calculate the customer tariff"
        ),
        default=DECIMAL_ONE,
        max_digits=5,
        decimal_places=4,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    transport = ModelRepanierMoneyField(
        _("Shipping cost"),
        default=DECIMAL_ZERO,
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    min_transport = ModelRepanierMoneyField(
        _("Minimum order amount for free shipping cost"),
        help_text=_("This is the minimum order amount to avoid shipping cost."),
        default=DECIMAL_ZERO,
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    is_group = models.BooleanField(_("Group"), default=False)
    # Membership fee snapshot: the renewal date the customer had BEFORE
    # close_order() forced the fee. Revert flows (cancel_invoice,
    # cancel_delivery) restore the customer renewal date from it;
    # restore_delivery and a re-invoicing re-apply the extension from it.
    membership_fee_valid_until_save = models.DateField(
        _("Membership fee valid until, before this permanence"),
        default=None,
        blank=True,
        null=True,
    )

    def cancel_membership_fee_extension(self):
        """Restore the renewal date the customer had before close_order()
        forced the membership fee.

        No-op when the fee was never forced (no snapshot). Never shortens
        a date extended by another permanence: the update only fires when
        the current date is still the one this permanence computed."""
        from repanier.models.customer import Customer

        if self.membership_fee_valid_until_save is not None:
            Customer.objects.filter(
                id=self.customer_id,
                membership_fee_valid_until__gt=self.membership_fee_valid_until_save,
            ).update(
                membership_fee_valid_until=self.membership_fee_valid_until_save
            )

    def restore_membership_fee_extension(self):
        """Re-apply the membership extension computed at close time, when
        a cancellation has been cancelled. Idempotent: in the normal flow
        close_order() already extended the date, and the update only fires
        when the current date is the snapshot itself."""
        from repanier.models.customer import Customer

        if self.membership_fee_valid_until_save is not None:
            valid_until = Customer.compute_membership_fee_valid_until(
                self.membership_fee_valid_until_save
            )
            Customer.objects.filter(
                id=self.customer_id,
                membership_fee_valid_until__lt=valid_until,
            ).update(membership_fee_valid_until=valid_until)

    def get_abs_delta_vat(self):
        return abs(self.delta_vat)

    def get_total_price_with_tax(self, customer_charged=False):
        """Return the amount to display/pay for this customer invoice.

        Contract (intentional, not a bug):
        - self-payer (``customer_id == customer_charged_id``): returns the
          payable amount (``RepanierMoney``), including deltas/transport.
        - charged to another invoice/group before invoicing, or when
          ``customer_charged=False``: returns this customer's own
          ``total_price_with_tax`` amount (``RepanierMoney``).
        - charged to another invoice/group, invoiced, and
          ``customer_charged=True``: returns the payer ``Customer`` object
          (``customer_charged`` FK, i.e. the group). This is deliberate so
          callers can know the group pays and the individual member is not the
          payer; callers must handle this case explicitly (do not assume a
          money amount).
        """
        if self.customer_id == self.customer_charged_id:
            return (
                self.total_price_with_tax
                + self.delta_price_with_tax
                + self.delta_transport
            )
        else:
            if self.status < SaleStatus.INVOICED or not customer_charged:
                return self.total_price_with_tax
            else:
                return self.customer_charged

    def get_total_price_wo_tax(self):
        return self.get_total_price_with_tax() - self.get_total_tax()

    def get_total_tax(self):
        # round to 2 decimals
        return RepanierMoney(self.total_vat.amount + self.delta_vat.amount)

    def is_pending(self):
        return self.status < SaleStatus.CLOSED

    def is_invoiced(self):
        return self.status == SaleStatus.INVOICED

    def is_archived(self):
        return self.status == SaleStatus.ARCHIVED

    def is_cancelled(self):
        return self.status == SaleStatus.CANCELLED
    @classmethod
    def get_or_create_invoice(cls, permanence_id, customer_id, status):
        customer_invoice = CustomerInvoice.objects.filter(
            permanence_id=permanence_id, customer_id=customer_id
        ).first()
        if customer_invoice is None:
            customer_invoice = CustomerInvoice.objects.create(
                permanence_id=permanence_id,
                customer_id=customer_id,
                customer_charged_id=customer_id,
                status=status,
            )
            customer_invoice.set_order_delivery(delivery=None)
            customer_invoice.save()
        return customer_invoice

    @property
    def has_purchase(self):
        if (
            self.total_price_with_tax.amount != DECIMAL_ZERO
            or self.is_order_confirm_send
        ):
            return True

        from repanier.models.purchase import PurchaseWoReceiver

        result_set = PurchaseWoReceiver.objects.filter(
            permanence_id=self.permanence_id, customer_invoice_id=self.id
        ).aggregate(
            qty_ordered=Sum(
                "quantity_ordered",
                output_field=DecimalField(
                    max_digits=9, decimal_places=4, default=DECIMAL_ZERO
                ),
            ),
            qty_invoiced=Sum(
                "quantity_invoiced",
                output_field=DecimalField(
                    max_digits=9, decimal_places=4, default=DECIMAL_ZERO
                ),
            ),
        )
        qty_ordered = (
            result_set["qty_ordered"]
            if result_set["qty_ordered"] is not None
            else DECIMAL_ZERO
        )
        qty_invoiced = (
            result_set["qty_invoiced"]
            if result_set["qty_invoiced"] is not None
            else DECIMAL_ZERO
        )
        return qty_ordered != DECIMAL_ZERO or qty_invoiced != DECIMAL_ZERO

    def is_confirm_disabled(self, permanence):
        """The confirm step is locked until the basket contains an order
        and, on a permanence with delivery points, a delivery is chosen.
        Everything is locked once the permanence is no longer open."""
        if self.status == SaleStatus.OPENED:
            return (
                permanence.with_delivery_point and self.delivery is None
            ) or not self.has_purchase
        return True

    def get_html_my_order_confirmation(
        self,
        permanence,
        is_basket=False,
        basket_message=EMPTY_STRING,
        delivery_message=EMPTY_STRING,
    ):
        """Render the order confirmation box.

        The markup lives in repanier/order_confirmation_box.html; the
        AJAX callers inject the returned fragment into
        #span_btn_confirm_order. Displayed on the basket page, or on the
        order page when the group forces the confirmation step.
        """
        if (
            not is_basket
            and not settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
            and not delivery_message
        ):
            # No confirmation step and no delivery-point selector to show on
            # the order page: keep the page compact (basket page still shows it).
            confirm_box = EMPTY_STRING
        else:
            from repanier.models.distribution import PickupSlot
            from repanier.models.distribution import DistributionEvent

            pickup_slots = (
                PickupSlot.objects.filter(
                    distribution_event__permanence_id=permanence.id
                )
                if is_basket and self.status == SaleStatus.OPENED
                else PickupSlot.objects.none()
            )
            confirm_button_label = EMPTY_STRING
            summary_download_url = EMPTY_STRING
            # Without the mandatory confirmation there is no seal: the
            # downloadable document is the basket itself, not a
            # confirmation.
            download_label = (
                _("Download my confirmation (Excel)")
                if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
                else _("Download my basket (Excel)")
            )
            confirm_disabled_reason = EMPTY_STRING
            if self.is_order_confirm_send:
                # Nothing to confirm.
                show_confirm_basket = False
                show_goto_basket = False
            else:
                # The confirm button (basket page) and the go to basket
                # link (order page) replace each other. Both only make
                # sense while the orders are open: closed orders keep
                # the closed-orders message alone.
                show_confirm_basket = is_basket and self.status == SaleStatus.OPENED
                show_goto_basket = bool(
                    settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
                    and not is_basket
                    and self.status == SaleStatus.OPENED
                )
                if is_basket:
                    if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
                        confirm_button_label = _("Confirm my order")
                    else:
                        # No email summary: the member downloads the
                        # document directly, which spares a mail per
                        # basket. Same conditions as the replaced
                        # button: open orders, deliverable basket.
                        if (
                            self.status == SaleStatus.OPENED
                            and not self.is_confirm_disabled(permanence)
                        ):
                            summary_download_url = reverse(
                                "repanier:download_order_confirmation",
                                args=(self.id,),
                            )
                if is_basket and self.is_confirm_disabled(permanence):
                    # An explicit reason under the disabled button.
                    if self.status != SaleStatus.OPENED:
                        confirm_disabled_reason = _("Orders are closed.")
                    elif permanence.with_delivery_point and self.delivery is None:
                        confirm_disabled_reason = _("Choose a delivery point first.")
                    else:
                        confirm_disabled_reason = _(
                            "Add a product to your basket first."
                        )

            if self.order_confirmed_at is not None:
                order_confirmed_at_display = date_format(
                    timezone.localtime(self.order_confirmed_at), "DATETIME_FORMAT"
                )
            else:
                order_confirmed_at_display = EMPTY_STRING
            # The seal text leads with the timestamp and names the
            # delivery point when the basket is tied to one: that is
            # where the member will be served.
            if not self.is_order_confirm_send:
                confirmed_label = EMPTY_STRING
            elif self.delivery is not None and order_confirmed_at_display:
                confirmed_label = _(
                    "Basket confirmed on {datetime}. Your delivery point is {delivery_point}."
                ).format(
                    datetime=order_confirmed_at_display,
                    delivery_point=self.delivery.get_delivery_display(),
                )
            elif order_confirmed_at_display:
                confirmed_label = _("Basket confirmed on {datetime}.").format(
                    datetime=order_confirmed_at_display
                )
            else:
                confirmed_label = _("Order confirmed")
            if self.may_download_order_confirmation:
                download_url = reverse(
                    "repanier:download_order_confirmation", args=(self.id,)
                )
            else:
                download_url = EMPTY_STRING
            # Modified after its confirmation: the last sealed
            # document stays available from the journal.
            last_confirmation_url = EMPTY_STRING
            if not self.is_order_confirm_send and self.order_confirmed_at is not None:
                from repanier.models.order_confirmation import OrderConfirmation

                if OrderConfirmation.objects.filter(
                    customer_invoice_id=self.id
                ).exists():
                    last_confirmation_url = reverse(
                        "repanier:download_order_confirmation_entry", args=(self.id,)
                    )

            # Reservation countdown: mirrors the server-side rule - the
            # unconfirmed delta (above the confirmed floor) stops
            # reserving stock one hour after the last modification.
            reservation_deadline_iso = EMPTY_STRING
            reservation_url = EMPTY_STRING
            reservation_initial_display = EMPTY_STRING
            reservation_danger = False
            has_confirmed_floor = False
            may_extend_reservation = False
            reservation_extend_url = EMPTY_STRING
            if (
                not self.is_order_confirm_send
                and self.status == SaleStatus.OPENED
                and settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
            ):
                if self.reservation_expires_at is None and self.has_purchase:
                    # Invoice from before the countdown existed: arm it
                    # now (the start rule: only when none is running).
                    from repanier.tools import start_reservation_deadline

                    start_reservation_deadline(self.id)
                    self.refresh_from_db(fields=["reservation_expires_at"])
                if self.reservation_expires_at is not None:
                    reservation_deadline_iso = self.reservation_expires_at.isoformat()
                    # Initial paint of the countdown: the server renders
                    # the remaining time and the warning/danger colour
                    # so the box never flashes yellow-then-red.
                    remaining_seconds = max(
                        0,
                        int(
                            (self.reservation_expires_at - timezone.now()).total_seconds()
                        ),
                    )
                    reservation_danger = remaining_seconds <= 600
                    minutes, seconds = divmod(remaining_seconds, 60)
                    hours, minutes = divmod(minutes, 60)
                    reservation_initial_display = (
                        "{}:{:02d}:{:02d}".format(hours, minutes, seconds)
                        if hours
                        else "{:02d}:{:02d}".format(minutes, seconds)
                    )
                    reservation_url = "{}?pe={}&ba={}".format(
                        reverse("repanier:reservation_status_ajax"),
                        permanence.id,
                        1 if is_basket else 0,
                    )
                    from repanier.models.purchase import PurchaseWoReceiver

                    has_confirmed_floor = (
                        PurchaseWoReceiver.objects.filter(customer_invoice_id=self.id)
                        .aggregate(sum_floor=Sum("quantity_confirmed"))["sum_floor"]
                        or DECIMAL_ZERO
                    ) > DECIMAL_ZERO
                    # One extension of one hour, offered within the
                    # last ten minutes: the button is armed here and
                    # revealed by the countdown JS; the server rules on
                    # the extend call.
                    if self.reservation_extended_at is None:
                        may_extend_reservation = True
                        reservation_extend_url = "{}?pe={}&ba={}".format(
                            reverse("repanier:reservation_extend_ajax"),
                            permanence.id,
                            1 if is_basket else 0,
                        )

            # The box holds nothing (closed orders, confirmed basket
            # without a downloadable document...): no empty card, the
            # span stays empty.
            if not any(
                (
                    basket_message,
                    delivery_message,
                    pickup_slots,
                    self.is_order_confirm_send,
                    reservation_deadline_iso,
                    has_confirmed_floor and not self.is_order_confirm_send,
                    show_goto_basket,
                    show_confirm_basket,
                )
            ):
                return {"#span_btn_confirm_order": mark_safe(EMPTY_STRING)}

            confirm_box = render_to_string(
                "repanier/order_confirmation_box.html",
                {
                    "basket_message": basket_message,
                    # Produced by repanier itself, not user input: keep it
                    # as html.
                    "delivery_message": mark_safe(delivery_message),
                    "is_order_confirm_send": self.is_order_confirm_send,
                    "order_confirmed_at_display": order_confirmed_at_display,
                    "confirmed_label": confirmed_label,
                    "download_url": download_url,
                    "download_label": download_label,
                    "last_confirmation_url": last_confirmation_url,
                    "confirm_disabled_reason": confirm_disabled_reason,
                    "reservation_deadline_iso": reservation_deadline_iso,
                    "reservation_initial_display": reservation_initial_display,
                    "reservation_danger": reservation_danger,
                    "reservation_url": reservation_url,
                    "has_confirmed_floor": has_confirmed_floor,
                    "may_extend_reservation": may_extend_reservation,
                    "reservation_extend_url": reservation_extend_url,
                    "reservation_extended": self.reservation_extended_at is not None,
                    "confirm_basket": show_confirm_basket,
                    "summary_download_url": summary_download_url,
                    "goto_basket": show_goto_basket,
                    "confirm_disabled": self.is_confirm_disabled(permanence),
                    "confirm_button_label": confirm_button_label,
                    "order_url": permanence.get_order_url(),
                    "pickup_slots": pickup_slots,
                    "selected_pickup_slot_id": self.pickup_slot_id,
                    "uncertain_arrival": is_basket and DistributionEvent.objects.filter(
                        permanence_id=permanence.id, offer__is_uncertain_arrival=True
                    ).exists(),
                },
            )
        return {"#span_btn_confirm_order": mark_safe(confirm_box)}

    def get_html_select_delivery_point(self, permanence, status, is_basket=False):
        if status == SaleStatus.OPENED and permanence.with_delivery_point:
            has_delivery_points = True
            if self.delivery is not None:
                label = self.delivery.get_delivery_customer_display()
            else:
                if self.customer.group is not None:
                    qs = DeliveryBoard.objects.filter(
                        Q(
                            permanence_id=permanence.id,
                            delivery_point__group_id=self.customer.group_id,
                            status=SaleStatus.OPENED,
                        )
                        | Q(
                            permanence_id=permanence.id,
                            delivery_point__group__isnull=True,
                            status=SaleStatus.OPENED,
                        )
                    )

                else:
                    qs = DeliveryBoard.objects.filter(
                        permanence_id=permanence.id,
                        delivery_point__group__isnull=True,
                        status=SaleStatus.OPENED,
                    )

                if qs.exists():
                    label = _("Please select a delivery point")
                    CustomerInvoice.objects.filter(
                        permanence_id=permanence.id, customer_id=self.customer_id
                    ).update(status=SaleStatus.OPENED)
                else:
                    has_delivery_points = False
                    label = _(
                        "No delivery point is open for you. You cannot place an order."
                    )
                    # IMPORTANT :
                    # 1 / This prohibits to place an order into the customer UI
                    # 2 / task_order.close_send_order will delete any CLOSED orders without any delivery point
                    CustomerInvoice.objects.filter(
                        permanence_id=permanence.id, customer_id=self.customer_id
                    ).update(status=SaleStatus.CLOSED)

            if self.customer_id != self.customer_charged_id:
                msg_transport = EMPTY_STRING
            else:
                if self.transport.amount <= DECIMAL_ZERO:
                    msg_transport = EMPTY_STRING
                elif self.min_transport.amount > DECIMAL_ZERO:
                    msg_transport = _(
                        "The shipping costs for this delivery point amount to "
                        "%(transport)s for orders of less than %(min_transport)s."
                    ) % {
                        "transport": self.transport,
                        "min_transport": self.min_transport,
                    }
                else:
                    msg_transport = _(
                        "The shipping costs for this delivery point amount to "
                        "%(transport)s."
                    ) % {"transport": self.transport}

            # The markup lives in repanier/bootstrap5_delivery_dropdown.html:
            # a Bootstrap 5 dropdown, like the quantity ones.
            msg_delivery = render_to_string(
                "repanier/bootstrap5_delivery_dropdown.html",
                {
                    "permanence_id": permanence.id,
                    "label": label,
                    "has_delivery_points": has_delivery_points,
                    "msg_transport": msg_transport,
                    "is_basket": is_basket,
                },
            )
        else:
            msg_delivery = EMPTY_STRING
        return msg_delivery

    @transaction.atomic
    def confirm_order(self, actor=OrderConfirmedBy.MEMBER):
        from repanier.models.purchase import PurchaseWoReceiver

        # The floor always follows the confirmed quantities: the admin
        # re-signing a confirmed order revalidates the new quantities.
        PurchaseWoReceiver.objects.filter(customer_invoice__id=self.id).update(
            quantity_confirmed=F("quantity_ordered")
        )
        # Lay the seal: the caller persists the invoice. Re-signing the
        # same basket keeps the original timestamp: the equality of the
        # seal proves the content is unchanged since that confirmation.
        new_seal = self._compute_order_seal()
        self.is_order_confirm_send = True
        if self.order_seal and new_seal == self.order_seal:
            # Same content as the last confirmation: the previous
            # timestamp stays the proof, no new journal entry.
            pass
        else:
            self.order_confirmed_at = timezone.now()
            self.order_confirmed_by = actor
            self.order_seal = new_seal
            self._record_confirmation()
        # The whole basket is confirmed: the countdown is hidden. Its
        # deadline keeps running in the background — a later
        # modification (which cancels the confirmation) resurfaces the
        # same window instead of granting a fresh hour.

    def _record_confirmation(self):
        """Append the confirmation to the journal (never updated nor
        deleted)."""
        from repanier.models.order_confirmation import OrderConfirmation

        OrderConfirmation.record(
            self,
            actor=self.order_confirmed_by,
            seal=self.order_seal,
            confirmed_at=self.order_confirmed_at,
            snapshot=self._order_snapshot()[1],
        )

    def has_superseded_member_confirmation(self):
        """A member confirmation exists in the journal and the current
        seal (laid by the admin, or re-signed on a reopen) differs from
        it: the responsible should check the order with the member."""
        from repanier.models.order_confirmation import OrderConfirmation

        return bool(self.order_seal) and OrderConfirmation.objects.filter(
            customer_invoice_id=self.id,
            confirmed_by=OrderConfirmedBy.MEMBER,
        ).exclude(seal=self.order_seal).exists()

    def _order_snapshot(self):
        """Canonical snapshot of the order: (canonical, display).

        The canonical payload is the source of truth hashed by the
        seal: the invoice context (delivery, pickup slot, price list
        multiplier, paying customer) and every ordered line, sorted by
        offer item, with its quantity, customer unit price, unit
        deposit and order unit. No translated label: the seal must be
        stable across languages and renderings.

        The display snapshot adds the labels (permanence, customer,
        producer, product names): excluded from the seal, it feeds the
        journal and the "download the last confirmation" workbook.
        """
        from repanier.apps import REPANIER_SETTINGS_CURRENCY_XLSX
        from repanier.models.purchase import PurchaseWoReceiver

        lines = []
        display_lines = []
        purchases = (
            PurchaseWoReceiver.objects.filter(
                Q(quantity_ordered__gt=DECIMAL_ZERO)
                | Q(quantity_invoiced__gt=DECIMAL_ZERO),
                customer_invoice_id=self.id,
            )
            .select_related("offer_item", "offer_item__producer")
            .order_by("offer_item_id")
        )
        for purchase in purchases:
            offer_item = purchase.offer_item
            unit_price = offer_item.get_customer_unit_price(
                self.price_list_multiplier
            )
            deposit = offer_item.unit_deposit.amount
            # The effective quantity: ordered while the orders are
            # open, invoiced from the sending on (the admin may have
            # adjusted it, e.g. with the rule of 3). A re-signing at
            # the SEND status seals the adjusted quantities.
            quantity = purchase.get_producer_quantity()
            lines.append(
                [
                    purchase.offer_item_id,
                    purchase.producer_id,
                    str(quantity),
                    str(unit_price),
                    str(deposit),
                    str(offer_item.order_unit),
                ]
            )
            display_lines.append(
                {
                    "offer_item_id": purchase.offer_item_id,
                    "long_name": offer_item.long_name_v2,
                    "producer": offer_item.producer.short_profile_name,
                    "quantity": str(quantity),
                    "unit_price": str(unit_price),
                    "unit_deposit": str(deposit),
                    "order_unit": str(offer_item.order_unit),
                    "order_unit_label": offer_item.get_order_unit_display(),
                }
            )
        header = {
            "permanence_id": self.permanence_id,
            "customer_id": self.customer_id,
            "customer_charged_id": self.customer_charged_id,
            "delivery_id": self.delivery_id,
            "pickup_slot_id": self.pickup_slot_id,
            "price_list_multiplier": str(self.price_list_multiplier),
            "currency": str(REPANIER_SETTINGS_CURRENCY_XLSX or ""),
        }
        canonical = dict(header, lines=lines)
        display = dict(
            header,
            lines=display_lines,
            permanence=str(self.permanence),
            customer=str(self.customer),
        )
        return canonical, display

    def _compute_order_seal(self):
        """SHA-256 of the canonical snapshot of the confirmed order."""
        import hashlib
        import json

        canonical, _ = self._order_snapshot()
        return hashlib.sha256(
            json.dumps(canonical, sort_keys=True).encode("utf-8")
        ).hexdigest()

    @transaction.atomic
    def cancel_confirm_order(self):
        if self.is_order_confirm_send:
            # Change of confirmation status. The seal and its timestamp
            # are kept: they remain the reference of the last member
            # confirmation, i.e. of the confirmed floor. The previously
            # confirmed quantities keep reserving the stock. The
            # reservation deadline is left untouched: it keeps running
            # (a fresh one is only armed if none ever was), the window
            # is never pushed by a modification.
            self.is_order_confirm_send = False
            return True
        else:
            # No change of confirmation status
            return False

    @property
    def is_reservation_expired(self):
        if not settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
            # Without the forced confirmation, an unconfirmed order is
            # never provisional: nothing expires.
            return False
        return (
            not self.is_order_confirm_send
            and not self.is_group
            and self.reservation_expires_at is not None
            and self.reservation_expires_at < timezone.now()
        )

    @property
    def may_extend_reservation(self):
        """The extension is offered (and accepted by the server) only
        within the last ten minutes of the countdown, and only once
        per order."""
        if not settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
            return False
        import datetime

        return (
            not self.is_order_confirm_send
            and not self.is_group
            and self.reservation_extended_at is None
            and self.reservation_expires_at is not None
            and timezone.now()
            >= self.reservation_expires_at - datetime.timedelta(minutes=10)
            and timezone.now() < self.reservation_expires_at
        )

    def _revert_to_floor(self):
        """Bring every purchase back to its confirmed floor: the
        unconfirmed delta dies, the previously confirmed quantities
        survive. A never confirmed order has a zero floor: everything
        is cancelled. Returns True when something was reverted."""
        from repanier.models.purchase import PurchaseWoReceiver

        reverted = False
        for purchase in PurchaseWoReceiver.objects.filter(
            customer_invoice_id=self.id
        ).select_for_update():
            if purchase.quantity_ordered > purchase.quantity_confirmed:
                purchase.set_quantity(purchase.quantity_confirmed)
                purchase.set_comment(_("Unconfirmed qty removed"))
                purchase.save()
                reverted = True
        self.calculate_order_amount()
        self.reservation_expires_at = None
        return reverted

    @transaction.atomic
    def _restore_confirmation_if_sealed(self):
        """After a revert to the floor: when the remaining content is
        byte-for-byte the one the member last confirmed, the
        confirmation is restored with its original timestamp."""
        if self.order_seal and self._compute_order_seal() == self.order_seal:
            self.is_order_confirm_send = True
            return True
        return False

    @transaction.atomic
    def expire_reservation(self):
        """The reservation countdown ran out: the unconfirmed delta
        stops reserving stock and is reverted to the confirmed floor.

        If the reverted content hashes back to the kept seal, the
        confirmation is restored with its original timestamp: the order
        is exactly the one the member confirmed, nothing new was
        agreed. Returns "restored", "reverted" or None (nothing to do).

        Owns its transaction: the AJAX views calling it are not atomic,
        and the row lock (select_for_update) requires one.
        """
        if self.is_group or self.is_order_confirm_send:
            return None
        # Lock the row: a member coming back and a concurrent countdown
        # may reach the same invoice at the same moment.
        locked = CustomerInvoice.objects.select_for_update().get(pk=self.pk)
        if locked.is_order_confirm_send or not locked.is_reservation_expired:
            return None
        self.reservation_expires_at = locked.reservation_expires_at
        reverted = self._revert_to_floor()
        result = "reverted"
        if reverted and self._restore_confirmation_if_sealed():
            result = "restored"
        self.save()
        return result

    @classmethod
    def re_sign_confirmations(cls, customer_invoice_ids):
        """Admin paths that modify the purchases outside of the member
        order screens (rule of 3, cash register adjustments): the
        confirmed invoices of the set are re-signed by the admin, the
        same way as a reopen. A seal that still matches the content is
        kept untouched, with its original timestamp."""
        re_signed = 0
        for customer_invoice in cls.objects.filter(
            id__in=list(customer_invoice_ids),
            is_order_confirm_send=True,
            is_group=False,
        ):
            before = customer_invoice.order_seal
            customer_invoice.confirm_order(actor=OrderConfirmedBy.ADMIN)
            if customer_invoice.order_seal != before:
                customer_invoice.save(
                    update_fields=[
                        "order_confirmed_at",
                        "order_confirmed_by",
                        "order_seal",
                        "reservation_expires_at",
                    ]
                )
                re_signed += 1
        return re_signed

    @classmethod
    def re_sign_all_confirmations(cls, permanence_id):
        """Reopen flows (back to scheduled, reopen to scheduled, reopen
        of a closed order): the confirmed orders keep their
        confirmation, re-signed on the basis of the current quantities
        (the admin may have modified them at the closing). A seal that
        still matches the content is kept untouched, with its original
        timestamp; the others are re-signed by the admin. The members
        may modify their order again, which cancels the confirmation
        flag but keeps the seal as the reference of the floor."""
        return cls.re_sign_confirmations(
            cls.objects.filter(permanence_id=permanence_id).values_list(
                "id", flat=True
            )
        )

    @transaction.atomic
    def set_order_delivery(self, delivery):
        # Don't use delivery_id because it won't reload customer_invoice.delivery
        # Important
        # If it's an invoice for a group:
        #   self.is_group == True
        #   self.price_list_multiplier == DECIMAL_ONE
        #   self.customer_charged_id == self.customer_id
        # Else:
        #   self.price_list_multiplier may vary
        #   If it's an invoice for a member of a group :
        #       self.customer_charged_id != self.customer_id
        #       self.customer_charged_id == owner of the group
        #       self.price_list_multiplier == self.customer_charged.price_list_multiplier
        #   Else:
        #       self.customer_charged_id == self.customer_id
        #       self.price_list_multiplier == self.customer.price_list_multiplier
        if delivery is None:
            delivery_point = None
            if self.permanence.with_delivery_point:
                # If the customer is member of a group set the group as default delivery point
                group_id = self.customer.group_id
                if group_id is not None:
                    default_delivery = DeliveryBoard.objects.filter(
                        permanence_id=self.permanence_id,
                        delivery_point__group_id=group_id,
                    ).first()
                    if default_delivery is not None:
                        delivery = default_delivery
                        delivery_point = default_delivery.delivery_point
        else:
            delivery_point = delivery.delivery_point
        self.delivery = delivery

        if delivery_point is None:
            self.customer_charged = self.customer
            self.price_list_multiplier = self.customer.price_list_multiplier
            self.transport.amount = DECIMAL_ZERO
            self.min_transport.amount = DECIMAL_ZERO
        else:
            group = delivery_point.group
            if group is None:
                self.customer_charged = self.customer
                self.price_list_multiplier = self.customer.price_list_multiplier
                self.transport = delivery_point.transport
                self.min_transport = delivery_point.min_transport
            else:
                assert self.customer_id != group.id, "A group may not place an order"
                self.customer_charged = group
                self.price_list_multiplier = DECIMAL_ONE
                self.transport.amount = DECIMAL_ZERO
                self.min_transport.amount = DECIMAL_ZERO

                customer_invoice_charged = CustomerInvoice.objects.filter(
                    permanence_id=self.permanence_id,
                    customer_id=group.id,
                )
                if not customer_invoice_charged.exists():
                    CustomerInvoice.objects.create(
                        permanence_id=self.permanence_id,
                        customer_id=group.id,
                        status=self.status,
                        customer_charged_id=group.id,
                        price_list_multiplier=self.price_list_multiplier,
                        transport=self.transport,
                        min_transport=self.min_transport,
                        is_order_confirm_send=True,
                        is_group=True,
                        delivery=delivery,
                    )

    def calculate_order_amount(self):
        from repanier.models.purchase import PurchaseWoReceiver

        self.delta_price_with_tax.amount = DECIMAL_ZERO
        self.delta_vat.amount = DECIMAL_ZERO

        if self.is_group:
            query_set = PurchaseWoReceiver.objects.filter(
                permanence_id=self.permanence_id,
                customer_invoice__customer_charged_id=self.customer_id,
            )
        else:
            query_set = PurchaseWoReceiver.objects.filter(
                permanence_id=self.permanence_id,
                customer_id=self.customer_id,
            )

        result_set = query_set.aggregate(
            customer_vat=Sum(
                "customer_vat",
                output_field=DecimalField(
                    max_digits=8, decimal_places=4, default=DECIMAL_ZERO
                ),
            ),
            deposit=Sum(
                "deposit",
                output_field=DecimalField(
                    max_digits=8, decimal_places=2, default=DECIMAL_ZERO
                ),
            ),
            selling_price=Sum(
                "selling_price",
                output_field=DecimalField(
                    max_digits=8, decimal_places=2, default=DECIMAL_ZERO
                ),
            ),
        )
        self.total_price_with_tax.amount = (
            result_set["selling_price"]
            if result_set["selling_price"] is not None
            else DECIMAL_ZERO
        )
        self.total_vat.amount = (
            result_set["customer_vat"]
            if result_set["customer_vat"] is not None
            else DECIMAL_ZERO
        )
        self.total_deposit.amount = (
            result_set["deposit"] if result_set["deposit"] is not None else DECIMAL_ZERO
        )

        self.calculate_order_transport()
        self.calculate_order_rounding()

    def calculate_order_transport(self):
        if self.customer_id == self.customer_charged_id:
            # It's an invoice for a group, or of a customer who is not member of a group :
            #   self.customer_charged_id = self.customer_id
            #   self.price_list_multiplier may vary
            if self.transport.amount != DECIMAL_ZERO:
                total_price_with_tax = (
                    self.total_price_with_tax.amount + self.delta_price_with_tax.amount
                )
                if total_price_with_tax != DECIMAL_ZERO:
                    if self.min_transport.amount == DECIMAL_ZERO:
                        self.delta_transport.amount = self.transport.amount
                    elif total_price_with_tax < self.min_transport.amount:
                        self.delta_transport.amount = min(
                            self.min_transport.amount - total_price_with_tax,
                            self.transport.amount,
                        )
                else:
                    self.delta_transport.amount = DECIMAL_ZERO
            else:
                self.delta_transport.amount = DECIMAL_ZERO
        else:
            self.delta_transport.amount = DECIMAL_ZERO

    def create_child(self, new_permanence):
        if self.customer_id != self.customer_charged_id:
            # An invoice must exist for the customer who will be charged
            new_customer_charged_invoice = CustomerInvoice.objects.filter(
                permanence_id=new_permanence.id,
                customer_id=self.customer_charged_id,
            ).only("id")

            if not new_customer_charged_invoice.exists():
                old_customer_charged_invoice = CustomerInvoice.objects.filter(
                    permanence_id=self.permanence_id,
                    customer_id=self.customer_charged_id,
                ).first()
                CustomerInvoice.objects.create(
                    permanence_id=new_permanence.id,
                    customer_id=self.customer_charged_id,
                    customer_charged_id=self.customer_charged_id,
                    delivery_id=old_customer_charged_invoice.delivery_id,
                    is_order_confirm_send=old_customer_charged_invoice.is_order_confirm_send,
                    price_list_multiplier=old_customer_charged_invoice.price_list_multiplier,
                    transport=DECIMAL_ZERO,  # Do not invoice transport twice
                    min_transport=DECIMAL_ZERO,  # Do not invoice transport twice
                    is_group=old_customer_charged_invoice.is_group,
                    status=new_permanence.status,
                )
        return CustomerInvoice.objects.create(
            permanence_id=new_permanence.id,
            customer_id=self.customer_id,
            customer_charged_id=self.customer_charged_id,
            delivery_id=self.delivery_id,
            # The confirmation flag is carried. The seal itself is set
            # by the caller (invoice generation), computed from the
            # actual content of the child: the moved purchases, with
            # the timestamp and the author inherited from the parent
            # confirmation. The child may be reopened on its own, so it
            # needs its own seal.
            is_order_confirm_send=self.is_order_confirm_send,
            price_list_multiplier=self.price_list_multiplier,
            transport=DECIMAL_ZERO,  # Do not invoice transport twice
            min_transport=DECIMAL_ZERO,  # Do not invoice transport twice
            is_group=self.is_group,
            status=new_permanence.status,
        )

    def cancel_if_unconfirmed(self):
        """Closing: the unconfirmed delta dies, the confirmed floor
        survives (the confirmed quantities go to the producer). No
        cancellation mail: the countdown on the order screen is the
        warning, and closing sends no mail to the members anymore."""
        if (
            settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER
            and not self.is_order_confirm_send
            and self.has_purchase
        ):
            self._revert_to_floor()
            # The surviving content is the confirmed floor: when it is
            # byte-for-byte the sealed order, the confirmation is back
            # and the seal stays displayed at the SEND status.
            self._restore_confirmation_if_sealed()
            self.save()

    def cancel(self):
        """Whole order wipe (no delivery point chosen, shell
        cancellation): the confirmed floor dies with it."""
        from repanier.models.purchase import PurchaseWoReceiver

        purchase_qs = PurchaseWoReceiver.objects.filter(customer_invoice_id=self.id)
        for a_purchase in purchase_qs.select_related("customer"):
            create_or_update_one_cart_item(
                customer=a_purchase.customer,
                offer_item_id=a_purchase.offer_item_id,
                q_order=DECIMAL_ZERO,
                batch_job=True,
                comment=_("Qty not confirmed : {}").format(
                    number_format(a_purchase.quantity_ordered, 4)
                ),
            )
        PurchaseWoReceiver.objects.filter(customer_invoice_id=self.id).update(
            quantity_confirmed=DECIMAL_ZERO
        )
        self.reservation_expires_at = None

    def get_delivery_display(self):
        if self.delivery is None:
            return EMPTY_STRING
        return self.delivery.get_delivery_display()

    get_delivery_display.short_description = _("Delivery point")

    @property
    def may_download_order_confirmation(self):
        """The member may download the confirmed order only while the
        order is actually confirmed (the seal alone would offer the
        last confirmed content of a since-modified order) and while the
        document still reflects the sealed snapshot: the export reads
        quantity_ordered up to WAIT_FOR_SEND, and at SEND the copied
        invoiced quantities match. Beyond SEND (booked) the document
        would diverge from the seal.

        On a site without the mandatory confirmation there is no seal:
        the document is the live basket summary, downloadable up to
        SEND. With the mandatory confirmation, the confirmation flag
        is the gate: it is cleared on every modification, so the
        document never shows a stale content — the seal itself is not
        required (baskets confirmed before the seal existed are
        downloadable too)."""
        if not settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
            return self.status <= SaleStatus.SEND
        return (
            self.is_order_confirm_send
            and self.status <= SaleStatus.SEND
        )

    def __str__(self):
        return "{}, {}".format(self.customer, self.permanence)

    class Meta:
        verbose_name = _("Accounting entry")
        verbose_name_plural = _("Accounting entries")
        unique_together = (("permanence", "customer"),)


class ProducerInvoice(Invoice):
    producer = models.ForeignKey(
        "Producer",
        verbose_name=_("Producer"),
        # related_name='producer_invoice',
        on_delete=models.PROTECT,
    )

    to_be_paid = models.BooleanField(
        _("To be booked"), choices=LUT_BANK_NOTE, default=False
    )
    calculated_invoiced_balance = ModelRepanierMoneyField(
        _("Amount due as calculated by Repanier"),
        max_digits=8,
        decimal_places=2,
        default=DECIMAL_ZERO,
    )
    to_be_invoiced_balance = ModelRepanierMoneyField(
        _("Amount claimed by the producers"),
        max_digits=8,
        decimal_places=2,
        default=DECIMAL_ZERO,
    )
    invoice_sort_order = models.IntegerField(
        _("Accounting entry sort order"), default=None, blank=True, null=True, db_index=True
    )
    invoice_reference = models.CharField(
        _("Accounting reference"), max_length=100, blank=True, default=EMPTY_STRING
    )

    def get_negative_previous_balance(self):
        return -self.previous_balance

    def get_negative_balance(self):
        return -self.balance

    def get_total_price_with_tax(self):
        return (
            self.total_price_with_tax + self.delta_price_with_tax + self.delta_transport
        )

    def get_order_json(self):
        a_producer = self.producer
        json_dict = {}
        if a_producer.minimum_order_value.amount > DECIMAL_ZERO:
            ratio = (
                self.total_price_with_tax.amount / a_producer.minimum_order_value.amount
            )
            if ratio >= DECIMAL_ONE:
                ratio = 100
            else:
                ratio *= 100
            json_dict["#order_procent{}".format(a_producer.id)] = "{}%".format(
                number_format(ratio, 0)
            )
        return json_dict

    @classmethod
    def get_or_create_invoice(cls, permanence_id, producer_id, status):
        producer_invoice = ProducerInvoice.objects.filter(
            permanence_id=permanence_id, producer_id=producer_id
        ).first()
        if producer_invoice is None:
            producer_invoice = ProducerInvoice.objects.create(
                permanence_id=permanence_id,
                producer_id=producer_id,
                status=status,
            )
        return producer_invoice

    def calculate_order_amount(self):
        from repanier.models.purchase import PurchaseWoReceiver

        self.delta_price_with_tax.amount = DECIMAL_ZERO
        self.delta_vat.amount = DECIMAL_ZERO

        query_set = PurchaseWoReceiver.objects.filter(
            permanence_id=self.permanence_id,
            producer_id=self.producer_id,
        )

        result_set = query_set.aggregate(
            producer_vat=Sum(
                "producer_vat",
                output_field=DecimalField(
                    max_digits=8, decimal_places=4, default=DECIMAL_ZERO
                ),
            ),
            deposit=Sum(
                "deposit",
                output_field=DecimalField(
                    max_digits=8, decimal_places=2, default=DECIMAL_ZERO
                ),
            ),
            purchase_price=Sum(
                "purchase_price",
                output_field=DecimalField(
                    max_digits=8, decimal_places=2, default=DECIMAL_ZERO
                ),
            ),
        )
        self.total_price_with_tax.amount = (
            result_set["purchase_price"]
            if result_set["purchase_price"] is not None
            else DECIMAL_ZERO
        )
        self.total_vat.amount = (
            result_set["producer_vat"]
            if result_set["producer_vat"] is not None
            else DECIMAL_ZERO
        )
        self.total_deposit.amount = (
            result_set["deposit"] if result_set["deposit"] is not None else DECIMAL_ZERO
        )

        # self.calculate_order_rounding()

    def __str__(self):
        return "{}, {}".format(self.producer, self.permanence)

    class Meta:
        verbose_name = _("Accounting entry")
        verbose_name_plural = _("Accounting entries")
        unique_together = (("permanence", "producer"),)


class CustomerProducerInvoice(models.Model):
    customer = models.ForeignKey(
        "Customer", verbose_name=_("Customer"), on_delete=models.PROTECT
    )
    producer = models.ForeignKey(
        "Producer", verbose_name=_("Producer"), on_delete=models.PROTECT
    )
    permanence = models.ForeignKey(
        "Permanence", verbose_name=_("Sale"), on_delete=models.PROTECT, db_index=True
    )
    # Calculated with Purchase
    total_purchase_with_tax = ModelRepanierMoneyField(
        _("Producer amount booked"),
        help_text=_("Total selling amount vat included"),
        default=DECIMAL_ZERO,
        max_digits=8,
        decimal_places=2,
    )
    # Calculated with Purchase
    total_selling_with_tax = ModelRepanierMoneyField(
        _("Accounted to the customer incl. VAT"),
        help_text=_("Total selling amount vat included"),
        default=DECIMAL_ZERO,
        max_digits=8,
        decimal_places=2,
    )

    def get_html_producer_price_purchased(self):
        if self.total_purchase_with_tax != DECIMAL_ZERO:
            return format_html("<b>{}</b>", self.total_purchase_with_tax)
        return EMPTY_STRING

    get_html_producer_price_purchased.short_description = _("Line amount")
    get_html_producer_price_purchased.admin_order_field = "total_purchase_with_tax"

    @classmethod
    def get_or_create_invoice(cls, permanence_id, customer_id, producer_id):
        customer_producer_invoice = CustomerProducerInvoice.objects.filter(
            permanence_id=permanence_id,
            customer_id=customer_id,
            producer_id=producer_id,
        ).first()
        if customer_producer_invoice is None:
            customer_producer_invoice = CustomerProducerInvoice.objects.create(
                permanence_id=permanence_id,
                customer_id=customer_id,
                producer_id=producer_id,
            )
        return customer_producer_invoice

    def calculate_order_amount(self):
        from repanier.models.purchase import PurchaseWoReceiver

        query_set = PurchaseWoReceiver.objects.filter(
            permanence_id=self.permanence_id,
            producer_id=self.producer_id,
            customer_id=self.customer_id,
        )

        result_set = query_set.aggregate(
            # deposit=Sum(
            #     "deposit",
            #     output_field=DecimalField(
            #         max_digits=8, decimal_places=2, default=DECIMAL_ZERO
            #     ),
            # ),
            purchase_price=Sum(
                "purchase_price",
                output_field=DecimalField(
                    max_digits=8, decimal_places=2, default=DECIMAL_ZERO
                ),
            ),
            selling_price=Sum(
                "selling_price",
                output_field=DecimalField(
                    max_digits=8, decimal_places=2, default=DECIMAL_ZERO
                ),
            ),
        )
        self.total_purchase_with_tax.amount = (
            result_set["purchase_price"]
            if result_set["purchase_price"] is not None
            else DECIMAL_ZERO
        )
        self.total_selling_with_tax.amount = (
            result_set["selling_price"]
            if result_set["selling_price"] is not None
            else DECIMAL_ZERO
        )

    def __str__(self):
        return "{}, {}".format(self.producer, self.customer)

    class Meta:
        unique_together = (("permanence", "customer", "producer"),)


class CustomerSend(CustomerProducerInvoice):
    def __str__(self):
        return "{}, {}".format(self.producer, self.customer)

    class Meta:
        proxy = True
        verbose_name = _("Customer")
        verbose_name_plural = _("Customers")
