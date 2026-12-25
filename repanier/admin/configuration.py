from django import forms
from django.conf import settings
from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from repanier.const import EMPTY_STRING
from repanier.models.configuration import Configuration
from repanier.widget.button_test_mail_config import ButtonTestMailConfigWidget
from repanier.widget.simple_html import SimpleHTMLWidget


class ConfigurationDataForm(forms.ModelForm):
    group_name = forms.CharField(
        label=_("Name of the group"),
        max_length=50,
        initial=settings.REPANIER_SETTINGS_GROUP_NAME,
    )
    email = forms.CharField(
        label=_("Email"), required=True, initial=settings.DEFAULT_FROM_EMAIL
    )
    send_test_mail_button = forms.CharField(
        # label=_("Test the email address"),
        label=EMPTY_STRING,
        widget=ButtonTestMailConfigWidget,
        required=False,
    )
    group_label_v2 = forms.CharField(
        label=_("Label to be shown on orders"),
        required=False,
        widget=forms.TextInput(attrs={"style": "width:100% !important"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group_name"].widget.attrs["readonly"] = True
        self.fields["email"].widget.attrs["readonly"] = True
        from repanier.widget.email_template import required_variables_for, variables_for
        for name in [
            "offer_customer_mail_v2",
            "order_customer_mail_v2",
            "order_staff_mail_v2",
            "order_producer_mail_v2",
        ]:
            if name in self.fields:
                self.fields[name].widget = SimpleHTMLWidget(
                    field_name=name,
                    variables=variables_for(name),
                    required_variables=required_variables_for(name),
                    preview_url_name="config_email_preview",
                )
        if "how_to_register_v2" in self.fields:
            self.fields["how_to_register_v2"].widget = SimpleHTMLWidget()

    class Meta:
        model = Configuration
        fields = "__all__"

@admin.register(Configuration)
class ConfigurationAdmin(admin.ModelAdmin):
    form = ConfigurationDataForm

    def has_delete_permission(self, request, obj=None):
        # Nobody even a superadmin
        return False

    def has_add_permission(self, request):
        # Nobody even a superadmin
        # There is only one configuration record created at application start
        return False

    def has_change_permission(self, request, configuration=None):
        # The Repanier administrator and the coordination managers may edit
        # the configuration. The bank account is NOT editable here (see
        # bank_account_ini): it is ini-only, for everyone including the
        # superuser.
        user = request.user
        return bool(
            user.is_superuser
            or getattr(user, "is_repanier_admin", False)
            or getattr(user, "is_order_manager", False)
            or getattr(user, "is_invoice_manager", False)
        )

    def bank_account_ini(self, obj=None):
        # Read-only display of the live ini value (REPANIER_SETTINGS_BANK_ACCOUNT).
        value = getattr(settings, "REPANIER_SETTINGS_BANK_ACCOUNT", None)
        if not value:
            return _("Not set - define REPANIER_SETTINGS_BANK_ACCOUNT in the site .ini")
        return value

    bank_account_ini.short_description = _("Bank account (site .ini, read-only)")

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        # The bank account is ini-only for everyone, superuser included.
        if "bank_account_ini" not in fields:
            fields.append("bank_account_ini")
        if not request.user.is_superuser:
            # Quota-protection settings are reserved to the Django superuser
            fields += [
                "opening_mail_only_to_readers",
                "opening_mail_reader_window_days",
            ]
        return fields

    def get_fieldsets(self, *args, **kwargs):
        fieldsets = [
            (
                _("General"),
                {
                    "fields": [
                        ("group_name", "name"),
                        "email",
                        "send_test_mail_button",
                        "group_label_v2",
                    ],
                },
            ),
            (
                _("Operating mode & progressive features"),
                {
                    "fields": (
                        "accounting_mode",
                        "use_groups",
                        "use_invoice_by_basket",
                        "use_deposits",
                        "use_mobile_preparation",
                    ),
                },
            ),
            (
                _("Orders and participation"),
                {
                    "fields": [
                        "display_anonymous_order_form",
                        "display_who_is_who",
                        "max_week_wo_participation",
                        ("automatic_closing_time", "reminder_hours_before_closing"),
                        "reminder_only_for_callback",
                        ("customer_must_confirm_order", "order_confirmation_grace_minutes"),
                        "how_to_register_v2",
                    ],
                },
            ),
            (
                _("Membership fee"),
                {
                    "fields": [
                        ("membership_fee", "membership_fee_duration"),
                        "membership_fee_forced_on",
                    ],
                },
            ),
            (
                _("Payments and invoicing"),
                {
                    "fields": [
                        # Read-only ini value (REPANIER_SETTINGS_BANK_ACCOUNT):
                        # the bank account is never edited from the admin UI.
                        "bank_account_ini",
                        ("currency", "vat_id"),
                    ],
                },
            ),
        ]

        fieldsets.append(
            (
                _("Opening mails"),
                {
                    "classes": ("collapse",),
                    "fields": (
                        "offer_customer_mail_v2",
                        "opening_mail_only_to_readers",
                        "opening_mail_reader_window_days",
                    ),
                },
            )
        )

        if settings.REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
            ordering_mail_fields = (
                "order_customer_mail_v2",
                "order_producer_mail_v2",
                "order_staff_mail_v2",
            )
        else:
            ordering_mail_fields = (
                "order_customer_mail_v2",
                "order_producer_mail_v2",
                "order_staff_mail_v2",
            )
        fieldsets.append(
            (
                _("Ordering mails"),
                {
                    "classes": ("collapse",),
                    "fields": ordering_mail_fields,
                },
            )
        )

        return fieldsets
