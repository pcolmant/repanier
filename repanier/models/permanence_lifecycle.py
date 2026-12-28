"""Lifecycle of a permanence: the SaleStatus flow and its transitions.

scheduled (PLANNED) -> opening -> opened -> closing -> closed -> sending ->
sent -> invoicing -> invoiced -> archived, with cancel paths and
back_to_scheduled. Extracted from repanier/models/permanence.py so the
Permanence model file keeps the fields, the queries and the display
helpers. Pure code move: no behavior change, the test suite covers the
whole flow.
"""

from django.conf import settings
from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone
from menus.menu_pool import menu_pool

from repanier.accounting_policy import AccountingPolicy
from repanier.const import (
    DECIMAL_ZERO,
    EMPTY_STRING,
    BankMovement,
    OrderUnit,
    SaleStatus,
)
from repanier.models.bankaccount import BankAccount
from repanier.models.customer import Customer
from repanier.models.deliveryboard import DeliveryBoard
from repanier.models.invoice import (
    CustomerInvoice,
    CustomerProducerInvoice,
    ProducerInvoice,
)
from repanier.models.offeritem import OfferItem, OfferItemReadOnly
from repanier.models.producer import Producer
from repanier.models.product import Product
from repanier.tools import cap, create_or_update_one_purchase, debug_parameters


class PermanenceLifecycleMixin:
    @transaction.atomic
    def set_status(
            self,
            old_status: SaleStatus,
            new_status: SaleStatus,
            everything=True,
            deliveries_id=(),
            update_payment_date=False,
            payment_date=None,
    ):
        if everything:
            permanence = (
                type(self).objects.select_for_update()
                .filter(id=self.id, status=old_status)
                .exclude(status=new_status)
                .first()
            )
        else:
            permanence = (
                type(self).objects.select_for_update()
                .filter(id=self.id)
                .exclude(status=new_status)
                .first()
            )
        if permanence is None:
            raise ValueError

        if not everything and new_status == SaleStatus.WAIT_FOR_CLOSED:
            delivery_ids = set(deliveries_id)
            selected_deliveries = list(
                DeliveryBoard.objects.select_for_update().filter(
                    permanence_id=self.id, id__in=delivery_ids
                )
            )
            if (
                not delivery_ids
                or len(selected_deliveries) != len(delivery_ids)
                or any(
                    delivery.status != old_status
                    for delivery in selected_deliveries
                )
            ):
                raise ValueError

        if self.with_delivery_point:
            qs = DeliveryBoard.objects.filter(permanence_id=self.id).exclude(
                status=new_status
            )
            if not everything:
                qs = qs.filter(id__in=deliveries_id)
            for delivery_point in qs:
                delivery_point.set_status(new_status)
            if everything:
                # Cancel also purchases without any delivery point
                for customer_invoice in CustomerInvoice.objects.filter(
                        permanence_id=self.id, delivery_id=None
                ):
                    customer_invoice.cancel()

        if everything:
            from repanier.models.purchase import PurchaseWoReceiver

            PurchaseWoReceiver.objects.filter(permanence_id=self.id).exclude(
                status=new_status
            ).update(status=new_status)
            CustomerInvoice.objects.filter(permanence_id=self.id).update(
                status=new_status
            )
            ProducerInvoice.objects.filter(permanence_id=self.id).update(
                status=new_status
            )

            now = timezone.now().date()
            permanence.is_updated_on = self.is_updated_on = now
            permanence.status = self.status = new_status
            if self.highest_status < new_status:
                permanence.highest_status = self.highest_status = new_status
            if update_payment_date:
                if payment_date is None:
                    permanence.payment_date = self.payment_date = now
                else:
                    permanence.payment_date = self.payment_date = payment_date
        # Unlock permanence
        permanence.save()
        menu_pool.clear(all=True)
        cache.clear()

    @transaction.atomic
    def back_to_scheduled(self):
        self.producers.clear()
        producer_ids = list(
            OfferItemReadOnly.objects.filter(permanence_id=self.id, may_order=True)
            .values_list("producer_id", flat=True)
            .distinct()
        )
        for producer_id in producer_ids:
            self.producers.add(producer_id)
        OfferItemReadOnly.objects.filter(permanence_id=self.id).update(may_order=False)
        # A permanence back to scheduled must not serve a stale order list:
        # the export is regenerated at the next closing.
        type(self).objects.filter(id=self.id).update(
            export_xlsx="", export_generated_on=None
        )
        self.export_xlsx = ""
        self.export_generated_on = None

    @transaction.atomic
    def close_order(self, everything, deliveries_id=(), send_mail=True):

        if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
            # Cancel unconfirmed purchases whichever the producer is
            customer_invoice_qs = CustomerInvoice.objects.filter(
                permanence_id=self.id, is_order_confirm_send=False, status=self.status
            )
            if self.with_delivery_point:
                customer_invoice_qs = customer_invoice_qs.filter(
                    delivery_id__in=deliveries_id
                )
            for customer_invoice in customer_invoice_qs:
                customer_invoice.cancel_if_unconfirmed()
        if everything:
            # Add membership fee
            if (
                    settings.REPANIER_SETTINGS_MEMBERSHIP_FEE_DURATION > 0
                    and settings.REPANIER_SETTINGS_MEMBERSHIP_FEE > 0
            ):
                membership_fee_product = Product.objects.filter(
                    order_unit=OrderUnit.MEMBERSHIP_FEE, is_active=True
                ).first()
                membership_fee_product.producer_unit_price = (
                    settings.REPANIER_SETTINGS_MEMBERSHIP_FEE
                )
                # Update the prices
                membership_fee_product.save()

                forced_on = settings.REPANIER_SETTINGS_MEMBERSHIP_FEE_FORCED_ON
                forced_membership_fee = (
                    forced_on is not None and self.permanence_date >= forced_on
                )

                customer_invoice_qs = CustomerInvoice.objects.filter(
                    permanence_id=self.id, customer_charged_id=F("customer_id")
                ).select_related("customer")
                if self.with_delivery_point:
                    customer_invoice_qs = customer_invoice_qs.filter(
                        delivery_id__in=deliveries_id
                    )
                customers_by_id = {
                    ci.customer_id: ci.customer
                    for ci in customer_invoice_qs
                    if not ci.customer.represent_this_buyinggroup
                }
                if forced_membership_fee:
                    for customer in Customer.objects.filter(
                        may_order=True,
                        represent_this_buyinggroup=False,
                        membership_fee_valid_until__lt=forced_on,
                    ):
                        customers_by_id.setdefault(customer.id, customer)

                for customer in customers_by_id.values():
                    if customer.membership_fee_valid_until < self.permanence_date:
                        customer_invoice = CustomerInvoice.get_or_create_invoice(
                            permanence_id=self.id,
                            customer_id=customer.id,
                            status=self.status,
                        )
                        # Idempotence guard (no-schema crash recovery): if this
                        # permanence already snapshotted/extended membership for this
                        # customer, do not extend it again.
                        if customer_invoice.membership_fee_valid_until_save is not None:
                            continue
                        membership_fee_offer_item = (
                            membership_fee_product.get_or_create_offer_item(self)
                        )
                        self.producers.add(membership_fee_offer_item.producer_id)
                        create_or_update_one_purchase(
                            customer_id=customer.id,
                            offer_item=membership_fee_offer_item,
                            status=SaleStatus.OPENED,
                            q_order=1,
                            batch_job=True,
                            comment=EMPTY_STRING,
                        )
                        # Snapshot the renewal date before extending it:
                        # cancel_delivery / cancel_invoice restore it,
                        # restore_delivery / a re-invoicing re-apply it
                        CustomerInvoice.objects.filter(
                            id=customer_invoice.id
                        ).update(
                            membership_fee_valid_until_save=customer.membership_fee_valid_until
                        )
                        membership_fee_valid_until = (
                            Customer.compute_membership_fee_valid_until(
                                customer.membership_fee_valid_until
                            )
                        )
                        if forced_membership_fee and membership_fee_valid_until < forced_on:
                            membership_fee_valid_until = forced_on
                        # customer.save(update_fields=['membership_fee_valid_until', ])
                        # use vvvv because ^^^^^ will call "pre_save" function which reset valid_email to None
                        Customer.objects.filter(id=customer.id).update(
                            membership_fee_valid_until=membership_fee_valid_until
                        )
        if everything or self.with_delivery_point:
            # Add deposit products to be able to return them
            customer_qs = Customer.objects.filter(
                may_order=True,
                customerinvoice__permanence_id=self.id,
                represent_this_buyinggroup=False,
            )
            if self.with_delivery_point:
                customer_qs = customer_qs.filter(
                    customerinvoice__delivery_id__in=deliveries_id
                )
            for customer in customer_qs:
                offer_item_qs = OfferItem.objects.filter(
                    permanence_id=self.id, order_unit=OrderUnit.DEPOSIT
                )
                for offer_item in offer_item_qs:
                    create_or_update_one_purchase(
                        customer_id=customer.id,
                        offer_item=offer_item,
                        status=SaleStatus.OPENED,
                        q_order=1,
                        batch_job=True,
                        comment=EMPTY_STRING,
                    )
                    create_or_update_one_purchase(
                        customer_id=customer.id,
                        offer_item=offer_item,
                        status=SaleStatus.OPENED,
                        q_order=0,
                        batch_job=True,
                        comment=EMPTY_STRING,
                    )

    def bulk_copy_ordered_to_invoiced(self):
        """Bulk-copy ordered quantities to invoiced quantities for this permanence.

        Intentional raw SQL (perf): this runs on close/send and can touch many
        purchase rows. No business model-save signals are expected here; callers
        must recalculate aggregates afterwards (see send_order()/calculate_order_amount()).
        """
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE repanier_purchase AS a SET "
                " quantity_invoiced = quantity_ordered "
                " WHERE permanence_id = %s ",
                [self.id],
            )
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE repanier_purchase AS a SET "
                " quantity_invoiced = quantity_ordered * b.order_average_weight "
                " FROM repanier_offeritem AS b "
                " WHERE a.offer_item_id = b.id "
                " AND a.permanence_id = %s "
                " AND b.order_unit = %s ",
                [self.id, OrderUnit.PC_KG.value],
            )

    def send_to_producer(self):
        # Keep backward-compatible name; implementation is intentionally SQL.
        self.bulk_copy_ordered_to_invoiced()

    @transaction.atomic
    @debug_parameters
    def invoice(self, payment_date):
        if not AccountingPolicy.manage_accounting():
            return
        from repanier.models.purchase import PurchaseWoReceiver

        latest_totals = list(
            BankAccount.objects.select_for_update()
            .filter(operation_status=BankMovement.LATEST_TOTAL)
            .order_by("-id")
        )
        if len(latest_totals) > 1:
            raise ValueError("Multiple LATEST_TOTAL bank accounts detected")
        bank_account_latest_total = latest_totals[0] if latest_totals else None
        producer_buyinggroup = Producer.get_or_create_group()
        customer_buyinggroup = Customer.get_or_create_group()
        if (
                bank_account_latest_total is None
                or producer_buyinggroup is None
                or customer_buyinggroup is None
        ):
            return
        self.set_status(
            old_status=SaleStatus.SEND, new_status=SaleStatus.WAIT_FOR_INVOICED
        )

        customer_invoice_buyinggroup = CustomerInvoice.get_or_create_invoice(
            permanence_id=self.id,
            customer_id=customer_buyinggroup.id,
            status=self.status,
        )

        # Pay the producers one after the other: when the treasurer
        # selects only a subset of the producers to be paid, the other
        # ones are moved into a child permanence (still at SEND) that
        # will be invoiced later. The branch only splits a REAL subset:
        # invoicing with every producer selected does not split, and the
        # UI never calls this method without at least one selected.
        # The ProducerInvoice of the buying group itself (created by
        # calculate_order_amount, never selectable by the treasurer) is
        # excluded from the counters: it carries the group deltas and
        # must stay at this permanence.
        producers_to_invoiced = ProducerInvoice.objects.filter(
            permanence_id=self.id,
            invoice_sort_order__isnull=True,
            producer__represent_this_buyinggroup=False,
        ).count()
        producers_not_to_invoiced = ProducerInvoice.objects.filter(
            permanence_id=self.id,
            invoice_sort_order__isnull=True,
            to_be_paid=False,
            producer__represent_this_buyinggroup=False,
        ).count()
        # A real subset: at least one not selected and at least one selected
        permanence_partially_invoiced = (
                0 < producers_not_to_invoiced < producers_to_invoiced
        )
        if permanence_partially_invoiced:
            # Move the producers not invoiced into a new permanence
            producers_to_keep = list(
                ProducerInvoice.objects.filter(
                    permanence_id=self.id,
                    invoice_sort_order__isnull=True,
                    to_be_paid=True,
                ).values_list("producer_id", flat=True)
            )
            self.producers.clear()
            self.producers.add(*producers_to_keep)
            producers_to_move = list(
                ProducerInvoice.objects.filter(
                    permanence_id=self.id,
                    invoice_sort_order__isnull=True,
                    to_be_paid=False,
                    producer__represent_this_buyinggroup=False,
                ).values_list("producer_id", flat=True)
            )
            customers_to_move = list(
                CustomerProducerInvoice.objects.filter(
                    permanence_id=self.id, producer_id__in=producers_to_move
                ).values_list("customer_id", flat=True)
            )
            new_permanence = self.create_child(SaleStatus.SEND)
            new_permanence.producers.add(*producers_to_move)
            ProducerInvoice.objects.filter(
                permanence_id=self.id, producer_id__in=producers_to_move
            ).update(permanence_id=new_permanence.id, status=SaleStatus.SEND)
            CustomerProducerInvoice.objects.filter(
                permanence_id=self.id,
                producer_id__in=producers_to_move,
                # Redundant : customer_id__in=customers_to_move
            ).update(permanence_id=new_permanence.id)
            OfferItemReadOnly.objects.filter(
                permanence_id=self.id, producer_id__in=producers_to_move
            ).update(permanence_id=new_permanence.id)

            child_pairs = []
            for old_customer_invoice in CustomerInvoice.objects.filter(
                    permanence_id=self.id, customer_id__in=customers_to_move
            ):
                new_customer_invoice = old_customer_invoice.create_child(
                    new_permanence=new_permanence
                )
                child_pairs.append((old_customer_invoice, new_customer_invoice))
                PurchaseWoReceiver.objects.filter(
                    customer_invoice_id=old_customer_invoice.id,
                    producer_id__in=producers_to_move,
                ).update(
                    permanence_id=new_permanence.id,
                    customer_invoice_id=new_customer_invoice.id,
                    status=new_permanence.status,
                )

            new_permanence.calculate_order_amount()

            # A confirmed order keeps its confirmation in its child:
            # the child may be reopened on its own, so it carries its
            # own seal, computed from its actual content (the moved
            # purchases), with the timestamp and the author inherited
            # from the confirmation of the parent order.
            for old_customer_invoice, new_customer_invoice in child_pairs:
                if old_customer_invoice.order_seal:
                    new_customer_invoice.order_confirmed_at = (
                        old_customer_invoice.order_confirmed_at
                    )
                    new_customer_invoice.order_confirmed_by = (
                        old_customer_invoice.order_confirmed_by
                    )
                    new_customer_invoice.order_seal = (
                        new_customer_invoice._compute_order_seal()
                    )
                    new_customer_invoice._record_confirmation()
                    new_customer_invoice.save(
                        update_fields=[
                            "order_confirmed_at",
                            "order_confirmed_by",
                            "order_seal",
                        ]
                    )

        self.calculate_order_amount()

        for customer_invoice in CustomerInvoice.objects.filter(permanence_id=self.id):
            # customer_invoice.calculate_order_amount()
            customer_invoice.balance = customer_invoice.previous_balance = (
                customer_invoice.customer.balance
            )
            customer_invoice.date_previous_balance = (
                customer_invoice.customer.date_balance
            )
            customer_invoice.date_balance = payment_date

            if customer_invoice.customer_id == customer_invoice.customer_charged_id:
                # ajuster la balance de celui qui paye
                # celui qui paye a droit aux réductions
                total_price_with_tax = (
                    customer_invoice.get_total_price_with_tax().amount
                )
                customer_invoice.balance.amount -= total_price_with_tax
                Customer.objects.filter(id=customer_invoice.customer_id).update(
                    date_balance=payment_date,
                    balance=F("balance") - total_price_with_tax,
                )
            else:
                # ne pas modifier sa balance car il ne paye pas
                Customer.objects.filter(id=customer_invoice.customer_id).update(
                    date_balance=payment_date
                )
            customer_invoice.save()

        for producer_invoice in ProducerInvoice.objects.filter(permanence_id=self.id):
            # producer_invoice.calculate_order_amount()
            producer_invoice.balance = producer_invoice.previous_balance = (
                producer_invoice.producer.balance
            )
            producer_invoice.date_previous_balance = (
                producer_invoice.producer.date_balance
            )
            producer_invoice.date_balance = payment_date
            total_price_with_tax = producer_invoice.get_total_price_with_tax().amount
            producer_invoice.balance.amount += total_price_with_tax
            producer_invoice.save()
            Producer.objects.filter(id=producer_invoice.producer_id).update(
                date_balance=payment_date, balance=F("balance") + total_price_with_tax
            )
            producer_invoice.save()

        # generate bank account movements

        self.generate_bank_account_movement(payment_date=payment_date)
        new_bank_latest_total = (
                bank_account_latest_total.bank_amount_in.amount
                - bank_account_latest_total.bank_amount_out.amount
        )

        # Calculate new current balance : Bank
        for bank_account in BankAccount.objects.select_for_update().filter(
                customer_invoice__isnull=True,
                producer_invoice__isnull=True,
                operation_status__in=[BankMovement.PROFIT, BankMovement.TAX],
                customer_id=customer_buyinggroup.id,
                operation_date__lte=payment_date,
        ):
            # --> This bank movement is not a real entry
            # It will not be counted into the customer_buyinggroup bank movements twice
            Customer.objects.filter(id=bank_account.customer_id).update(
                date_balance=payment_date,
                balance=F("balance")
                        + bank_account.bank_amount_in.amount
                        - bank_account.bank_amount_out.amount,
            )
            CustomerInvoice.objects.filter(
                customer_id=bank_account.customer_id, permanence_id=self.id
            ).update(
                date_balance=payment_date,
                balance=F("balance")
                        + bank_account.bank_amount_in.amount
                        - bank_account.bank_amount_out.amount,
            )
            bank_account.customer_invoice_id = customer_invoice_buyinggroup.id
            bank_account.save(update_fields=["customer_invoice"])

        for bank_account in BankAccount.objects.select_for_update().filter(
                customer_invoice__isnull=True,
                producer_invoice__isnull=True,
                customer__isnull=False,
                operation_date__lte=payment_date,
        ):

            customer_invoice = CustomerInvoice.objects.filter(
                customer_id=bank_account.customer_id, permanence_id=self.id
            ).first()
            if customer_invoice is None:
                customer_invoice = CustomerInvoice.objects.create(
                    customer_id=bank_account.customer_id,
                    permanence_id=self.id,
                    date_previous_balance=bank_account.customer.date_balance,
                    previous_balance=bank_account.customer.balance,
                    date_balance=payment_date,
                    balance=bank_account.customer.balance,
                    customer_charged_id=bank_account.customer_id,
                    transport=DECIMAL_ZERO,
                    min_transport=DECIMAL_ZERO,
                )
            bank_amount_in = bank_account.bank_amount_in.amount
            new_bank_latest_total += bank_amount_in
            bank_amount_out = bank_account.bank_amount_out.amount
            new_bank_latest_total -= bank_amount_out
            customer_invoice.date_balance = payment_date
            customer_invoice.bank_amount_in.amount += bank_amount_in
            customer_invoice.bank_amount_out.amount += bank_amount_out
            customer_invoice.balance.amount += bank_amount_in - bank_amount_out

            customer_invoice.save()
            Customer.objects.filter(id=bank_account.customer_id).update(
                date_balance=payment_date,
                balance=F("balance") + bank_amount_in - bank_amount_out,
            )
            bank_account.customer_invoice_id = customer_invoice.id
            bank_account.permanence_id = self.id
            # Automatic attachment during invoicing: the explicit-movement
            # rules target manual entry and imports, not this flow (a zero
            # total invoice is legitimate here).
            bank_account.save(skip_explicit_validation=True)

        for bank_account in BankAccount.objects.select_for_update().filter(
                customer_invoice__isnull=True,
                producer_invoice__isnull=True,
                producer__isnull=False,
                operation_date__lte=payment_date,
        ):

            producer_invoice = ProducerInvoice.objects.filter(
                producer_id=bank_account.producer_id, permanence_id=self.id
            ).first()
            if producer_invoice is None:
                producer_invoice = ProducerInvoice.objects.create(
                    producer=bank_account.producer,
                    permanence_id=self.id,
                    # price_list_multiplier=bank_account.producer.price_list_multiplier,
                    date_previous_balance=bank_account.producer.date_balance,
                    previous_balance=bank_account.producer.balance,
                    date_balance=payment_date,
                    balance=bank_account.producer.balance,
                )
            bank_amount_in = bank_account.bank_amount_in.amount
            new_bank_latest_total += bank_amount_in
            bank_amount_out = bank_account.bank_amount_out.amount
            new_bank_latest_total -= bank_amount_out
            producer_invoice.date_balance = payment_date
            producer_invoice.bank_amount_in.amount += bank_amount_in
            producer_invoice.bank_amount_out.amount += bank_amount_out
            producer_invoice.balance.amount += bank_amount_in - bank_amount_out
            producer_invoice.save()
            Producer.objects.filter(id=bank_account.producer_id).update(
                date_balance=payment_date,
                balance=F("balance") + bank_amount_in - bank_amount_out,
            )
            bank_account.permanence_id = self.id
            bank_account.producer_invoice_id = producer_invoice.id
            bank_account.save(skip_explicit_validation=True)

        # Cleanup the inert zero-total shells eventually left at the parent
        # by the split above: a fully moved customer leaves a customer
        # invoice behind. The candidate shells carry no purchase of their
        # own, no payment and no delivery fee; their total - kept accurate
        # by calculate_order_amount above, including for group invoices
        # charged via their members - is zero. Such shells never carry
        # accounting: they only pollute the customer invoice list of the
        # permanence. Real invoices, e.g. a group invoice charged with the
        # purchases of its members, have a non-zero total and stay. The
        # same rule removes the book of the site consumer account when
        # nothing is billed to it: as soon as a PROFIT, a TAX or an
        # adjustment attaches a bank movement to it, it stays.
        for customer_invoice in CustomerInvoice.objects.filter(
                permanence_id=self.id,
                transport=DECIMAL_ZERO,
                min_transport=DECIMAL_ZERO,
        ).exclude(
            purchase__isnull=False
        ).exclude(
            bankaccount__isnull=False
        ):
            if customer_invoice.get_total_price_with_tax().amount == DECIMAL_ZERO:
                customer_invoice.delete()

        # The book of the site producer follows the same rule. Re-created
        # at every calculate_order_amount, it exists to carry the group
        # deltas and the products sold by the site itself (membership
        # fees, resale). The amounts the group pays out of its own pocket
        # to cover a producer's shortfall - the producer claims or is
        # paid more than the calculated amount - book on the site CONSUMER
        # account, a bank movement attached to its book. When nothing
        # attached to the site producer book and its total - purchases
        # plus deltas - is zero, it is inert and disappears from the
        # producer invoice list of the permanence.
        for producer_invoice in ProducerInvoice.objects.filter(
                permanence_id=self.id,
                producer__represent_this_buyinggroup=True,
        ).exclude(
            purchase__isnull=False
        ).exclude(
            bankaccount__isnull=False
        ):
            if producer_invoice.get_total_price_with_tax().amount == DECIMAL_ZERO:
                producer_invoice.delete()

        # Rotate the latest-total marker. Multiple LATEST_TOTAL rows are unsafe.
        previous_latest_totals = list(
            BankAccount.objects.select_for_update()
            .filter(operation_status=BankMovement.LATEST_TOTAL)
            .order_by("-id")
        )
        if len(previous_latest_totals) != 1:
            raise ValueError("Expected exactly one LATEST_TOTAL bank account")
        BankAccount.objects.filter(id=previous_latest_totals[0].id).update(
            operation_status=BankMovement.NOT_LATEST_TOTAL
        )
        # Important : Create a new bank total for this permanence even if there is no bank movement
        bank_account = BankAccount.objects.create(
            permanence_id=self.id,
            producer=None,
            customer=None,
            operation_date=payment_date,
            operation_status=BankMovement.LATEST_TOTAL,
            operation_comment=cap(str(self), 100),
            bank_amount_in=(
                new_bank_latest_total
                if new_bank_latest_total >= DECIMAL_ZERO
                else DECIMAL_ZERO
            ),
            bank_amount_out=(
                -new_bank_latest_total
                if new_bank_latest_total < DECIMAL_ZERO
                else DECIMAL_ZERO
            ),
            customer_invoice=None,
            producer_invoice=None,
        )

        ProducerInvoice.objects.filter(permanence_id=self.id).update(
            invoice_sort_order=bank_account.id
        )
        CustomerInvoice.objects.filter(permanence_id=self.id).update(
            invoice_sort_order=bank_account.id
        )
        type(self).objects.filter(id=self.id).update(
            invoice_sort_order=bank_account.id, canceled_invoice_sort_order=None
        )

        self.set_status(
            old_status=SaleStatus.WAIT_FOR_INVOICED,
            new_status=SaleStatus.INVOICED,
            update_payment_date=True,
            payment_date=payment_date,
        )
        # The invoicing counts the forced membership fees: re-apply the
        # extension computed at close time. A no-op in the normal flow
        # (close_order already extended the dates); it restores the
        # extension after a cancel_invoice of a previous invoicing.
        for customer_invoice in CustomerInvoice.objects.filter(
                permanence_id=self.id, membership_fee_valid_until_save__isnull=False
        ):
            customer_invoice.restore_membership_fee_extension()

    @transaction.atomic
    def cancel_invoice(self, last_bank_account_total=None):
        # Do not trust caller-provided total: resolve/lock the real latest total.
        locked_permanence = (
            type(self).objects.select_for_update().filter(id=self.id).first()
        )
        if locked_permanence is None:
            raise ValueError("Missing permanence")
        if locked_permanence.status != SaleStatus.INVOICED:
            raise ValueError("Per permanence can only be invoiced once")
        latest_totals = list(
            BankAccount.objects.select_for_update()
            .filter(operation_status=BankMovement.LATEST_TOTAL)
            .order_by("-id")
        )
        if len(latest_totals) != 1:
            raise ValueError("Expected exactly one LATEST_TOTAL bank account")
        latest_total = latest_totals[0]
        if latest_total.permanence_id != self.id:
            raise ValueError("Latest bank total does not match this permanence")
        # Keep backward compat for callers passing the object.
        last_bank_account_total = latest_total
        self.set_status(
            old_status=SaleStatus.INVOICED,
            new_status=SaleStatus.WAIT_FOR_CANCEL_INVOICE,
        )
        CustomerInvoice.objects.filter(permanence_id=self.id).update(
            bank_amount_in=DECIMAL_ZERO,
            bank_amount_out=DECIMAL_ZERO,
            balance=F("previous_balance"),
            date_balance=F("date_previous_balance"),
            invoice_sort_order=None,
        )
        for customer_invoice in CustomerInvoice.objects.filter(permanence_id=self.id):
            # Restore the membership renewal date extended at close time
            customer_invoice.cancel_membership_fee_extension()
            # customer = customer_invoice.customer
            # customer.balance = customer_invoice.previous_balance
            # customer.date_balance = customer_invoice.date_previous_balance
            # customer.save(update_fields=['balance', 'date_balance'])
            # use vvvv because ^^^^^ will call "pre_save" function which reset valid_email to None
            Customer.objects.filter(id=customer_invoice.customer_id).update(
                balance=customer_invoice.previous_balance,
                date_balance=customer_invoice.date_previous_balance,
            )
            BankAccount.objects.filter(customer_invoice_id=customer_invoice.id).update(
                customer_invoice=None
            )
        ProducerInvoice.objects.filter(
            permanence_id=self.id, producer__represent_this_buyinggroup=False
        ).update(
            bank_amount_in=DECIMAL_ZERO,
            bank_amount_out=DECIMAL_ZERO,
            delta_price_with_tax=DECIMAL_ZERO,
            delta_vat=DECIMAL_ZERO,
            delta_transport=DECIMAL_ZERO,
            balance=F("previous_balance"),
            date_balance=F("date_previous_balance"),
            invoice_sort_order=None,
        )
        # Important : Restore delta from delivery points added into invoice.confirm_order()
        ProducerInvoice.objects.filter(
            permanence_id=self.id, producer__represent_this_buyinggroup=True
        ).update(
            bank_amount_in=DECIMAL_ZERO,
            bank_amount_out=DECIMAL_ZERO,
            balance=F("previous_balance"),
            date_balance=F("date_previous_balance"),
            invoice_sort_order=None,
        )

        for producer_invoice in ProducerInvoice.objects.filter(permanence_id=self.id):
            Producer.objects.filter(id=producer_invoice.producer_id).update(
                balance=producer_invoice.previous_balance,
                date_balance=producer_invoice.date_previous_balance,
            )
            BankAccount.objects.all().filter(
                producer_invoice_id=producer_invoice.id
            ).update(producer_invoice=None)
        # IMPORTANT : Do not update stock when canceling
        last_bank_account_total.delete()
        bank_account = (
            BankAccount.objects.select_for_update()
            .filter(customer=None, producer=None)
            .order_by("-operation_date", "-id")
            .first()
        )
        if bank_account is not None:
            BankAccount.objects.filter(operation_status=BankMovement.LATEST_TOTAL).exclude(
                id=bank_account.id
            ).update(operation_status=BankMovement.NOT_LATEST_TOTAL)
            bank_account.operation_status = BankMovement.LATEST_TOTAL
            bank_account.save(update_fields=["operation_status"])
        # Delete also all payments recorded to producers, bank profit, bank tax
        # Delete also all compensation recorded to producers
        BankAccount.invoice_cancel_movements(self.id).delete()
        type(self).objects.filter(id=self.id).update(
            canceled_invoice_sort_order=F("invoice_sort_order"), invoice_sort_order=None
        )
        self.set_status(
            old_status=SaleStatus.WAIT_FOR_CANCEL_INVOICE, new_status=SaleStatus.SEND
        )

    @transaction.atomic
    def cancel_delivery(self):
        self.set_status(old_status=SaleStatus.SEND, new_status=SaleStatus.CANCELLED)
        # A cancelled delivery never pays the forced membership fee:
        # restore the renewal dates extended at close time
        for customer_invoice in CustomerInvoice.objects.filter(
                permanence_id=self.id, membership_fee_valid_until_save__isnull=False
        ):
            customer_invoice.cancel_membership_fee_extension()
        bank_account = BankAccount.get_closest_to(self.permanence_date)
        if bank_account is not None:
            self.invoice_sort_order = bank_account.id
            self.save(update_fields=["invoice_sort_order"])

    def restore_delivery(self):
        """Cancel the cancellation of a delivery: back to SEND and the
        membership fees forced at close time apply again."""
        self.set_status(old_status=SaleStatus.CANCELLED, new_status=SaleStatus.SEND)
        for customer_invoice in CustomerInvoice.objects.filter(
                permanence_id=self.id, membership_fee_valid_until_save__isnull=False
        ):
            customer_invoice.restore_membership_fee_extension()

    @transaction.atomic
    def cancel_prepared(self):
        """Get rid of a permanence still in preparation (scheduled) that
        the group created by mistake.

        A permanence that went back to scheduled may still carry orders
        placed while it was opened: purchases are never deleted to get
        rid of a mistake. When orders exist the action runs the exact
        chain a careful staff member would run by hand - open the orders
        without sending any email, close them without sending any email,
        cancel the delivery - so every transition passes through the
        well tested status machinery, the cancellation stays reversible
        (see restore_delivery) and the membership fees behave as on the
        payment screen. Without any order the permanence is an empty
        shell: it is deleted for good, together with its offer items
        and its empty invoices.
        """
        from repanier.models.offeritem import OfferItem
        from repanier.models.purchase import Purchase
        from repanier.task import task_order

        if not Purchase.objects.filter(
                permanence_id=self.id, quantity_ordered__gt=0
        ).exists():
            # Nothing was ever ordered: delete the shell, no trace to keep
            CustomerInvoice.objects.filter(permanence_id=self.id).delete()
            ProducerInvoice.objects.filter(permanence_id=self.id).delete()
            OfferItem.objects.filter(permanence_id=self.id).delete()
            self.delete()
            return
        task_order.open_order(self.id, send_mail=False)
        task_order.close_order(
            self.id, everything=True, deliveries_id=(), send_mail=False
        )
        self.refresh_from_db()
        self.cancel_delivery()
        self.refresh_from_db()

    @transaction.atomic
    def archive(self):
        # Archiving is offered from SEND (payment screen) and CLOSED
        # (preparation screen), except for INTERNAL_BANK groups: there
        # the bank flow owns the permanence lifecycle.
        if self.status not in (SaleStatus.SEND, SaleStatus.CLOSED):
            return
        if AccountingPolicy.is_internal_bank():
            return
        self.set_status(old_status=self.status, new_status=SaleStatus.ARCHIVED)
        bank_account = BankAccount.get_closest_to(self.permanence_date)
        if bank_account is not None:
            self.invoice_sort_order = bank_account.id
            self.save(update_fields=["invoice_sort_order"])
            # The books of a round archived without accounting carry the
            # anchor of their round too, exactly like the books of an
            # invoiced round. An invoice_sort_order left null ends the
            # book outside the bank anchor chain.
            CustomerInvoice.objects.filter(
                permanence_id=self.id, invoice_sort_order__isnull=True
            ).update(invoice_sort_order=bank_account.id)
            ProducerInvoice.objects.filter(
                permanence_id=self.id, invoice_sort_order__isnull=True
            ).update(invoice_sort_order=bank_account.id)
