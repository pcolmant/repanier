from django.contrib import admin

from repanier.models.distribution import (
    DistributionEvent,
    Offer,
    PickupSlot,
)
from repanier.models.product_alias import ProductAlias


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ("title", "producer", "opening_at", "closing_at", "is_uncertain_arrival")
    list_filter = ("is_uncertain_arrival", "producer")
    search_fields = ("title", "producer__short_profile_name")


@admin.register(DistributionEvent)
class DistributionEventAdmin(admin.ModelAdmin):
    list_display = ("permanence", "offer", "distribution_date")
    list_filter = ("distribution_date",)
    search_fields = ("permanence__short_name_v2", "offer__title")


@admin.register(PickupSlot)
class PickupSlotAdmin(admin.ModelAdmin):
    list_display = ("distribution_event", "location", "starts_at", "ends_at")
    list_filter = ("starts_at",)
    search_fields = ("location", "distribution_event__permanence__short_name_v2")


@admin.register(ProductAlias)
class ProductAliasAdmin(admin.ModelAdmin):
    list_display = ("alias_label", "canonical_product", "confidence", "manually_validated")
    list_filter = ("manually_validated",)
    search_fields = ("alias_label", "canonical_product__long_name_v2")

    # The aliases are an internal tool of the duplicate detection
    # workflow: only Repanier administrators may browse them, whatever
    # the model permissions the coordination group grants.
    def _may_access(self, user):
        return user.is_superuser or getattr(user, "is_repanier_admin", False)

    def has_module_permission(self, request):
        return self._may_access(request.user) and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return self._may_access(request.user) and super().has_view_permission(request, obj)

    def has_add_permission(self, request):
        return self._may_access(request.user) and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return self._may_access(request.user) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._may_access(request.user) and super().has_delete_permission(request, obj)
