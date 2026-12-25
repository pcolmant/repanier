import datetime
from decimal import Decimal
from enum import Enum

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from repanier.fields.RepanierMoneyField import RepanierMoney


class AuthGroup(str, Enum):
    WEBMASTER = "webmaster"
    # Coordination level: every repanier permission except the sensitive
    # models (staff editing, product duplicate decisions, product aliases);
    # staff is view-only so the whole management team can see who is
    # responsible. See Configuration.init_repanier_group.
    REPANIER = "repanier"
    # Repanier administrator: like REPANIER plus full staff permissions.
    # The duplicate-review and alias screens stay superuser-only.
    REPANIER_ADMIN = "repanier_admin"
    # Product encoding manager: producer/product catalog models only.
    REPANIER_PRODUCTS = "repanier_products"


EMPTY_STRING = ""
ONE_YEAR = 365
LIMIT_ORDER_QTY_ITEM = 25
LIMIT_DISPLAYED_PERMANENCE = 25
DECIMAL_MAX_STOCK = Decimal("999999")
REPANIER_MONEY_ZERO = RepanierMoney()
# An unconfirmed order reserves the stock only for this grace period,
# counted from the first purchase of the basket. The countdown of
# the order screen mirrors it; the expiry releases the unconfirmed
# delta for the other members without any scheduled job. Overridable
# per site: REPANIER_ORDER_CONFIRMATION_GRACE in the settings.
def order_confirmation_grace():
    """Grace period of an unconfirmed-order reservation, read live from the
    settings: the Configuration record overrides the per-site ini value at
    every save (see repanier.signals.configuration)."""
    return getattr(
        settings,
        "REPANIER_ORDER_CONFIRMATION_GRACE",
        datetime.timedelta(hours=1),
    )
# Version of the preparation PWA assets cached by the service worker
# (sw.js derives its cache name from it via the ?v= registration url).
# Bump it on every release that touches sw.js, preparation.css or
# preparation-offline.js, else phones keep a stale cached copy.
PREPARATION_SW_VERSION = "2"

DECIMAL_ZERO = Decimal("0")
DECIMAL_ONE = Decimal("1")
DECIMAL_TWO = Decimal("2")
DECIMAL_THREE = Decimal("3")
DECIMAL_1_02 = Decimal("1.02")
DECIMAL_1_04 = Decimal("1.04")
DECIMAL_1_06 = Decimal("1.06")
DECIMAL_1_10 = Decimal("1.10")
DECIMAL_1_12 = Decimal("1.12")
DECIMAL_1_21 = Decimal("1.21")
DECIMAL_0_02 = Decimal("0.02")
DECIMAL_0_04 = Decimal("0.04")
DECIMAL_0_05 = Decimal("0.05")
DECIMAL_0_021 = Decimal("0.021")
DECIMAL_0_025 = Decimal("0.025")
DECIMAL_0_038 = Decimal("0.038")
DECIMAL_0_055 = Decimal("0.055")
DECIMAL_0_06 = Decimal("0.06")
DECIMAL_0_08 = Decimal("0.08")
DECIMAL_0_10 = Decimal("0.10")
DECIMAL_0_12 = Decimal("0.12")
DECIMAL_0_20 = Decimal("0.20")
DECIMAL_0_21 = Decimal("0.21")


class RoundUpTo(Decimal, Enum):
    ZERO_DECIMAL = Decimal("0")
    ONE_DECIMAL = Decimal("0.1")
    TWO_DECIMALS = Decimal("0.01")
    THREE_DECIMALS = Decimal("0.001")
    FOUR_DECIMALS = Decimal("0.0001")


class MpttLevelDepth(int, Enum):
    ONE = 0
    TWO = 1


class SaleStatus(models.TextChoices):
    PLANNED = "100", _("Scheduled")
    WAIT_FOR_OPEN = "200", _("Being opened")
    OPENED = "300", _("Orders opened")
    WAIT_FOR_CLOSED = "350", _("Being closed (step1)")
    CLOSED = "370", _("Being closed (step 2)")
    WAIT_FOR_SEND = "400", _("Being closed (step 3)")
    SEND = "500", _("Orders closed")
    WAIT_FOR_INVOICED = "600", _("Being booked")
    WAIT_FOR_CANCEL_INVOICE = "700", _("Being cancelled")
    INVOICED = "800", _("Booked")
    ARCHIVED = "900", _("Archived")
    CANCELLED = "950", _("Cancelled")


class OrderConfirmedBy(models.TextChoices):
    MEMBER = "member", _("Member")
    ADMIN = "admin", _("Staff")


class PreparationStatus(models.TextChoices):
    ORDERED = "ordered", _("Ordered")
    PREPARED = "prepared", _("Prepared")
    HANDED_TO_GROUP = "handed_to_group", _("Handed to group")
    VALIDATED = "validated", _("Validated")


class PreparationOrigin(models.TextChoices):
    NORMAL = "normal", _("Normal")
    SUBSTITUTION = "substitution", _("Substitution")
    EXPRESS_REQUEST = "express_request", _("Express request")
    ACCOUNTING_ADJUSTMENT = "accounting_adjustment", _("Accounting adjustment")


class Placement(models.TextChoices):
    FREEZER = "100", _("Freezer")
    FRIDGE = "200", _("Fridge")
    OUT_OF_BASKET = "300", _("Loose, out of the basket")
    BASKET = "400", _("Into the basket")


# Règles appliquées dans ProductDataForm.__init__() et dans get_changelist_formset() (repanier/admin/product.py) :
# PC, PC_PRICE_KG, PC_PRICE_LT : customer_minimum_order_quantity, stock → 0 décimale.
# PC_PRICE_PC : order_average_weight (nb pièces/pack), customer_minimum_order_quantity, stock → 0 décimale.
# PC_KG : customer_minimum_order_quantity, customer_increment_order_quantity, stock → 0 décimale.
# KG, LT : customer_minimum_order_quantity, customer_increment_order_quantity, stock → 3 décimales.
# decimal_places, step, et valeur initiale sont ajustés. Recharge uwsgi puis rafraîchis la liste/fiche produit.

class OrderUnit(models.TextChoices):
    PC = "100", _(
        "Sold by the piece without further details (not recommended if the weight or the litre is available): bouquet of thyme, ..."
    )
    PC_PRICE_KG = "105", _(
        "Sold packaged in pack / bag / ravier / ...: 250 gr. of butter, bag of 5 kg of potatoes, lasagne of 200 gr., ..."
    )
    PC_PRICE_LT = "110", _("Sold packaged in box of 3 ℓ, bottle of 75 cℓ, ...")
    PC_PRICE_PC = "115", _(
        "Sold packaged in packs without weight or volume: 6 eggs, 12 coffee pads, 6 praline ballotin, ..."
    )
    KG = "120", _("Sold by weight (in kg): bulk vegetables, cheeses / meat cut, ...")
    PC_KG = "140", _(
        "Sold by the piece, charged according to the actual weight: hamburgers, pumpkins, ..."
    )
    LT = "150", _("Sold in volume (in ℓ): non-conditioned liquids")
    DEPOSIT = "300", _("Deposit taken back at the permanence")
    MEMBERSHIP_FEE = "400", _("Membership fee")


class OrderUnitShort(models.TextChoices):
    PC = "100", _("Piece")
    PC_PRICE_KG = "105", _("Piece, fixed weight")
    PC_PRICE_LT = "110", _("Piece, fixed volume")
    PC_PRICE_PC = "115", _("Pack / lot")
    KG = "120", _("Per kg")
    PC_KG = "140", _("Piece per kg")
    LT = "150", _("Per litre")
    DEPOSIT = "300", _("Deposit")
    MEMBERSHIP_FEE = "400", _("Membership fee")


##################### REPANIER VAT/RATE


class Vat(models.TextChoices):
    VAT_100 = "100", "---------"
    VAT_200 = "200", "2,5%"
    VAT_300 = "300", "3,8%"
    VAT_400 = "400", "6%"
    VAT_450 = "450", "8%"
    VAT_500 = "500", "12%"
    VAT_600 = "600", "21%"


class VatDecimal(Decimal, Enum):
    VAT_100 = DECIMAL_ZERO
    VAT_200 = DECIMAL_0_025
    VAT_300 = DECIMAL_0_038
    VAT_400 = DECIMAL_0_06
    VAT_450 = DECIMAL_0_08
    VAT_500 = DECIMAL_0_12
    VAT_600 = DECIMAL_0_21


LUT_ALL_VAT = (
    (Vat.VAT_100, VatDecimal.VAT_100),
    (Vat.VAT_200, VatDecimal.VAT_200),
    (Vat.VAT_300, VatDecimal.VAT_300),
    (Vat.VAT_400, VatDecimal.VAT_400),
    (Vat.VAT_450, VatDecimal.VAT_450),
    (Vat.VAT_500, VatDecimal.VAT_500),
    (Vat.VAT_600, VatDecimal.VAT_600),
)

DICT_ALL_VAT = dict(LUT_ALL_VAT)

LUT_ALL_VAT_REVERSE = (
    (VatDecimal.VAT_100, Vat.VAT_100),
    (VatDecimal.VAT_200, Vat.VAT_200),
    (VatDecimal.VAT_300, Vat.VAT_300),
    (VatDecimal.VAT_400, Vat.VAT_400),
    (VatDecimal.VAT_450, Vat.VAT_450),
    (VatDecimal.VAT_500, Vat.VAT_500),
    (VatDecimal.VAT_600, Vat.VAT_600),
)

DICT_ALL_VAT_REVERSE = dict(DICT_ALL_VAT)


if settings.REPANIER_SETTINGS_COUNTRY == "ch":
    # Switzerland
    VAT_DEFAULT = Vat.VAT_200
    LUT_VAT = (
        (Vat.VAT_100, Vat.VAT_100.label),
        (Vat.VAT_200, Vat.VAT_200.label),
        (Vat.VAT_300, Vat.VAT_300.label),
        (Vat.VAT_450, Vat.VAT_450.label),
    )

    LUT_VAT_REVERSE = (
        (Vat.VAT_100.label, Vat.VAT_100),
        (Vat.VAT_200.label, Vat.VAT_200),
        (Vat.VAT_300.label, Vat.VAT_300),
        (Vat.VAT_450.label, Vat.VAT_450),
    )
else:
    # Belgium
    VAT_DEFAULT = Vat.VAT_400
    LUT_VAT = (
        (Vat.VAT_100, Vat.VAT_100.label),
        (Vat.VAT_400, Vat.VAT_400.label),
        (Vat.VAT_500, Vat.VAT_500.label),
        (Vat.VAT_600, Vat.VAT_600.label),
    )

    LUT_VAT_REVERSE = (
        (Vat.VAT_100.label, Vat.VAT_100),
        (Vat.VAT_400.label, Vat.VAT_400),
        (Vat.VAT_500.label, Vat.VAT_500),
        (Vat.VAT_600.label, Vat.VAT_600),
    )


class BankMovement(models.TextChoices):
    NOT_LATEST_TOTAL = "100", _("This is not the latest total")
    MEMBERSHIP_FEE = "150", _("Membership fee")
    COMPENSATION = "200", _("Compensation")
    PROFIT = "210", _("Profit")
    TAX = "220", _("Tax")
    CALCULATED_INVOICE = "250", _("Calculated invoice")
    LATEST_TOTAL = "400", _("This is the latest bank total.")


class BankMovementShort(models.TextChoices):
    NOT_LATEST_TOTAL = "100", _("Not latest total")
    MEMBERSHIP_FEE = "150", _("Membership fee")
    COMPENSATION = "200", _("Compensation")
    PROFIT = "210", _("Profit")
    TAX = "220", _("Tax")
    CALCULATED_INVOICE = "250", _("Calculated invoice")
    LATEST_TOTAL = "400", _("Latest total")


class BankMovementDetailed(models.TextChoices):
    NOT_LATEST_TOTAL = "100", _(
        "Regular bank movement or former total no longer marked as the latest total."
    )
    MEMBERSHIP_FEE = "150", _(
        "Accounting movement related to a membership fee. Included in invoice cancellation movements."
    )
    COMPENSATION = "200", _(
        "Accounting compensation movement. Included in invoice cancellation movements."
    )
    PROFIT = "210", _(
        "Generated accounting profit movement. Displayed in italics and included in losses/profits filters and invoice cancellation movements."
    )
    TAX = "220", _(
        "Generated tax movement. Displayed in italics and included in losses/profits filters and invoice cancellation movements."
    )
    CALCULATED_INVOICE = "250", _(
        "Calculated invoice movement generated during invoicing/closing. Included in invoice cancellation movements."
    )
    LATEST_TOTAL = "400", _(
        "Latest bank total anchor. Used as the reference total; new movement dates must be on or after this total date."
    )


class BankAccountBusinessReason(models.TextChoices):
    CUSTOMER_PAYMENT = "450", _("Customer payment")
    CUSTOMER_REFUND = "455", _("Customer refund")
    PRODUCER_WAIVER = "460", _("Producer waiver")
    PRODUCER_PAYMENT = "465", _("Producer payment")
    GROUP_EXPENSE = "480", _("Group expense")
    GROUP_INCOME = "485", _("Group income")


class BankAccountBusinessReasonShort(models.TextChoices):
    CUSTOMER_PAYMENT = "450", _("Customer payment")
    CUSTOMER_REFUND = "455", _("Customer refund")
    PRODUCER_WAIVER = "460", _("Producer waiver")
    PRODUCER_PAYMENT = "465", _("Producer payment")
    GROUP_EXPENSE = "480", _("Group expense")
    GROUP_INCOME = "485", _("Group income")


class BankAccountBusinessReasonDetailed(models.TextChoices):
    CUSTOMER_PAYMENT = "450", _(
        "Manual movement: payment received from a customer. Requires a customer and cash-in only."
    )
    CUSTOMER_REFUND = "455", _(
        "Manual movement: refund or payment returned to a customer. Requires a customer and cash-out only."
    )
    PRODUCER_WAIVER = "460", _(
        "Manual movement: producer waiver. Requires a producer; cash-out is normal, cash-in is unusual and must be confirmed."
    )
    PRODUCER_PAYMENT = "465", _(
        "Manual movement: payment or regularization to/from a producer. Requires a producer; cash-out is normal, cash-in is unusual and must be confirmed."
    )
    GROUP_EXPENSE = "480", _(
        "Manual movement: group expense. No customer/producer, cash-out only, no business invoice."
    )
    GROUP_INCOME = "485", _(
        "Manual movement: group income. No customer/producer, cash-in only, no business invoice."
    )


class PermanenceName(models.TextChoices):
    PERMANENCE = "100", _("Permanence")
    CLOSURE = "200", _("Closure")
    DELIVERY = "300", _("Delivery")
    ORDER = "400", _("Order")
    OPENING = "500", _("Opening")
    DISTRIBUTION = "600", _("Distribution")


BANK_NOTE_UNICODE = "💶"


LUT_BANK_NOTE = ((True, BANK_NOTE_UNICODE), (False, EMPTY_STRING))


class Currency(models.TextChoices):
    EUR = "100", "€"
    CHF = "200", "Fr."
    LOC = "300", "SolAToi"

class EmailNature(models.TextChoices):
    OPENING = "100", _("Offer opening")
    REMINDER = "200", _("Order reminder")
    ORDER_CONFIRM = "300", _("Order confirmation")
    ORDER = "400", _("Order closing")
    INVOICE = "500", _("Invoice / balance")
    PASSWORD_RESET = "600", _("Password reset")
    LOGIN_LOCK = "700", _("Account locked")
    ADMIN = "800", _("Admin notification")
    OTHER = "900", _("Other")


class EmailDeliveryStatus(models.TextChoices):
    SENT = "100", _("Sent")
    SEND_ERROR = "120", _("Send error")
    DELIVERED = "200", _("Delivered")
    OPENED = "220", _("Opened")
    SOFT_BOUNCE = "300", _("Soft bounce")
    HARD_BOUNCE = "400", _("Hard bounce")
    BLOCKED = "420", _("Blocked")
    SPAM = "500", _("Spam")

class AccountingMode(models.TextChoices):
    INTERNAL_BANK = "100", _(
        "Buying group with shared cash / bank account (member balances & producer payments)"
    )
    PRODUCER_SELLER = "200", _(
        "Direct-selling producer (no central cash account, payment collected by producer)"
    )
    SIMPLE_ORDERS = "300", _(
        "Simple orders without accounting tracking"
    )
