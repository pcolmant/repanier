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


def find_similar_products(*, name, producer_id, exclude_product_id=None, limit=5):
    normalized = _normalize_name(name)
    if not normalized or not producer_id:
        return []

    qs = Product.objects.filter(producer_id=producer_id, is_active=True)
    if exclude_product_id:
        qs = qs.exclude(pk=exclude_product_id)
    qs = qs.only("id", "long_name_v2", "reference", "order_unit", "is_into_offer")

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
        if exact or score >= 85:
            candidates.append(
                {
                    "product": product,
                    "score": int(score),
                    "exact": exact,
                }
            )

    candidates.sort(key=lambda c: (-int(c["exact"]), -c["score"], c["product"].id))
    return candidates[:limit]
