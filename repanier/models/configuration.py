import logging
from datetime import time

from django.conf import settings
from django.contrib.sites.models import Site
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.template import Template
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _
from djangocms_text_ckeditor.fields import HTMLField
from repanier import extensions
from repanier.const import (
    AuthGroup, Currency, DECIMAL_ZERO, EMPTY_STRING, PermanenceName, AccountingMode
)
from repanier.fields.RepanierMoneyField import ModelRepanierMoneyField

logger = logging.getLogger(__name__)

class Configuration(models.Model):

    group_name = models.CharField(
        _("Name of the group"),
        max_length=50,
        default=settings.REPANIER_SETTINGS_GROUP_NAME,
    )
    login_attempt_counter = models.DecimalField(
        _("Sign in attempt counter"),
        default=DECIMAL_ZERO,
        max_digits=2,
        decimal_places=0,
    )
    login_locked_on = models.DateTimeField(
        # The temporary lock of the sign in, for the superuser account
        # of the site: same mechanism as the customers.
        _("Sign in locked on"),
        null=True,
        blank=True,
        default=None,
    )
    password_reset_on = models.DateTimeField(
        _("Password reset on"), null=True, blank=True, default=None
    )
    name = models.CharField(
        max_length=3,
        choices=PermanenceName.choices,
        default=PermanenceName.PERMANENCE,
        verbose_name=_("Offers name"),
    )
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        default=Currency.EUR,
        verbose_name=_("Currency"),
    )
    max_week_wo_participation = models.DecimalField(
        _("Alert the customer after this number of weeks without participation"),
        help_text=_("0 means: never display a pop-up."),
        default=DECIMAL_ZERO,
        max_digits=2,
        decimal_places=0,
        validators=[MinValueValidator(0)],
    )
    send_abstract_order_mail_to_customer = models.BooleanField(
        _("Send each customer an email with the orders of the whole group"), default=False
    )
    invoice = models.BooleanField(_("Enable accounting module"), default=True)
    display_anonymous_order_form = models.BooleanField(
        _("Allow the anonymous visitor to see the customer order screen"), default=True
    )
    display_who_is_who = models.BooleanField(
        _('Display the "who\'s who"'), default=True
    )
    automatic_closing_time = models.TimeField(
        _("Automatic closing time"),
        help_text=_(
            "Fixed time of day at which orders close when an automatic closing date is set on an offer."
        ),
        null=True,
        blank=True,
        default=time(5, 0),
    )
    reminder_hours_before_closing = models.PositiveSmallIntegerField(
        _("Reminder delay before closing (in hours)"),
        help_text=_("0 means: no automatic reminder before closing."),
        default=12,
    )
    reminder_only_for_callback = models.BooleanField(
        _("Send the pre-closing reminder only to members who clicked 'Remind me'"),
        default=True,
    )
    customer_must_confirm_order = models.BooleanField(
        _("Customer must confirm the order"),
        help_text=_(
            "Members must explicitly confirm their order; an unconfirmed order "
            "reserves the stock only for the grace period below."
        ),
        default=False,
    )
    order_confirmation_grace_minutes = models.PositiveSmallIntegerField(
        _("Order confirmation grace (in minutes)"),
        help_text=_("Minimum: 30 minutes."),
        default=60,
        validators=[MinValueValidator(30)],
    )
    bank_account = models.CharField(
        _("Bank account"), max_length=100, blank=True, default=EMPTY_STRING
    )
    vat_id = models.CharField(
        _("VAT id"), max_length=20, blank=True, default=EMPTY_STRING
    )
    # page_break_on_customer_check = models.BooleanField(
    #     _("Page break on customer check"), default=False
    # )
    membership_fee = ModelRepanierMoneyField(
        _("Membership fee"), default=DECIMAL_ZERO, max_digits=8, decimal_places=2
    )
    membership_fee_duration = models.DecimalField(
        _("Membership fee duration"),
        help_text=_("Number of months. 0 means: no membership fee."),
        default=DECIMAL_ZERO,
        max_digits=3,
        decimal_places=0,
        validators=[MinValueValidator(0)],
    )
    membership_fee_forced_on = models.DateField(
        _("Forced membership fee on"),
        help_text=_("Force a compulsory membership fee from this date."),
        null=True,
        blank=True,
    )
    permanence_of_last_cancelled_invoice = models.ForeignKey(
        "Permanence", on_delete=models.PROTECT, blank=True, null=True
    )
    group_label_v2 = models.CharField(
        _("Label to be shown on orders"),
        max_length=100,
        default=EMPTY_STRING,
        blank=True,
    )
    how_to_register_v2 = HTMLField(
        _("How to register"),
        help_text=EMPTY_STRING,
        default=EMPTY_STRING,
        blank=True,
    )
    offer_customer_mail_v2 = HTMLField(
        _("Contents of the order opening email sent to consumers authorized to order"),
        help_text=EMPTY_STRING,
        default=EMPTY_STRING,
        blank=True,
    )
    opening_mail_only_to_readers = models.BooleanField(
        _("Send the order opening email only to members who read their emails"),
        default=True,
        help_text=_(
            "Members who opened an email within the reader window, who signed in "
            "recently, new members, and members registered for a task still receive "
            "the opening email. Modifiable only by a Django superuser."
        ),
    )
    opening_mail_reader_window_days = models.PositiveSmallIntegerField(
        _("Reader window (days) for the order opening email"),
        default=180,
        validators=[MinValueValidator(1)],
        help_text=_(
            "A member who opened an email within this number of days is considered a reader."
        ),
    )
    order_customer_mail_v2 = HTMLField(
        _("Content of the order confirmation email sent to the concerned groups"),
        help_text=EMPTY_STRING,
        default=EMPTY_STRING,
        blank=True,
    )
    order_staff_mail_v2 = HTMLField(
        _(
            "Content of the order distribution email sent to the members enrolled to a task"
        ),
        help_text=EMPTY_STRING,
        default=EMPTY_STRING,
        blank=True,
    )
    order_producer_mail_v2 = HTMLField(
        _("Content of the order confirmation email sent to the producers concerned"),
        help_text=EMPTY_STRING,
        default=EMPTY_STRING,
        blank=True,
    )
    accounting_mode = models.CharField(
        _("Accounting mode"),
        max_length=3,
        choices=AccountingMode.choices,
        default=AccountingMode.INTERNAL_BANK,
        help_text=_(
            "Adapts the accounting workflow, closing screens and toolbar menus to the group's organization."
        ),
    )
    use_groups = models.BooleanField(
        _("Enable member groups / delivery points"),
        default=True,
        help_text=_(
            "Displays group and delivery point management in the toolbar and order forms."
        ),
    )
    use_invoice_by_basket = models.BooleanField(
        _("Enable producers preparation by basket"),
        default=True,
        help_text=_(
            "Displays the 'preparation by basket' option on producer records."
        ),
    )
    use_deposits = models.BooleanField(
        _("Enable returnable deposits"),
        default=True,
        help_text=_(
            "Displays deposit fields and columns on products, orders and exports."
        ),
    )
    use_mobile_preparation = models.BooleanField(
        _("Enable mobile preparation"),
        default=False,
        help_text=_(
            "Enables the signed GSM preparation page."
        ),
    )

    def clean(self):
        super().clean()

        errors = {}
        if self.accounting_mode == AccountingMode.SIMPLE_ORDERS:
            if self.use_invoice_by_basket:
                errors["use_invoice_by_basket"] = _(
                    "Preparation by basket cannot be enabled in simple orders mode."
                )
            if self.use_mobile_preparation:
                errors["use_mobile_preparation"] = _(
                    "Mobile preparation cannot be used for closure in simple orders mode."
                )

        # HTML email fields: normalize mailto links and validate Django template syntax.
        from repanier.email.email_content import normalize_mailto_links

        email_html_fields = [
            "offer_customer_mail_v2",
            "order_customer_mail_v2",
            "order_staff_mail_v2",
            "order_producer_mail_v2",
        ]
        for field_name in email_html_fields:
            value = getattr(self, field_name) or ""
            normalized = normalize_mailto_links(value)
            if normalized != value:
                setattr(self, field_name, normalized)
                value = normalized
            try:
                Template(value)
            except Exception as error_str:
                errors[field_name] = mark_safe("{}".format(error_str))

        if errors:
            raise ValidationError(errors)

    @classmethod
    def init_repanier(cls):
        from repanier.const import DECIMAL_ONE

        site = Site.objects.get_current()
        if site is not None:
            site.name = settings.REPANIER_SETTINGS_GROUP_NAME
            site.domain = settings.ALLOWED_HOSTS[0]
            site.save()

        cls.init_webmaster_group()
        cls.init_repanier_group()

        # Create the configuration record managed via the admin UI
        # coordinator = cls.init_firsts_users()
        # cls.init_home_page(coordinator)
        config = Configuration.objects.filter(id=DECIMAL_ONE).first()
        if config is None:
            # Restored or polluted databases may lack the id=1 row: reuse
            # the existing configuration instead of running the first-time
            # init (home page, footer alias...) again at every startup.
            config = Configuration.objects.order_by("id").first()
        # Enforce the singleton: a concurrent startup may have created
        # its own row next to the real one.
        if config is not None:
            Configuration.objects.exclude(id=config.id).delete()
        if config is None:
            config = Configuration.objects.create(
                group_name=settings.REPANIER_SETTINGS_GROUP_NAME,
                name=PermanenceName.PERMANENCE,
                bank_account="BE99 9999 9999 9999",
                currency=Currency.EUR,
            )
            config.init_email()
            config.save()

            coordinator = cls.init_firsts_users()
            cls.init_home_page(coordinator)
            cls.init_department()
        else:
            # Perform configuration_post_save
            config.save()

        return config

    @classmethod
    def init_webmaster_group(cls):
        # Create WEBMASTER group with correct rights
        from django.contrib.auth.models import Group, Permission
        from django.contrib.contenttypes.models import ContentType

        webmaster_group = (
            Group.objects.filter(name=AuthGroup.WEBMASTER).only("id").first()
        )
        if webmaster_group is None:
            webmaster_group = Group.objects.create(name=AuthGroup.WEBMASTER)
        content_types = ContentType.objects.exclude(
            app_label__in=[
                "admin",
                "auth",
                "contenttypes",
                "menus",
                "recurrence",
                "repanier",
                "reversion",
                "sessions",
                "sites",
            ]
        ).only("id")
        permissions = list(
            Permission.objects.filter(content_type__in=content_types).only("id")
        )
        # Additive: the exclude-list above already covers the extension
        # apps; the hook lets an extension grant extra permissions on this
        # group explicitly (fail-soft, deduplicated).
        permissions += extensions.group_permissions(AuthGroup.WEBMASTER)
        webmaster_group.permissions.set(permissions)

    # Models whose permissions are never granted to the repanier groups:
    # the duplicate-review and alias screens stay superuser-only (feature
    # in development). The staff model is view-only in the coordination
    # group so the whole management team can see who is responsible.
    REPANIER_SUPERUSER_ONLY_MODELS = frozenset({"productduplicatedecision", "productalias"})
    # Models of the product catalog, the only ones granted to the product
    # encoding manager group (REPANIER_PRODUCTS).
    REPANIER_PRODUCT_MODELS = frozenset(
        {"producer", "product", "lut_productionmode", "lut_departmentforcustomer"}
    )

    @classmethod
    def init_repanier_group(cls):
        # Create the REPANIER groups with the rights of each role:
        # - REPANIER (coordination): every repanier permission except the
        #   superuser-only models; staff is view-only;
        # - REPANIER_ADMIN: same minus the superuser-only models, staff full;
        # - REPANIER_PRODUCTS (product encoding): the catalog models only.
        # The extensions contribute their own permissions to the two
        # management groups (fail-soft hook, see
        # repanier.extensions.group_permissions): the core stays ignorant
        # of the installed extensions.
        from django.contrib.auth.models import Group, Permission

        def get_or_create_group(name):
            group = Group.objects.filter(name=name).only("id").first()
            if group is None:
                group = Group.objects.create(name=name)
            return group

        repanier_perms = list(
            Permission.objects.filter(content_type__app_label="repanier")
            .select_related("content_type")
            .only("id", "codename", "content_type__model")
        )

        def perms_for(models=None, exclude_models=frozenset(), staff_view_only=False):
            selected = []
            for permission in repanier_perms:
                model = permission.content_type.model
                if models is not None and model not in models:
                    continue
                if model in exclude_models:
                    continue
                if staff_view_only and model == "staff" and permission.codename != "view_staff":
                    continue
                selected.append(permission)
            return selected

        coordination = get_or_create_group(AuthGroup.REPANIER)
        coordination.permissions.set(
            perms_for(
                exclude_models=cls.REPANIER_SUPERUSER_ONLY_MODELS, staff_view_only=True
            )
            + extensions.group_permissions(AuthGroup.REPANIER)
        )

        repanier_admin = get_or_create_group(AuthGroup.REPANIER_ADMIN)
        repanier_admin.permissions.set(
            perms_for(exclude_models=cls.REPANIER_SUPERUSER_ONLY_MODELS)
            + extensions.group_permissions(AuthGroup.REPANIER_ADMIN)
        )

        products = get_or_create_group(AuthGroup.REPANIER_PRODUCTS)
        # view_staff as well: the "Management team" menu stays visible to
        # every staff member (read-only), only the Repanier admin edits it.
        products.permissions.set(
            perms_for(models=cls.REPANIER_PRODUCT_MODELS)
            + perms_for(models=frozenset({"staff"}), staff_view_only=True)
        )

    @classmethod
    def init_firsts_users(cls):
        # Create firsts users

        from repanier.models.producer import Producer
        from repanier.models.bankaccount import BankAccount
        from repanier.models.staff import Staff
        from repanier.models.customer import Customer

        Producer.get_or_create_group()
        customer_buyinggroup = Customer.get_or_create_group()
        very_first_customer = Customer.get_or_create_the_very_first_customer()
        BankAccount.open_account(
            customer_buyinggroup=customer_buyinggroup,
            very_first_customer=very_first_customer,
        )
        coordinator = Staff.get_or_create_any_coordinator()
        Staff.get_or_create_order_responsible()
        Staff.get_or_create_invoice_responsible()
        return coordinator

    @classmethod
    @transaction.atomic
    def init_home_page(cls, coordinator):
        # Create and publish first web page

        from cms.constants import X_FRAME_OPTIONS_DENY
        from cms import api
        from cms.models import Page
        from djangocms_alias.constants import DEFAULT_STATIC_ALIAS_CATEGORY_NAME
        from djangocms_alias.models import Alias, AliasContent, Category
        from django.contrib.auth.models import Group

        page = Page.objects.filter(is_home=True).first()
        if page is None:
            # The home page uses the plain page template (CMS_TEMPLATE_PAGE,
            # slot "subpage_content"); the historical CMS_TEMPLATE_HOME layout
            # (cms_home.html with home-hero/home-col-* slots) is not used for
            # new installs anymore. cms_home.html stays shipped because
            # existing sites still have a home page pointing at it.
            page = api.create_page(
                title="{}".format(_("Home")),
                soft_root=False,
                template=settings.CMS_TEMPLATE_PAGE,
                language=settings.LANGUAGE_CODE,
                parent=None,
                xframe_options=X_FRAME_OPTIONS_DENY,
                in_navigation=True,
            )
            page.set_as_homepage()
        placeholders = page.get_placeholders(settings.LANGUAGE_CODE)
        placeholder = placeholders.filter(slot="subpage_content").first()
        if placeholder is not None:
            api.add_plugin(
                placeholder=placeholder,
                plugin_type="TextPlugin",
                language=settings.LANGUAGE_CODE,
                body=getattr(settings, "CMS_TEMPLATE_BODY", EMPTY_STRING),
            )
        # django CMS >= 4: no more StaticPlaceholder model; the footer is a
        # static alias ({% static_alias "footer" %} in base.html).
        category = Category.objects.filter(
            translations__name=DEFAULT_STATIC_ALIAS_CATEGORY_NAME
        ).first()
        if category is None:
            category = Category.objects.create(name=DEFAULT_STATIC_ALIAS_CATEGORY_NAME)
        alias = Alias.objects.filter(
            static_code="footer", site__isnull=True
        ).first()
        if alias is None:
            alias = Alias.objects.create(
                category=category,
                static_code="footer",
                creation_method=Alias.CREATION_BY_CODE,
            )
        alias_content = AliasContent.objects.filter(
            alias=alias, language=settings.LANGUAGE_CODE
        ).first()
        if alias_content is None:
            alias_content = AliasContent.objects.create(
                alias=alias, name="footer", language=settings.LANGUAGE_CODE
            )
        api.add_plugin(
            placeholder=alias_content.placeholder,
            plugin_type="TextPlugin",
            language=settings.LANGUAGE_CODE,
            body=settings.CMS_TEMPLATE_FOOTER,
        )
        user = coordinator.customer_responsible.user
        user.groups.clear()
        group_id = Group.objects.filter(name=AuthGroup.WEBMASTER).first()
        user.groups.add(group_id)
        user.groups.remove(group_id)

    @classmethod
    def init_department(cls):
        from repanier.models.lut import LUT_DepartmentForCustomer

        if LUT_DepartmentForCustomer.objects.count() == 0:
            # Generate a template of LUT_DepartmentForCustomer
            parent = LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Vegetable")
            )
            parent = LUT_DepartmentForCustomer.objects.create(short_name_v2=_("Fruit"))
            parent = LUT_DepartmentForCustomer.objects.create(short_name_v2=_("Bakery"))
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Flour"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Bread"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Pastry"), parent=parent
            )
            parent = LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Butchery")
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Delicatessen"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Chicken"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Pork"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Beef"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Beef and pork"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Lamb"), parent=parent
            )
            parent = LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Grocery")
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Cookie"), parent=parent
            )
            parent = LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Creamery")
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Dairy"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Cow cheese"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Goat cheese"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Sheep cheese"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Mixed cheese"), parent=parent
            )
            parent = LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Icecream")
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Cup of icecream"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Icecream per liter"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Icecream in frisco"), parent=parent
            )
            parent = LUT_DepartmentForCustomer.objects.create(short_name_v2=_("Drink"))
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Juice"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Coffee"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Tea"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Herbal tea"), parent=parent
            )
            LUT_DepartmentForCustomer.objects.create(
                short_name_v2=_("Wine"), parent=parent
            )

    def init_email(self):
        self.offer_customer_mail_v2 = """
            Bonjour,<br />
            <br />
            Les commandes de la {{ permanence_link }} sont maintenant ouvertes auprès de : {{ offer_producer }}.<br />
            {% if offer_description %}<br />{{ offer_description }}<br />
            {% endif %} {% if offer_recent_detail %}<br />
            Nouveauté(s) :<br />
            {{ offer_recent_detail }}{% endif %}<br />
            <br />
            {{ exports_link }}<br />
            <br />
            {{ reminder_link }}
            {{ signature }}
            """
        self.order_customer_mail_v2 = """
            Bonjour {{ long_basket_name }},<br>
            <br>
            En pièce jointe vous trouverez le montant de votre panier {{ short_basket_name }} de la {{ permanence_link }}.<br>
            <br>
            {{ last_balance }}<br>
            {{ order_amount }}<br>
            {% if on_hold_movement %}{{ on_hold_movement }}<br>
            {% endif %} {% if payment_needed %}{{ payment_needed }}<br>
            {% endif %}<br>
            <br>
            {{ signature }}
            """
        self.order_staff_mail_v2 = """
            Cher/Chère membre de l'équipe de préparation,<br>
            <br>
            La liste de préparation de la {{ permanence_link }} n'est pas en pièce jointe : cliquez sur le bouton « Accéder aux listes de préparation pour faire ma tâche » en haut de ce mail, ou rendez-vous ici : {{ exports_link }}.<br>
            <br>
            L'équipe de préparation est composée de :<br>
            {{ board_composition_and_description }}<br>
            <br>
            {{ signature }}
            """
        self.order_producer_mail_v2 = """
            Cher/Chère {{ name }},<br>
            <br>
            {% if order_empty %}Le groupe ne vous a rien acheté pour la {{ permanence_link }}.{% else %}Voici la commande du groupe pour la {{ permanence_link }} :<br>
            {{ order_download_link }}<br>
            Ce lien est valable 30 jours.{% if duplicate %}<br>
            <strong>ATTENTION </strong>: La commande est présente en deux exemplaires. Le premier exemplaire est classé par produit et le duplicata est classé par panier.{% else %}{% endif %}{% endif %}<br>
            <br>
            {{ signature }}
            """
        self.save()

    def __str__(self):
        return self.group_name

    class Meta:
        verbose_name = _("Configuration")
        verbose_name_plural = _("Configurations")
