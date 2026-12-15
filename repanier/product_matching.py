import re
import unicodedata
from functools import lru_cache

from rapidfuzz import fuzz

from repanier.const import OrderUnit
from repanier.models.product import Product


MAX_DUPLICATE_PRODUCTS = 600


@lru_cache(maxsize=4096)
def _normalize_name(value):
    value = (value or "").strip().lower()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("œ", "oe").replace("æ", "ae")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    # normalize common unit spellings (70gr / 70 gr / 70 g => 70 g)
    value = re.sub(r"(\d+)\s*(grammes|gramme|grs|gr|g)\b", r"\1 g", value)
    value = re.sub(r"(\d+)\s*(kilogrammes|kilogramme|kgs|kg)\b", r"\1 kg", value)
    value = re.sub(r"(\d+)\s*(millilitres|millilitre|ml)\b", r"\1 ml", value)
    value = re.sub(r"(\d+)\s*(centilitres|centilitre|cl)\b", r"\1 cl", value)
    value = re.sub(r"(\d+)\s*(litres|litre|lt|l)\b", r"\1 l", value)
    return re.sub(r"\s+", " ", value).strip()


def _unit_category(order_unit):
    if order_unit in {OrderUnit.KG, OrderUnit.PC_KG, OrderUnit.PC_PRICE_KG}:
        return "weight"
    if order_unit in {OrderUnit.LT, OrderUnit.PC_PRICE_LT}:
        return "volume"
    if order_unit in {OrderUnit.PC, OrderUnit.PC_PRICE_PC}:
        return "piece"
    return str(order_unit or "")


def _same_conditioning(left, right, *, left_order_unit=None, right_order_unit=None,
                       left_avg_weight=None, right_avg_weight=None):
    lu = left_order_unit if left is None else getattr(left, "order_unit", None)
    ru = right_order_unit if right is None else getattr(right, "order_unit", None)
    if lu != ru:
        return False
    # PC_KG: sold by piece, billed by weight; average piece weight can differ
    # (handled by min weight / increment) => same product.
    if lu == OrderUnit.PC_KG:
        return True
    law = left_avg_weight if left is None else getattr(left, "order_average_weight", None)
    raw = right_avg_weight if right is None else getattr(right, "order_average_weight", None)
    return law == raw


def _name_score(left_norm, right_norm):
    exact = left_norm == right_norm
    if exact:
        return 100, True
    wratio = fuzz.WRatio(left_norm, right_norm)
    token_sort = fuzz.token_sort_ratio(left_norm, right_norm)
    partial = fuzz.partial_ratio(left_norm, right_norm)
    # partial_ratio is very permissive on short/contained names; cap it.
    if abs(len(left_norm) - len(right_norm)) > 3:
        partial = min(partial, 90)
    score = max(wratio, token_sort, partial)
    score = min(score, 99)

    a = left_norm.split()
    b = right_norm.split()
    if a and b:
        # Penalize variant substitutions: same structure but a different word
        # (color/flavor/model/size) is usually not a duplicate.
        if len(a) == len(b):
            diffs = [(x, y) for x, y in zip(a, b) if x != y]
            if diffs:
                numeric_diff = any(any(ch.isdigit() for ch in x + y) for x, y in diffs)
                sim = sum(fuzz.ratio(x, y) for x, y in diffs) / len(diffs)
                if numeric_diff:
                    # Different size/weight/range => different product.
                    score = min(score, 72)
                elif sim < 70:
                    score = min(score, 78)
                elif sim < 85:
                    score = min(score, 88)
        else:
            # different token count: check overlap
            sa, sb = set(a), set(b)
            jaccard = len(sa & sb) / max(1, len(sa | sb))
            diff_tokens = list((sa ^ sb))
            numeric_diff = any(any(ch.isdigit() for ch in t) for t in diff_tokens)
            # short origin markers are weak signals (origin/country codes)
            origin_markers = {"be", "fr", "it", "es", "gr", "nl", "de", "uk", "us", "pt", "ch", "lu", "bio"}
            only_origin_markers = bool(diff_tokens) and all(t in origin_markers for t in diff_tokens)
            article_markers = {"le", "la", "les", "de", "du", "des", "au", "aux", "a", "l", "d"}
            only_article_markers = bool(diff_tokens) and all(t in article_markers for t in diff_tokens)
            option_markers = {"non", "sans", "avec"}
            has_option_marker = any(t in option_markers for t in diff_tokens)
            if numeric_diff:
                score = min(score, 78)
            elif only_origin_markers:
                score = min(score, 96)
            elif only_article_markers:
                score = min(score, 97)
            elif has_option_marker:
                score = min(score, 82)
            elif jaccard < 0.8:
                score = min(score, int(55 + 35 * jaccard))
            elif diff_tokens:
                # One name extends the other with extra meaningful tokens (flavor/variant).
                score = min(score, 84)
    return int(score), False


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
        .order_by("producer__short_profile_name", "long_name_v2", "id")[:MAX_DUPLICATE_PRODUCTS]
    )
    truncated = len(products) >= MAX_DUPLICATE_PRODUCTS and not producer_id

    # Precompute normalizations once per product (avoid repeated work in O(n^2) loop).
    normalized = {p.id: _normalize_name(p.long_name_v2) for p in products}

    pairs = []
    for i, left in enumerate(products):
        left_norm = normalized.get(left.id) or ""
        if not left_norm:
            continue
        for right in products[i + 1:]:
            if left.producer_id != right.producer_id:
                continue
            right_norm = normalized.get(right.id) or ""
            if not right_norm:
                continue
            score, exact_name = _name_score(left_norm, right_norm)
            same_conditioning = _same_conditioning(left, right)
            exact = exact_name and same_conditioning
            if exact_name and not same_conditioning:
                score = min(score, 88)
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

            if not exact:
                score = min(score, 99)
            if exact or score >= min_score:
                left_date = getattr(left, "last_offer_date", None)
                right_date = getattr(right, "last_offer_date", None)
                # Most recent on the left; no date means most recent.
                left_rank = (0, None) if left_date is None else (1, -left_date.toordinal())
                right_rank = (0, None) if right_date is None else (1, -right_date.toordinal())
                if right_rank < left_rank:
                    left, right = right, left
                    left_date, right_date = right_date, left_date
                same_conditioning_display = _same_conditioning(left, right)
                pairs.append(
                    {
                        "left": left,
                        "right": right,
                        "score": int(score),
                        "exact": exact,
                        "same_department": same_department,
                        "both_departments": bool(left.department_for_customer_id and right.department_for_customer_id),
                        "same_name": exact_name,
                        "same_conditioning": same_conditioning_display,
                    }
                )
    pairs.sort(key=lambda p: (-int(p["exact"]), -int(p["same_department"]), -p["score"], p["left"].producer_id, p["left"].id))
    return {"pairs": pairs[:limit], "truncated": truncated, "scanned": len(products)}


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
    qs = qs.select_related("department_for_customer")

    candidates = []
    for product in qs:
        other_name = product.long_name_v2 or ""
        other_normalized = _normalize_name(other_name)
        if not other_normalized:
            continue
        score, exact_name = _name_score(normalized, other_normalized)
        same_conditioning = True
        if order_unit is not None:
            same_conditioning = same_conditioning and order_unit == getattr(product, "order_unit", None)
            # PC_KG: sold by piece, billed by weight; average piece weight can differ.
            if same_conditioning and order_unit == OrderUnit.PC_KG:
                pass
            elif order_average_weight is not None:
                same_conditioning = same_conditioning and order_average_weight == getattr(product, "order_average_weight", None)
        elif order_average_weight is not None:
            same_conditioning = same_conditioning and order_average_weight == getattr(product, "order_average_weight", None)
        exact = exact_name and same_conditioning
        if exact_name and not same_conditioning:
            score = min(score, 88)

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

        if not exact:
            score = min(score, 99)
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
