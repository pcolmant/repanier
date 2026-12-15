from decimal import Decimal

from repanier.const import DECIMAL_ZERO, OrderUnit, RoundUpTo
from repanier.tools import distribute_rule_of_3


def parse_decimal_field(raw, quantum):
    if raw is None or raw == "":
        return None
    try:
        value = Decimal(raw.replace(",", ".")).quantize(quantum)
        if value < DECIMAL_ZERO:
            value = DECIMAL_ZERO
        return value
    except Exception:
        return None


def parse_rule_of_3_target(post):
    raw = post.get("rule_of_3_target", "").strip()
    if not raw:
        return None
    try:
        return Decimal(raw.replace(",", ".")).quantize(RoundUpTo.TWO_DECIMALS)
    except Exception:
        return None


def is_weight_offer(offer_item):
    # KG/LT/PC_KG are invoiced by actual weight. They may be individually
    # wrapped (pre-packed) but still need weight/amount adjustment at closing.
    return offer_item.order_unit in [OrderUnit.KG, OrderUnit.LT, OrderUnit.PC_KG]


def apply_purchase_line_edit(purchase, offer_item, post, is_weight):
    qty_raw = post.get(f"qty_{purchase.id}")
    price_raw = post.get(f"price_{purchase.id}")
    comment_raw = post.get(f"comment_{purchase.id}")
    if comment_raw is not None:
        purchase.comment = comment_raw

    original_qty = purchase.quantity_invoiced
    original_price = purchase.purchase_price.amount
    parsed_qty = parse_decimal_field(qty_raw, RoundUpTo.FOUR_DECIMALS)
    parsed_price = parse_decimal_field(price_raw, RoundUpTo.TWO_DECIMALS) if is_weight else None

    if is_weight and parsed_price is not None and parsed_price != original_price:
        purchase.purchase_price.amount = parsed_price
        if offer_item.producer_unit_price.amount != DECIMAL_ZERO:
            purchase.quantity_invoiced = (
                parsed_price / offer_item.producer_unit_price.amount
            ).quantize(RoundUpTo.FOUR_DECIMALS)
        else:
            purchase.quantity_invoiced = DECIMAL_ZERO
    elif parsed_qty is not None and parsed_qty != original_qty:
        purchase.quantity_invoiced = parsed_qty
        purchase.purchase_price.amount = (
            parsed_qty * offer_item.producer_unit_price.amount
        ).quantize(RoundUpTo.TWO_DECIMALS)
    elif parsed_qty is not None and not is_weight:
        purchase.quantity_invoiced = parsed_qty
        purchase.purchase_price.amount = (
            parsed_qty * offer_item.producer_unit_price.amount
        ).quantize(RoundUpTo.TWO_DECIMALS)


def apply_rule_of_3(purchases, target, unit_price_of):
    new_quantities = distribute_rule_of_3(
        quantities=[p.quantity_invoiced for p in purchases],
        line_totals=[p.purchase_price.amount for p in purchases],
        unit_prices=[unit_price_of(p) for p in purchases],
        target=target,
    )
    if new_quantities is not None:
        for p, new_qty in zip(purchases, new_quantities):
            p.quantity_invoiced = new_qty
            p.purchase_price.amount = (new_qty * unit_price_of(p)).quantize(RoundUpTo.TWO_DECIMALS)
    return new_quantities


def apply_offer_item_edits(offer_item, post):
    changed = False
    offer_long_name = post.get("offer_long_name")
    if offer_long_name is not None:
        offer_long_name = offer_long_name[:100]
        if offer_long_name != offer_item.long_name_v2:
            offer_item.long_name_v2 = offer_long_name
            changed = True
    unit_price_raw = post.get("offer_producer_unit_price", "").strip()
    if unit_price_raw:
        new_unit_price = parse_decimal_field(unit_price_raw, RoundUpTo.TWO_DECIMALS)
        if new_unit_price is not None and new_unit_price != offer_item.producer_unit_price.amount:
            offer_item.producer_unit_price.amount = new_unit_price
            changed = True
    deposit_raw = post.get("offer_unit_deposit", "").strip()
    if deposit_raw:
        new_deposit = parse_decimal_field(deposit_raw, RoundUpTo.TWO_DECIMALS)
        if new_deposit is not None and new_deposit != offer_item.unit_deposit.amount:
            offer_item.unit_deposit.amount = new_deposit
            changed = True
    if changed:
        offer_item.recalculate_prices()
    return changed


def preview_warning(apply_rule_of_3_flag, new_quantities):
    if apply_rule_of_3_flag and new_quantities is None:
        from django.utils.translation import gettext as _gettext
        return _gettext("Rule of 3 cannot be applied when current invoiced total is zero.")
    return None
