from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.http import urlencode
from django.views.generic import ListView

from repanier.const import DECIMAL_ZERO, EMPTY_STRING
from repanier.models.customer import Customer
from repanier.models.lut import LUT_DepartmentForCustomer
from repanier.models.offeritem import OfferItemReadOnly
from repanier.models.permanence import Permanence
from repanier.models.producer import Producer
from repanier.models.staff import Staff
from repanier.tools import (
    sint,
    permanence_ok_or_404,
    get_repanier_template_name,
)


class OrderView(ListView):
    context_object_name = "offeritem_list"
    template_name = get_repanier_template_name("order_form.html")
    success_url = "/"
    paginate_by = 18
    paginate_orphans = 2

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.user = None
        self.customer = None
        self.first_page = False
        self.producer_id = "all"
        self.producer_set = Producer.objects.none()
        self.department_id = "all"
        self.department_set = LUT_DepartmentForCustomer.objects.none()
        self.communication = 0
        self.q = None
        self.is_basket = False
        self.is_like = False
        self.may_order = False
        self.permanence = None

    def get_template_names(self):
        if self.request.headers.get("HX-Request"):
            return [get_repanier_template_name("order_items_partial.html")]
        return [get_repanier_template_name("order_form.html")]

    def get(self, request, *args, **kwargs):
        from repanier.apps import REPANIER_SETTINGS_DISPLAY_ANONYMOUS_ORDER_FORM

        if not REPANIER_SETTINGS_DISPLAY_ANONYMOUS_ORDER_FORM:
            if not request.user.is_authenticated:
                return HttpResponseRedirect(
                    "{}?{}".format(reverse('repanier:login_form'), urlencode({'next': request.get_full_path()})))
        self.first_page = kwargs.get("page", True)
        permanence_id = sint(kwargs.get("permanence_id", 0))
        self.permanence = (
            Permanence.objects.filter(id=permanence_id)
            .only("id", "status", "permanence_date", "with_delivery_point")
            .first()
        )
        permanence_ok_or_404(self.permanence)
        self.user = request.user
        self.is_basket = self.request.GET.get("is_basket", False)
        self.is_like = self.request.GET.get("is_like", False)
        if not self.user.is_anonymous:
            self.customer = Customer.objects.filter(user_id=self.user.id).first()
        if self.customer is None:
            self.may_order = False
        else:
            self.may_order = self.customer.may_order

        self.q = self.request.GET.get("q", None)

        self.producer_set = Producer.objects.filter(
            permanence=self.permanence.id
        ).only("id", "short_profile_name")

        self.producer_id = self.request.GET.get("producer", "all")
        if self.producer_id != "all":
            self.producer_id = sint(self.producer_id)

        if self.producer_id == "all":

            self.department_set = (
                LUT_DepartmentForCustomer.objects.filter(
                    offeritem__permanence_id=self.permanence.id,
                    offeritem__is_active=True,
                    offeritem__may_order=True,  # Don't display technical products.
                    offeritem__producer__in=self.producer_set,
                )
                .order_by("tree_id", "lft")
                .distinct("id", "tree_id", "lft")
            )
        else:
            self.department_set = (
                LUT_DepartmentForCustomer.objects.filter(
                    offeritem__permanence_id=self.permanence.id,
                    offeritem__is_active=True,
                    offeritem__may_order=True,  # Don't display technical products.
                    offeritem__producer_id=self.producer_id,
                )
                .order_by("tree_id", "lft")
                .distinct("id", "tree_id", "lft")
            )

        self.department_id = self.request.GET.get("department", "all")
        if self.department_id != "all":
            self.department_id = sint(self.department_id)

        if len(request.GET) == 0:
            # This to let display a communication into a popup when the user is on the first order screen
            self.communication = True
        else:
            self.communication = False

        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        from repanier.apps import (
            REPANIER_SETTINGS_DISPLAY_ANONYMOUS_ORDER_FORM,
            REPANIER_SETTINGS_NOTIFICATION,
        )
        context = super().get_context_data(**kwargs)

        context["first_page"] = self.first_page
        context["permanence"] = self.permanence
        context["permanence_id"] = self.permanence.id
        # The notification global stays None when the process boots
        # against a not-yet-migrated database (CI): the order screen
        # must render anyway, like with a blank notification.
        context[
            "notification"
        ] = (
            REPANIER_SETTINGS_NOTIFICATION.get_notification_display()
            if REPANIER_SETTINGS_NOTIFICATION
            else EMPTY_STRING
        )
        if self.first_page:
            context["producer_set"] = self.producer_set
            context["staff_order"] = Staff.get_or_create_order_responsible()

        context["department_set"] = self.department_set
        context["producer_id"] = str(self.producer_id)
        context["department_id"] = str(self.department_id)

        if self.is_basket:
            context["is_basket"] = "yes"
            context["is_select_view"] = EMPTY_STRING
            context["is_basket_view"] = "active"
        else:
            context["is_basket"] = EMPTY_STRING
            context["is_select_view"] = "active"
            context["is_basket_view"] = EMPTY_STRING

        context["is_like"] = "yes" if self.is_like else EMPTY_STRING
        context["communication"] = self.communication
        context["q"] = self.q
        context["may_order"] = self.may_order
        if self.is_basket and self.may_order:
            # First paint of the basket view banner status dot: the same
            # fragment the AJAX refreshes on every cart change.
            from repanier.models.invoice import CustomerInvoice
            from repanier.tools import my_basket

            customer_invoice = CustomerInvoice.objects.filter(
                permanence_id=self.permanence.id, customer_id=self.customer.id
            ).first()
            context["basket_dot"] = my_basket(
                customer_invoice.is_order_confirm_send if customer_invoice else False,
                (
                    customer_invoice.get_total_price_with_tax()
                    if customer_invoice is not None
                    else DECIMAL_ZERO
                ),
            )["#basket_view_dot"]
        context[
            "display_anonymous_order_form"
        ] = REPANIER_SETTINGS_DISPLAY_ANONYMOUS_ORDER_FORM
        return context

    def get_queryset(self):
        from repanier.apps import REPANIER_SETTINGS_DISPLAY_ANONYMOUS_ORDER_FORM

        if self.customer is None and (
            not REPANIER_SETTINGS_DISPLAY_ANONYMOUS_ORDER_FORM
            or self.is_basket
            or self.is_like
        ):
            return OfferItemReadOnly.objects.none()

        qs = (
            OfferItemReadOnly.objects.filter(
                permanence_id=self.permanence.id,
            )
            # The order card template renders product, producer,
            # department and production modes for every line: load them
            # with the page instead of one query per card.
            .select_related(
                "product",
                "producer",
                "department_for_customer",
            )
            .prefetch_related("product__production_mode")
        )

        if self.is_basket:
            qs = qs.filter(
                purchase__customer__user=self.user,
                purchase__quantity_ordered__gt=0,
            )
        else:
            qs = qs.filter(
                is_active=True,
                may_order=True,  # Don't display technical products.
            )
            if self.producer_id != "all":
                qs = qs.filter(producer_id=self.producer_id)
            else:
                qs = qs.filter(producer__in=self.producer_set)
            if self.department_id != "all":
                department = (
                    LUT_DepartmentForCustomer.objects.filter(id=self.department_id)
                    .only("lft", "rght", "tree_id")
                    .first()
                )
                if department is not None:
                    tmp_qs = qs.filter(
                        department_for_customer__lft__gte=department.lft,
                        department_for_customer__rght__lte=department.rght,
                        department_for_customer__tree_id=department.tree_id,
                    )
                    if tmp_qs.exists():
                        # Restrict to this department only if any product exists in it
                        qs = tmp_qs
                    else:
                        # otherwise, act like self.department_id == 'all'
                        self.department_id = "all"

        if self.q and self.may_order:
            qs = qs.filter(
                long_name_v2__icontains=self.q,
            )

        qs = qs.order_by("preparation_sort_order_v2")
        if self.is_like:
            qs = qs.filter(product__likes__id=self.user.id)
        return qs.distinct()
