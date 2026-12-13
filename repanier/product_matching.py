import re
import unicodedata

from rapidfuzz import fuzz

from repanier.const import OrderUnit
from repanier.models.product import Product


def _normalize_name(value):
    value = (value or "").strip().lower()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("œ", "oe").replace("æ", "ae")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _unit_category(order_unit):
    if order_unit in {OrderUnit.KG, OrderUnit.PC_KG, OrderUnit.PC_PRICE_KG}:
        return "weight"
    if order_unit in {OrderUnit.LT, OrderUnit.PC_PRICE_LT}:
        return "volume"
    if order_unit in {OrderUnit.PC, OrderUnit.PC_PRICE_PC}:
        return "piece"
    return str(order_unit or "")


def find_duplicate_pairs(*, producer_id=None, min_score=85, limit=200):
    from django.db.models import OuterRef, Subquery
    from repanier.models.offeritem import OfferItemReadOnly

    qs = Product.objects.filter(is_active=True)
    if producer_id:
        qs = qs.filter(producer_id=producer_id)
    last_offer_date = (
        OfferItemReadOnly.objects.filter(product_id=OuterRef("pk"), may_order=True)
        .order_by("-permanence__permanence_date", "-id")
        .values("permanence__permanence_date")[:1]
    )
    products = list(
        qs.select_related("producer", "department_for_customer")
        .annotate(last_offer_date=Subquery(last_offer_date))
        .order_by("producer__short_profile_name", "long_name_v2", "id")
    )

    pairs = []
    for i, left in enumerate(products):
        left_norm = _normalize_name(left.long_name_v2)
        if not left_norm:
            continue
        for right in products[i + 1:]:
            if left.producer_id != right.producer_id:
                continue
            right_norm = _normalize_name(right.long_name_v2)
            if not right_norm:
                continue
            same_conditioning = (
                getattr(left, "order_unit", None) == getattr(right, "order_unit", None)
                and getattr(left, "order_average_weight", None) == getattr(right, "order_average_weight", None)
            )
            exact = left_norm == right_norm and same_conditioning
            if exact:
                score = 100
            else:
                wratio = fuzz.WRatio(left_norm, right_norm)
                token_sort = fuzz.token_sort_ratio(left_norm, right_norm)
                partial = fuzz.partial_ratio(left_norm, right_norm)
                # partial_ratio is very permissive on short/contained names; cap it.
                if abs(len(left_norm) - len(right_norm)) > 3:
                    partial = min(partial, 90)
                score = max(wratio, token_sort, partial)
                score = min(score, 99)
            same_department = bool(
                left.department_for_customer_id
                and right.department_for_customer_id
                and left.department_for_customer_id == right.department_for_customer_id
            )
            if left.department_for_customer_id and right.department_for_customer_id:
                if same_department:
                    score = min(100, score + 5)
                else:
                    score = max(0, score - 5)

            left_unit = _unit_category(getattr(left, "order_unit", None))
            right_unit = _unit_category(getattr(right, "order_unit", None))
            same_unit_category = left_unit == right_unit
            if not same_unit_category:
                score = max(0, score - 30)

            if exact or score >= min_score:
                left_date = getattr(left, "last_offer_date", None)
                right_date = getattr(right, "last_offer_date", None)
                # Most recent on the left; no date means most recent.
                left_rank = (0, None) if left_date is None else (1, -left_date.toordinal())
                right_rank = (0, None) if right_date is None else (1, -right_date.toordinal())
                if right_rank < left_rank:
                    left, right = right, left
                    left_date, right_date = right_date, left_date
                pairs.append(
                    {
                        "left": left,
                        "right": right,
                        "score": int(score),
                        "exact": exact,
                        "same_department": same_department,
                    }
                )
    pairs.sort(key=lambda p: (-int(p["exact"]), -int(p["same_department"]), -p["score"], p["left"].producer_id, p["left"].id))
    return pairs[:limit]


def find_similar_products(
    *,
    name,
    producer_id,
    department_id=None,
    order_unit=None,
    order_average_weight=None,
    exclude_product_id=None,
    limit=5,
):
    normalized = _normalize_name(name)
    if not normalized or not producer_id:
        return []

    qs = Product.objects.filter(producer_id=producer_id, is_active=True)
    if exclude_product_id:
        qs = qs.exclude(pk=exclude_product_id)
    qs = qs.only(
        "id",
        "long_name_v2",
        "reference",
        "order_unit",
        "is_into_offer",
        "department_for_customer_id",
    )

    candidates = []
    for product in qs:
        other_name = product.long_name_v2 or ""
        other_normalized = _normalize_name(other_name)
        if not other_normalized:
            continue
        same_conditioning = True
        if order_unit is not None:
            same_conditioning = same_conditioning and order_unit == getattr(product, "order_unit", None)
        if order_average_weight is not None:
            same_conditioning = same_conditioning and order_average_weight == getattr(product, "order_average_weight", None)
        exact = normalized == other_normalized and same_conditioning
        if exact:
            score = 100
        else:
            wratio = fuzz.WRatio(normalized, other_normalized)
            token_sort = fuzz.token_sort_ratio(normalized, other_normalized)
            partial = fuzz.partial_ratio(normalized, other_normalized)
            # partial_ratio is very permissive on short/contained names; cap it.
            if abs(len(normalized) - len(other_normalized)) > 3:
                partial = min(partial, 90)
            score = max(wratio, token_sort, partial)
            score = min(score, 99)

        # Department/rayon weight: same department strengthens, different weakens slightly.
        if department_id and product.department_for_customer_id:
            if product.department_for_customer_id == department_id:
                score = min(100, score + 5)
            else:
                score = max(0, score - 5)

        # Order mode weight: weight vs piece/volume is a strong difference.
        if order_unit and getattr(product, "order_unit", None):
            if _unit_category(order_unit) != _unit_category(product.order_unit):
                score = max(0, score - 30)

        if exact or score >= 85:
            candidates.append(
                {
                    "product": product,
                    "score": int(score),
                    "exact": exact,
                    "same_department": bool(
                        department_id
                        and product.department_for_customer_id
                        and product.department_for_customer_id == department_id
                    ),
                }
            )

    candidates.sort(
        key=lambda c: (-int(c["exact"]), -int(c["same_department"]), -c["score"], c["product"].id)
    )
    return candidates[:limit]
