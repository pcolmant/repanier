from dal import autocomplete
from django import forms
from django.contrib import admin
from django.db import transaction
from django.db.models import F
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache

from repanier.admin.inline_foreign_key_cache_mixin import InlineForeignKeyCacheMixin
from repanier.const import EMPTY_STRING, SaleStatus
from repanier.middleware import get_query_filters
from repanier.services.tasks import get_task_service
from repanier.models import (
    Customer,
    DeliveryBoard,
    Permanence,
    LUT_DeliveryPoint,
    Producer,
)


class ProducerAutocomplete(autocomplete.Select2QuerySetView):
    model = Producer

    search_fields = [
        "short_profile_name",
    ]

    def get_queryset(self):
        # Don't forget to filter out results depending on the visitor !
        if not self.request.user.is_staff:
            return Producer.objects.none()

        qs = super().get_queryset()
        qs = qs.filter(is_active=True)

        return qs


class DeliveryBoardInline(admin.TabularInline):
    model = DeliveryBoard
    ordering = ("id",)
    fields = ["delivery_comment_v2", "delivery_point", "status"]
    extra = 0
    readonly_fields = ["status"]

    def has_delete_permission(self, request, obj=None):
        object_id = request.resolver_match.kwargs.get("object_id", None)
        if object_id:
            # Update
            return Permanence.objects.filter(
                id=object_id, highest_status=SaleStatus.PLANNED
            ).exists()
        # Create
        return True

    def has_add_permission(self, request, obj):
        object_id = request.resolver_match.kwargs.get("object_id", None)
        if object_id:
            # Update
            return Permanence.objects.filter(
                id=object_id, highest_status=SaleStatus.PLANNED
            ).exists()
        # Create
        return True

    def has_change_permission(self, request, delivery_board=None):
        return True

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        form = formset.form
        widget = form.base_fields["delivery_comment_v2"].widget
        widget.attrs["size"] = "100%"
        widget = form.base_fields["delivery_point"].widget
        widget.can_add_related = False
        widget.can_change_related = False
        widget.can_delete_related = False
        return formset

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "delivery_point":
            kwargs["queryset"] = LUT_DeliveryPoint.objects.filter(
                is_active=True, rght=F("lft") + 1
            ).order_by("tree_id", "lft")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class SaleForm(forms.ModelForm):
    short_name_v2 = forms.CharField(
        label=_("Offer name"),
        widget=forms.TextInput(attrs={"style": "width:70%"}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if "producers" in self.fields:
            producer_field = self.fields["producers"]
            producer_field.widget.can_add_related = False

    class Meta:
        model = Permanence
        fields = "__all__"
        widgets = {
            "producers": autocomplete.ModelSelect2Multiple(
                url="admin:producer-autocomplete",
                attrs={"data-dropdown-auto-width": "true", "data-width": "100%"},
            ),
        }


class SaleAdmin(admin.ModelAdmin):
    form = SaleForm

    change_list_url = EMPTY_STRING
    description = EMPTY_STRING
    list_per_page = 15
    list_max_show_all = 15
    inlines = [DeliveryBoardInline]

    def get_inline_instances(self, request, obj=None):
        # The task-domain inline (PermanenceBoardInline) is provided by
        # the active task service: present only when repanier-tasks is
        # installed.
        instances = super().get_inline_instances(request, obj)
        for inline_class in get_task_service().task_inline_classes():
            instances.append(inline_class(self.model, self.admin_site))
        return instances
    date_hierarchy = "permanence_date"

    list_display_links = ("get_permanence_admin_display",)
    search_fields = [
        "producers__short_profile_name",
        "customerinvoice__customer__short_basket_name",
        "producerinvoice__producer__short_profile_name",
    ]

    def get_search_fields(self, request):
        # The task-board search is only valid while the tasks domain is
        # active (the PermanenceBoard model then lives in repanier-tasks).
        fields = list(super().get_search_fields(request))
        if get_task_service().is_enabled():
            fields.append("permanenceboard__customer__short_basket_name")
        return fields

    def get_redirect_to_change_list_url(self):
        return "{}{}".format(self.change_list_url, get_query_filters())

    @method_decorator(never_cache)
    def changelist_view(self, request, extra_context=None):
        # The status block of a permanence being processed (background thread)
        # polls display_status and reloads the page when done: the changelist
        # must never be served from the page cache, otherwise the spinner
        # never appears and the reload never fires.
        return super().changelist_view(request, extra_context)

    def get_fields(self, request, permanence=None):
        fields = [
            ("permanence_date", "picture"),
            "automatic_closing_date",
            "short_name_v2",
            self.description,
            "producers",
        ]

        return fields

    def get_readonly_fields(self, request, permanence=None):
        readonly_fields = [
            "status",
        ]
        if permanence is not None:
            if SaleStatus.PLANNED.value < permanence.status < SaleStatus.SEND.value:
                # Let add producer when the Sale is closed to be able to add products in admin.purchase
                # for a newly added producer.
                readonly_fields.append("producers")
            if (
                permanence.status >= SaleStatus.CLOSED.value
                or permanence.highest_status >= SaleStatus.CLOSED.value
            ):
                if "automatic_closing_date" not in readonly_fields:
                    readonly_fields.append("automatic_closing_date")
        return readonly_fields

    def get_formsets_with_inlines(self, request, obj=None):
        for inline in self.get_inline_instances(request, obj):
            # hide DeliveryBoardInline if no delivery point
            if (
                isinstance(inline, DeliveryBoardInline)
                and not LUT_DeliveryPoint.objects.filter(is_active=True).exists()
            ):
                continue
            # hide the task-domain inline (PermanenceBoardInline) when the
            # tasks domain is inactive
            if type(inline) in get_task_service().task_inline_classes() and (
                not get_task_service().is_enabled()
            ):
                continue
            yield inline.get_formset(request, obj), inline

    def get_actions(self, request):
        actions = super().get_actions(request)
        if "delete_selected" in actions:
            del actions["delete_selected"]
        if not actions:
            try:
                self.list_display.remove("action_checkbox")
            except ValueError:
                pass
            except AttributeError:
                pass
        return actions

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "producers":
            kwargs["queryset"] = Producer.objects.filter(is_active=True)
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    @transaction.atomic
    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        permanence = form.instance
        permanence.with_delivery_point = DeliveryBoard.objects.filter(
            permanence_id=permanence.id
        ).exists()
        if permanence.with_delivery_point:
            # Invariant: a permanence with delivery points must keep a public
            # (no-group) delivery point so non-group customers can order.
            permanence.ensure_public_delivery_board()
            permanence.with_delivery_point = DeliveryBoard.objects.filter(
                permanence_id=permanence.id
            ).exists()
        permanence.save(update_fields=["with_delivery_point"])

    def save_model(self, request, permanence, form, change):
        if change and ("permanence_date" in form.changed_data):
            get_task_service().update_boards_date(
                permanence.id, permanence.permanence_date
            )
        super().save_model(request, permanence, form, change)
