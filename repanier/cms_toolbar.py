from cms.api import can_change_page
from cms.cms_toolbars import ADMIN_MENU_IDENTIFIER, BasicToolbar, PAGE_MENU_IDENTIFIER
from cms.utils import page_permissions
from cms.utils.i18n import get_default_language
from cms.utils.permissions import get_model_permission_codename
from cms.utils.urlutils import admin_reverse, add_url_parameters
from django.utils.http import urlencode
from django.utils.translation import get_language_from_request
from djangocms_alias.cms_toolbars import ALIAS_MENU_IDENTIFIER
from djangocms_alias.constants import LIST_ALIAS_URL_NAME
from djangocms_alias.models import Alias

try:
    from cms.cms_toolbars import HELP_MENU_IDENTIFIER, HELP_MENU_BREAK
except:
    HELP_MENU_IDENTIFIER = 'help-menu'
    HELP_MENU_BREAK = 'Help Menu Break'
from cms.toolbar_pool import toolbar_pool
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from repanier import extensions
from repanier.models.poll import is_new_poll_enabled
from repanier.accounting_policy import AccountingPolicy
from repanier.services.tasks import get_task_service

from django.conf import settings

REPANIER_MENU_IDENTIFIER = "repanier-menu"


@toolbar_pool.register
class RepanierToolbar(BasicToolbar):
    def has_page_change_permission(self):
        if not hasattr(self, 'page_change_permission'):
            self.page_change_permission = can_change_page(self.request)
        return self.page_change_permission

    def populate(self):
        user = self.request.user
        if user.is_anonymous:
            return

        if ADMIN_MENU_IDENTIFIER in self.toolbar.menus:
            menu = self.toolbar.menus[ADMIN_MENU_IDENTIFIER]
            self.toolbar.remove_item(menu)
        if ALIAS_MENU_IDENTIFIER in self.toolbar.menus:
            menu = self.toolbar.menus[ALIAS_MENU_IDENTIFIER]
            self.toolbar.remove_item(menu)

        can_change = self.request.user.has_perm(
            get_model_permission_codename(Alias, 'change'),
        )
        if can_change:
            current_page_menu = self.toolbar.get_or_create_menu(
                PAGE_MENU_IDENTIFIER, _('Page'), position=1)
            url = admin_reverse(LIST_ALIAS_URL_NAME)
            obj = self.toolbar.get_object()
            language = obj.language if hasattr(obj, "language") else get_language_from_request(self.request)
            if language is None:
                language = get_default_language()
            url += f'?{urlencode({"language": language})}'
            current_page_menu.add_sideframe_item(_("Aliases"), url=url, position=1)

            # if isinstance(obj, AliasContent) and hasattr(obj, "alias_id"):
            #     current_page_menu.add_sideframe_item(
            #         _('Change alias settings'),
            #         url=admin_reverse(
            #             'djangocms_alias_alias_change',
            #             args=[obj.alias_id],
            #         ),
            #         disabled=not can_change,
            #         position=2
            #     )
            #     current_page_menu.add_sideframe_item(
            #         _('View usage'),
            #         url=admin_reverse(
            #             USAGE_ALIAS_URL_NAME,
            #             args=[obj.alias_id],
            #         ),
            #         position=3
            #     )


        repanier_menu = self.toolbar.get_or_create_menu(REPANIER_MENU_IDENTIFIER, _("Manage"), position=0)
        # self.toolbar.add_item(admin_menu, position=0)
        position = 0

        office_menu = repanier_menu.get_or_create_menu(
            "parameter-menu", _("Parameters ..."), position=position
        )
        position += 1

        if (
            self.request.user.is_superuser
            or getattr(self.request.user, "is_repanier_admin", False)
            or getattr(self.request.user, "is_order_manager", False)
            or getattr(self.request.user, "is_invoice_manager", False)
        ):
            repanier_menu.add_sideframe_item(
                _("Dashboard"),
                url=reverse("repanier:dashboard"),
                position=position,
            )
            position += 1

        url = reverse("admin:repanier_configuration_change", args=(1,))
        office_menu.add_sideframe_item(_("Configuration"), url=url)

        task_service = get_task_service()
        if task_service.is_enabled():
            # The role admin is registered by the task-domain extension;
            # the core asks the service for the url, it never references
            # the extension app itself.
            url = task_service.role_admin_url()
            if url:
                office_menu.add_sideframe_item(_("Tasks"), url=url)

        url = "{}?is_active__exact=1".format(
            reverse("admin:repanier_lut_productionmode_changelist")
        )
        office_menu.add_sideframe_item(_("Labels"), url=url)

        url = "{}?is_active__exact=1".format(
            reverse("admin:repanier_lut_departmentforcustomer_changelist")
        )
        office_menu.add_sideframe_item(_("Departments"), url=url)

        if AccountingPolicy.use_groups():
            url = "{}?is_active__exact=1".format(
                reverse("admin:repanier_lut_deliverypoint_changelist")
            )
            office_menu.add_sideframe_item(_("Delivery points"), url=url)

        url = reverse("admin:repanier_emaillog_changelist")
        office_menu.add_sideframe_item(_("Emails logs"), url=url)

        url = reverse("admin:repanier_notification_change", args=(1,))
        repanier_menu.add_sideframe_item(_('"Flash" ad'), url=url, position=position)
        position += 1

        if is_new_poll_enabled():
            repanier_menu.add_sideframe_item(
                _("Polls / Decisions"),
                url=reverse("admin:repanier_poll_changelist"),
            )
            position += 1

        url = reverse("admin:repanier_staff_changelist")
        repanier_menu.add_sideframe_item(
            _("Management team"), url=url, position=position
        )
        position += 1

        if AccountingPolicy.use_groups():
            url = "{}?is_active__exact=1".format(
                reverse("admin:repanier_group_changelist")
            )
            repanier_menu.add_sideframe_item(_("Groups"), url=url, position=position)
            position += 1

        url = "{}?is_active__exact=1".format(
            reverse("admin:repanier_customer_changelist")
        )
        repanier_menu.add_sideframe_item(_("Customers"), url=url, position=position)
        position += 1

        url = "{}?is_active__exact=1".format(
            reverse("admin:repanier_producer_changelist")
        )
        repanier_menu.add_sideframe_item(_("Producers"), url=url, position=position)
        position += 1

        url = reverse("admin:repanier_permanenceinpreparation_changelist")
        repanier_menu.add_sideframe_item(
            _("Offers in preparation"), url=url, position=position
        )
        position += 1

        accounting_mode = AccountingPolicy.accounting_mode()
        manage_accounting = AccountingPolicy.manage_accounting()
        if manage_accounting and AccountingPolicy.manage_bank_account():
            url = reverse("admin:repanier_bankaccount_changelist")
            repanier_menu.add_sideframe_item(
                _("Bank account transactions"), url=url, position=position
            )
            position += 1

        if AccountingPolicy.manage_bank_account() and (
            getattr(self.request.user, "is_invoice_manager", False)
            or getattr(self.request.user, "is_order_manager", False)
            or self.request.user.is_superuser
        ):
            repanier_menu.add_sideframe_item(
                _("Cash desk"),
                url=reverse("admin:permanence-caisse"),
                position=position,
            )
            position += 1

        repanier_menu.add_sideframe_item(
            _("Offers history"),
            url=reverse("admin:repanier_permanencedone_changelist"),
            position=position,
        )
        position += 1

        repanier_menu.add_sideframe_item(
            _("Rapport / listes"),
            url=reverse("repanier:accounting_exports"),
            position=position,
        )
        position += 1

        if self.request.user.is_superuser or getattr(
            self.request.user, "is_repanier_admin", False
        ):
            repanier_menu.add_sideframe_item(
                _("Product duplicate review"),
                url=reverse("admin:product-duplicate-learning"),
                position=position,
            )
            position += 1
            repanier_menu.add_sideframe_item(
                _("Product aliases"),
                url=reverse("admin:repanier_productalias_changelist"),
                position=position,
            )
            position += 1

        # The entries contributed by the installed extensions: the
        # extension owns the visibility logic (an empty list hides
        # everything) and the urls it contributes.
        for label, url in extensions.collect_menu_items(self.request):
            repanier_menu.add_sideframe_item(label, url=url, position=position)
            position += 1

        repanier_menu.add_break("custom-break", position=position)
        position += 1

        # cms users settings
        repanier_menu.add_sideframe_item(_("User settings"), url=admin_reverse("cms_usersettings_change"), position=position)
        position += 1
        # Users
        self.add_users_button(repanier_menu)
        # No logout button here: the repanier navbar (base.html) already
        # offers "Logout" to every authenticated user.
        # Help menu
        self.add_help_menu()

        # Pages, copy from
        can_change_page = self.has_page_change_permission()

        if not can_change_page:
            # Check if the user has permissions to change at least one page
            can_change_page = page_permissions.user_can_change_at_least_one_page(
                user=self.request.user,
                site=self.current_site,
            )

        if can_change_page:
            page_menu = self.toolbar.get_or_create_menu(PAGE_MENU_IDENTIFIER, _("Page"), position=1)

            try:
                # CMS version 4
                url = admin_reverse('cms_pagecontent_changelist')
            except:
                url = admin_reverse("cms_page_changelist")
            params = {'language': self.toolbar.request_language}
            if self.page:
                params['page_id'] = self.page.pk
            url = add_url_parameters(url, params)
            page_menu.add_sideframe_item(_('Page Tree'), url=url, position=0)

            url = reverse('admin:filer-directory_listing-root') # filer page admin
            page_menu.add_sideframe_item(_('Files'), url=url, position=1)


    def add_help_menu(self):
        """ Adds the help menu """
        self._help_menu = self.toolbar.get_or_create_menu(HELP_MENU_IDENTIFIER, _('Help'), position=-1)

        extra_menu_items = getattr(settings, 'CMS_EXTRA_HELP_MENU_ITEMS', False)
        if extra_menu_items:
            for label, url in extra_menu_items:
                item = self._help_menu.add_link_item(label, url=url)
                if not (url.startswith("http://") or url.startswith("https://")):
                    item.template = "cms/toolbar/items/item_link_blank.html"
