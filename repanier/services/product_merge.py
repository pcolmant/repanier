import logging

logger = logging.getLogger(__name__)


def product_merge_snapshot(left, right, score=None):
    from repanier.product_matching import _normalize_name, _same_conditioning

    return {
        "left_id": left.pk,
        "right_id": right.pk,
        "left_name": left.long_name_v2,
        "right_name": right.long_name_v2,
        "producer_id": left.producer_id,
        "same_name": _normalize_name(left.long_name_v2) == _normalize_name(right.long_name_v2),
        "same_conditioning": _same_conditioning(left, right),
        "left_order_unit": str(left.order_unit),
        "right_order_unit": str(right.order_unit),
        "left_avg_weight": str(left.order_average_weight),
        "right_avg_weight": str(right.order_average_weight),
        "left_reference": left.reference,
        "right_reference": right.reference,
        "left_active": left.is_active,
        "right_active": right.is_active,
        "score": score,
    }


def record_duplicate_decision(*, producer, left, right, decision, source, score=None, canonical=None, duplicate=None, user=None):
    from repanier.models.product_duplicate_decision import ProductDuplicateDecision

    try:
        ProductDuplicateDecision.objects.create(
            producer=producer,
            left_product=left,
            right_product=right,
            canonical_product=canonical,
            duplicate_product=duplicate,
            decision=decision,
            source=source,
            score=score,
            features_snapshot=product_merge_snapshot(left, right, score=score),
            decided_by=user if getattr(user, "is_authenticated", False) else None,
        )
    except Exception:
        # Feedback capture must not block the admin action (e.g. migration not applied yet).
        logger.warning("Could not record product duplicate decision", exc_info=True)
