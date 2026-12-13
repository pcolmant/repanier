import re
import unicodedata

from rapidfuzz import fuzz

from repanier.models.product import Product


def _normalize_name(value):
    value = (value or "").strip().lower()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("œ", "oe").replace("æ", "ae")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def find_similar_products(
    *,
    name,
    producer_id,
    department_id=None,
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
        score = max(
            fuzz.WRatio(normalized, other_normalized),
            fuzz.token_set_ratio(normalized, other_normalized),
        )
        exact = normalized == other_normalized

        # Department/rayon weight: same department strengthens, different weakens slightly.
        if department_id and product.department_for_customer_id:
            if product.department_for_customer_id == department_id:
                score = min(100, score + 5)
            else:
                score = max(0, score - 5)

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
