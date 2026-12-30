
from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.contrib.auth import get_user_model
from django.core.validators import MinValueValidator
from django.db.models import Count, Q
from django.forms import Textarea, TextInput
from django.http import HttpResponse
from django.utils.translation import gettext_lazy as _
from repanier import extensions
from repanier.const import EMPTY_STRING, DECIMAL_ONE
from repanier.const import REPANIER_MONEY_ZERO
from repanier.fields.RepanierMoneyField import FormRepanierMoneyField
from repanier.models import Customer
from repanier.models import LUT_DeliveryPoint
from repanier.models.group import Group
from repanier.xlsx.xlsx_invoice import export_invoice
from repanier.accounting_policy import AccountingPolicy


class UserDataForm(forms.ModelForm):
    email = forms.EmailField(
        label=_("Email"),
        required=True,
        widget=forms.TextInput(
            attrs={"placeholder": _("Email"), "style": "width: 70%;"}
        ),
    )
    user = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def clean(self):
        if any(self.errors):
            # Don't bother validating the formset unless each form is valid on its own
            return
        # cleaned_data = super().clean()
        short_basket_name_field = "short_basket_name"
        short_basket_name = self.cleaned_data.get(short_basket_name_field)
        if not short_basket_name:
            self.add_error(
                short_basket_name_field, _("The given short_basket_name must be set")
            )
        # Check that the short_basket_name is set
        qs = Customer.objects.filter(short_basket_name=short_basket_name)
        if self.instance.id is not None:
            qs = qs.exclude(id=self.instance.id)
        if qs.exists():
            self.add_error(
                short_basket_name_field,
                _("The given short_basket_name is used by another user."),
            )
        # Check that the email is set
        email = self.cleaned_data["email"].lower()
        user_model = get_user_model()
        # The sign in matches e-mail addresses case insensitively:
        # a variant differing by case only would open the same door
        qs = user_model.objects.filter(
            Q(username__iexact=email) | Q(email__iexact=email)
        )
        if self.instance.id is not None:
            qs = qs.exclude(id=self.instance.user_id)
        if qs.exists():
            self.add_error(
                "email",
                _("The email address {} is already used by another user.").format(
                    email
                ),
            )
        bank_account1 = self.cleaned_data["bank_account1"]
        if bank_account1:
            qs = Group.objects.filter(
                Q(bank_account1=bank_account1) | Q(bank_account2=bank_account1)
            )
            if self.instance.id is not None:
                qs = qs.exclude(id=self.instance.id)
            if qs.exists():
                self.add_error(
                    "bank_account1",
                    _("This bank account already belongs to another customer."),
                )
        bank_account2 = self.cleaned_data["bank_account2"]
        if bank_account2:
            qs = Group.objects.filter(
                Q(bank_account1=bank_account2) | Q(bank_account2=bank_account2)
            )
            if self.instance.id is not None:
                qs = qs.exclude(id=self.instance.id)
            if qs.exists():
                self.add_error(
                    "bank_account2",
                    _("This bank account already belongs to another customer."),
                )
        # return cleaned_data

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        change = self.instance.id is not None
        short_basket_name = self.data["short_basket_name"]
        email = self.data["email"].lower()
        user_model = get_user_model()
        if change:
            user = user_model.objects.get(id=self.instance.user_id)
            user.username = email
            user.email = email
            user.first_name = EMPTY_STRING
            user.last_name = short_basket_name
            user.save()
        else:
            user = user_model.objects.create_user(
                username=email,
                email=email,
                password=None,
                first_name=EMPTY_STRING,
                last_name=short_basket_name,
            )
        self.user = user
        return self.instance


def create__group_action(year):
    def action(modeladmin, request, group_qs):
        # To the customer we speak of "invoice".
        # This is the detail of the invoice, i.e. sold products
        wb = None
        for group in group_qs:
            wb = export_invoice(year=year, customer=group, wb=wb, sheet_name=str(group))
        if wb is not None:
            response = HttpResponse(
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            response[
                "Content-Disposition"
            ] = "attachment; filename={0}-{1}.xlsx".format(
                "{} {}".format(_("Accounting"), year),
                settings.REPANIER_SETTINGS_GROUP_NAME,
            )
            wb.save(response)
            return response
        return

    name = "export_producer_{}".format(year)
    return (
        name,
        (action, name, _("Export the list of products purchased in {}").format(year)),
    )


class GroupWithUserDataForm(UserDataForm):
    customers = forms.ModelMultipleChoiceField(
        Customer.objects.filter(
            may_order=True,
            group__isnull=True,
            represent_this_buyinggroup=False,
        ),
        label=_("Members"),
        widget=FilteredSelectMultiple(_("Members"), False),
        required=False,
    )
    transport = FormRepanierMoneyField(
        label=_("Shipping cost"),
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        initial=REPANIER_MONEY_ZERO,
        required=False,
    )
    min_transport = FormRepanierMoneyField(
        label=_("Minimum order amount for free shipping cost"),
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        initial=REPANIER_MONEY_ZERO,
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.id:
            # The members of a group are the customers whose group FK
            # points here - whether or not a delivery point exists yet
            # (a mirror group fed by the passport may have none, and
            # without this they would be invisible here and detached
            # on the next save).
            self.fields["customers"].initial = Customer.objects.filter(
                group_id=self.instance.id
            )
            self.fields["customers"].queryset = Customer.objects.filter(
                Q(may_order=True, group__isnull=True)
                | Q(group_id=self.instance.id)
            ).distinct()
            delivery_point = LUT_DeliveryPoint.objects.filter(
                group_id=self.instance.id
            ).first()
            if delivery_point is not None:
                self.fields["transport"].initial = delivery_point.transport
                self.fields["min_transport"].initial = delivery_point.min_transport
        else:
            self.fields["customers"].initial = Customer.objects.none()
            self.fields["customers"].queryset = Customer.objects.filter(
                Q(may_order=True, group_id__isnull=True)
            )
        # extra fields contributed by the extensions (e.g. the passport
        # home-site select of a mirror group)
        extensions.group_admin_form_fields(self, self.instance)

    class Meta:
        widgets = {
            "long_basket_name": TextInput(attrs={"style": "width: 70%;"}),
            "address": Textarea(
                attrs={"rows": 4, "cols": 80, "style": "height: 5em; width: 95%;"}
            ),
            "memo": Textarea(
                attrs={"rows": 4, "cols": 160, "style": "height: 5em; width: 95%;"}
            ),
        }
        model = Group
        fields = "__all__"

@admin.register(Group)
class GroupWithUserDataAdmin(admin.ModelAdmin):
    form = GroupWithUserDataForm
    list_display = (
        "__str__",
        "get_balance",
        "date_balance",
        "long_basket_name",
        "phone1",
        "get_email",
        "is_active",
        "get_external_arrivals",
        "get_member_counter",
    )
    search_fields = (
        "short_basket_name",
        "long_basket_name",
        "user__email",
    )
    list_filter = ("is_active",)
    list_per_page = 16
    list_max_show_all = 16

    def has_delete_permission(self, request, customer=None):
        if not AccountingPolicy.use_groups():
            return False
        return request.user.is_repanier_admin

    def has_add_permission(self, request):
        if not AccountingPolicy.use_groups():
            return False
        user = request.user
        return (
            getattr(user, "is_order_manager", False)
            or getattr(user, "is_invoice_manager", False)
        )

    def has_change_permission(self, request, group=None):
        if not AccountingPolicy.use_groups():
            return False
        return self.has_delete_permission(request)

    def get_email(self, group):
        if group.user is not None:
            return group.user.email
        else:
            return EMPTY_STRING

    get_email.short_description = _("Email")
    get_email.admin_order_field = "user__email"

    def get_last_login(self, group):
        if group.user is not None and group.user.last_login is not None:
            return group.user.last_login.strftime(settings.DJANGO_SETTINGS_DATE)
        else:
            return EMPTY_STRING

    get_last_login.short_description = _("Last sign in")
    get_last_login.admin_order_field = "user__last_login"

    def get_actions(self, request):
        actions = super().get_actions(request)
        if "delete_selected" in actions:
            del actions["delete_selected"]
        return actions

    def get_fieldsets(self, request, group=None):
        if not AccountingPolicy.use_groups():
            return ((None, {"fields": ()}),)
        fields_advanced = None
        fields_basic = [
            "short_basket_name",
            "long_basket_name",
            "email",
            "phone1",
            "phone2",
            "memo",
            "price_list_multiplier",
            ("transport", "min_transport"),
            "accepts_passport_members",
            "customers",
            "is_active",
            "bank_account1",
            "bank_account2",
        ]
        # let the extensions append their extra fields to the basic fieldset
        extensions.group_admin_fieldsets(request, fields_basic, group)

        identity = []
        contact = []
        delivery = []
        members = []
        access = []
        bank = []
        section_for = {
            "short_basket_name": identity,
            "long_basket_name": identity,
            "is_active": identity,
            "email": contact,
            "phone1": contact,
            "phone2": contact,
            "price_list_multiplier": delivery,
            ("transport", "min_transport"): delivery,
            "memo": delivery,
            "customers": members,
            "accepts_passport_members": access,
            "bank_account1": bank,
            "bank_account2": bank,
        }
        for field in fields_basic:
            section_for.get(field, access).append(field)

        fieldsets = [
            (
                _("Identity"),
                {
                    "fields": identity,
                    "description": _("Name shown to members and status of this group."),
                },
            ),
            (
                _("Contact"),
                {
                    "fields": contact,
                    "description": _("How to reach the person responsible for the group."),
                },
            ),
            (
                _("Ordering & delivery"),
                {
                    "fields": delivery,
                    "description": _(
                        "Pricing and delivery settings applied to orders for this group."
                    ),
                },
            ),
            (
                _("Members"),
                {
                    "fields": members,
                    "description": _(
                        "Select the customers who belong to this group. "
                        "A customer can belong to only one group."
                    ),
                },
            ),
            (
                _("Access & passport"),
                {
                    "fields": access,
                    "description": _(
                        "Control whether this group is active for external access "
                        "and link it to a family site when needed."
                    ),
                },
            ),
            (
                _("Bank details"),
                {
                    "fields": bank,
                    "description": _("Bank accounts used to identify payments for this group."),
                },
            ),
        ]
        # Drop empty sections (defensive).
        fieldsets = [(name, opts) for name, opts in fieldsets if opts["fields"]]

        if group is not None:
            fields_advanced = ["get_admin_balance", "get_admin_date_balance"]
        if fields_advanced is not None:
            fieldsets.append(
                (
                    _("Advanced options"),
                    {"classes": ("collapse",), "fields": fields_advanced},
                )
            )
        return tuple(fieldsets)

    def get_readonly_fields(self, request, group=None):
        if group is not None:
            readonly_fields = [
                "get_admin_date_balance",
                "get_admin_balance",
                "get_purchase_counter",
            ]
            return readonly_fields
        return []

    def get_form(self, request, group=None, **kwargs):

        # let the extensions DECLARE their extra fields on the form class
        # BEFORE the admin validates the fieldsets against it
        extensions.group_admin_form_class_fields(GroupWithUserDataForm, group)
        form = super().get_form(request, group, **kwargs)

        email_field = form.base_fields["email"]
        if group is not None:
            user_model = get_user_model()
            user = user_model.objects.get(id=group.user_id)
            # username_field.initial = getattr(user, user_model.USERNAME_FIELD)
            email_field.initial = user.email
        else:
            # Clean data displayed
            email_field.initial = EMPTY_STRING
        # Generic wording for the arrivals flag: the federated sign-in
        # behind it is a private extension, the core only carries the flag.
        arrivals_field = form.base_fields.get("accepts_passport_members")
        if arrivals_field is not None:
            arrivals_field.label = _("Enable the Repanier passport for this group")
            arrivals_field.help_text = _(
                "Members of another Repanier site of the family can then "
                "sign in here with the account of their home site."
            )
        return form

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        qs = qs.filter(is_group=True)
        # The member counter of the column, without one query per row.
        qs = qs.annotate(member_counter=Count("customer"))
        return qs

    def get_list_display(self, request):
        fields = list(super().get_list_display(request))
        if not AccountingPolicy.is_internal_bank():
            # Without the internal bank flow, balances are not tracked:
            # hide the "Balance" and "Balance date" columns. The member
            # count stays available through the "# members" column.
            fields = [f for f in fields if f not in ("get_balance", "date_balance")]
        return fields

    def get_external_arrivals(self, group):
        # Does this group accept the members arriving from another site
        # (the federated door of a private extension reads this flag)?
        return group.accepts_passport_members

    get_external_arrivals.short_description = _("Passport")
    get_external_arrivals.boolean = True
    get_external_arrivals.admin_order_field = "accepts_passport_members"

    def get_member_counter(self, group):
        # How many members the group counts today. An empty cell when
        # there is none.
        counter = getattr(group, "member_counter", 0) or 0
        return str(counter) if counter else EMPTY_STRING

    get_member_counter.short_description = _("# members")
    get_member_counter.admin_order_field = "member_counter"

    def save_model(self, request, group, form, change):
        group.user = form.user
        form.user.is_staff = False
        form.user.is_active = group.is_active
        form.user.save()
        super().save_model(request, group, form, change)
        delivery_point = LUT_DeliveryPoint.objects.filter(group_id=group.id).first()
        if delivery_point is None:
            delivery_point = LUT_DeliveryPoint.objects.create(group=group)
        delivery_point.is_active = form.cleaned_data["is_active"]
        delivery_point.transport = form.cleaned_data["transport"]
        delivery_point.min_transport = form.cleaned_data["min_transport"]
        delivery_point.short_name_v2 = form.cleaned_data["short_basket_name"]
        delivery_point.save()
        Customer.objects.filter(group_id=group.id).update(group_id=None)
        Customer.objects.filter(id__in=form.cleaned_data["customers"]).update(
            group_id=group.id, price_list_multiplier=DECIMAL_ONE
        )
        # let the extensions persist their extra fields
        extensions.group_admin_save(request, group, form, change)
