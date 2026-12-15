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


def execute_product_merge(*, producer, left, right, canonical, duplicate, user=None, delete_conflicting_duplicate_rows=False):
    """Execute product merge. Returns dict: {ok, message, level, conflicts, redirect_producer_id}.

    The caller (admin view) is responsible for permissions, request parsing and UI messages.
    """
    from django.db import transaction
    from django.db.models import ProtectedError
    from repanier.const import SaleStatus
    from repanier.models.offeritem import OfferItem, OfferItemReadOnly
    from repanier.models.product import Product
    from repanier.models.product_alias import ProductAlias
    from repanier.models.product_duplicate_decision import ProductDuplicateDecision
    from repanier.models.purchase import Purchase

    closed_statuses = {SaleStatus.INVOICED, SaleStatus.ARCHIVED, SaleStatus.CANCELLED}
    with transaction.atomic():
        list(Product.objects.filter(pk__in=[left.pk, right.pk]).select_for_update())
        if ProductDuplicateDecision.objects.filter(
            decision=ProductDuplicateDecision.DECISION_MERGED,
            canonical_product_id=canonical.pk,
            duplicate_product_id=duplicate.pk,
        ).exists():
            return {"ok": True, "already_merged": True, "conflicts": [], "protected": False}
        duplicate.refresh_from_db(fields=["is_active"])
        if not duplicate.is_active:
            return {"ok": False, "inactive_duplicate": True, "conflicts": [], "protected": False}

        conflict_qs = (
            OfferItemReadOnly.objects.filter(product_id=duplicate.pk)
            .filter(permanence_id__in=OfferItemReadOnly.objects.filter(product_id=canonical.pk).values("permanence_id"))
            .select_related("permanence")
            .order_by("-permanence__permanence_date", "-id")
        )
        conflict = conflict_qs.first()
        deletable = []
        undeletable_labels = []
        if conflict:
            conflict_perm_ids = list(conflict_qs.values_list("permanence_id", flat=True).distinct())
            duplicate_rows = list(
                OfferItem.objects.filter(product_id=duplicate.pk, permanence_id__in=conflict_perm_ids)
                .select_related("permanence")
            )
            seen = set()
            for row in duplicate_rows:
                if Purchase.objects.filter(offer_item_id=row.pk).exists() or row.permanence.status not in closed_statuses:
                    if row.permanence_id not in seen:
                        seen.add(row.permanence_id)
                        undeletable_labels.append(getattr(row.permanence, "get_permanence_display", lambda: str(row.permanence))())
                else:
                    deletable.append(row)
            if undeletable_labels:
                return {"ok": False, "conflicts": undeletable_labels, "protected": False}
            if not delete_conflicting_duplicate_rows:
                return {"ok": False, "conflicts": undeletable_labels, "protected": False}
            for row in deletable:
                row.delete()

        try:
            OfferItemReadOnly.objects.filter(product_id=duplicate.pk).update(product_id=canonical.pk)
            for alias in ProductAlias.objects.filter(canonical_product_id=duplicate.pk):
                if ProductAlias.objects.filter(canonical_product_id=canonical.pk, alias_label=alias.alias_label).exclude(pk=alias.pk).exists():
                    alias.delete()
                else:
                    alias.canonical_product_id = canonical.pk
                    alias.save(update_fields=["canonical_product"])
            dup_name = (duplicate.long_name_v2 or "").strip()
            if dup_name:
                ProductAlias.objects.get_or_create(
                    canonical_product_id=canonical.pk,
                    alias_label=dup_name,
                    defaults={"confidence": 100, "manually_validated": True},
                )
            duplicate.is_active = False
            duplicate.is_into_offer = False
            duplicate.save(update_fields=["is_active", "is_into_offer"])
            record_duplicate_decision(
                producer=producer, left=left, right=right,
                decision=ProductDuplicateDecision.DECISION_MERGED,
                source=ProductDuplicateDecision.SOURCE_MERGE,
                canonical=canonical, duplicate=duplicate,
                user=user,
            )
        except ProtectedError:
            return {"ok": False, "protected": True, "conflicts": []}

    return {"ok": True, "already_merged": False, "conflicts": [], "protected": False, "deleted_conflicts": bool(conflict)}
