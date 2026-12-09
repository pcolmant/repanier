from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.urls import path, reverse_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect

from repanier.picture.views import ajax_picture
from repanier.rest.version import version_rest
from repanier.tools import get_repanier_template_name
from repanier.views.btn_confirm_order_ajax import btn_confirm_order_ajax
from repanier.views.customer_history_class import CustomerHistoryView
from repanier.views.customer_invoice_class import CustomerInvoiceView
from repanier.views.customer_name_ajax import customer_name_ajax
from repanier.views.customer_product_description_ajax import (
    order_product_description_ajax,
)
from repanier.views.delivery_ajax import delivery_ajax
from repanier.views.delivery_select_ajax import delivery_select_ajax
from repanier.views.display_status_ajax import display_status
from repanier.views.download_customer_invoice import download_customer_invoice
from repanier.views.download_order_confirmation import (
    download_order_confirmation,
    download_order_confirmation_entry,
)
from repanier.views.reservation_status_ajax import (
    reservation_extend_ajax,
    reservation_status_ajax,
)
from repanier.views.forms import (
    AuthRepanierSetPasswordForm,
    AuthRepanierPasswordResetForm,
)
from repanier.views.home_info_ajax import home_info_ajax
from repanier.views.is_into_offer_ajax import is_into_offer
from repanier.views.like_ajax import like_ajax
from repanier.views.login_view import login_view
from repanier.views.logout_view import logout_view
from repanier.views.my_balance_ajax import my_balance_ajax
from repanier.views.my_cart_amount_ajax import my_cart_amount_ajax
from repanier.views.my_profile_view import my_profile_view
from repanier.views.order_ajax import order_ajax
from repanier.views.order_class import OrderView
from repanier.views.order_filter_view import order_filter_view
from repanier.views.order_init_ajax import order_init_ajax
from repanier.views.pickup_slot import select_pickup_slot
from repanier.views.order_select_ajax import order_select_ajax
from repanier.views.poll import poll_vote
from repanier.views.producer_invoice_class import ProducerInvoiceView
from repanier.views.reminder_view import reminder_view
from repanier.views.send_mail_to_coordinators_view import send_mail_to_coordinators_view
from repanier.views.task_class import TaskView
from repanier.views.task_form_ajax import task_form_ajax
from repanier.views.task_history_class import TaskHistoryView
from repanier.views.test_mail_config_ajax import test_mail_config_ajax
from repanier.views.admin_guide_view import admin_guide_view
from repanier.views.member_guide_view import member_guide_view
from repanier.views.unsubscribe_view import unsubscribe_view
from repanier.views.who_is_who_view import who_is_who_view
from repanier.views.accounting_exports_view import (
    AccountingExportAutocompleteCustomer,
    AccountingExportAutocompleteGroup,
    AccountingExportAutocompleteOffer,
    AccountingExportAutocompletePermanence,
    AccountingExportAutocompleteProducer,
    accounting_exports,
)
from repanier.views.dashboard_view import dashboard_view
from repanier.views.permanence_exports_view import (
    permanence_export_download,
    permanence_exports_view,
    producer_order_download,
)
from repanier.views.preparation_view import (
    preparation_page,
    preparation_snapshot,
    preparation_sync,
)
app_name = "repanier"
# https://consideratecode.com/2018/05/02/django-2-0-url-to-path-cheatsheet/
urlpatterns = [
    path(
        "permanence/<int:permanence_id>/exports/",
        permanence_exports_view,
        name="permanence_exports",
    ),
    path(
        "permanence/<int:permanence_id>/exports/<str:token>/",
        permanence_export_download,
        name="permanence_export_download",
    ),
    path(
        "permanence/<int:permanence_id>/producer-order/<int:producer_id>/<str:token>/",
        producer_order_download,
        name="producer_order_download",
    ),
    path(
        "permanence/<str:token>/prep/",
        preparation_page,
        name="preparation_page",
    ),
    path(
        "permanence/<str:token>/snapshot/",
        preparation_snapshot,
        name="preparation_snapshot",
    ),
    path(
        "permanence/<str:token>/sync/",
        preparation_sync,
        name="preparation_sync",
    ),
    path(
        "admin/accounting-exports/",
        accounting_exports,
        name="accounting_exports",
    ),
    path(
        "dashboard/",
        dashboard_view,
        name="dashboard",
    ),
    path(
        "admin/accounting-exports/autocomplete/permanence/",
        AccountingExportAutocompletePermanence.as_view(),
        name="accounting_export_autocomplete_permanence",
    ),
    path(
        "admin/accounting-exports/autocomplete/offer/",
        AccountingExportAutocompleteOffer.as_view(),
        name="accounting_export_autocomplete_offer",
    ),
    path(
        "admin/accounting-exports/autocomplete/producer/",
        AccountingExportAutocompleteProducer.as_view(),
        name="accounting_export_autocomplete_producer",
    ),
    path(
        "admin/accounting-exports/autocomplete/group/",
        AccountingExportAutocompleteGroup.as_view(),
        name="accounting_export_autocomplete_group",
    ),
    path(
        "admin/accounting-exports/autocomplete/customer/",
        AccountingExportAutocompleteCustomer.as_view(),
        name="accounting_export_autocomplete_customer",
    ),
    path("go_repanier/", login_view, name="login_form"),
    path("leave_repanier/", logout_view, name="logout"),
    path(
        "password_reset/",
        auth_views.PasswordResetView.as_view(
            success_url="/",
            # The form bellow is responsible of sending the recovery email
            form_class=AuthRepanierPasswordResetForm,
            template_name=get_repanier_template_name(
                "registration/password_reset_form.html"
            ),
            html_email_template_name=get_repanier_template_name(
                "registration/password_reset_email.html"
            ),
        ),
        name="password_reset",
    ),
    path(
        "password_reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name=get_repanier_template_name(
                "registration/password_reset_done.html"
            )
        ),
        name="password_reset_done",
    ),
    path(
        "password_reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            form_class=AuthRepanierSetPasswordForm,
            template_name=get_repanier_template_name(
                "registration/password_reset_confirm.html"
            ),
            success_url=reverse_lazy("repanier:password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "password_reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name=get_repanier_template_name(
                "registration/password_reset_complete.html"
            )
        ),
        name="password_reset_complete",
    ),
    path(
        "order/<int:permanence_id>/<int:delivery_id>/",
        never_cache(OrderView.as_view()),
        name="order_delivery_view",
    ),
    path(
        "order/<int:permanence_id>/",
        never_cache(OrderView.as_view()),
        name="order_view",
    ),
    # path(
    #     "like/<int:permanence_id>/",
    #     never_cache(OrderView.as_view()),
    #     {"like": True},
    #     name="like_view",
    # ),
    path(
        "order-filter/<int:permanence_id>/",
        order_filter_view,
        name="order_filter_view"
    ),
    # path(
    #     "order-description/<int:permanence_id>/",
    #     order_description_view,
    #     name="order_description_view",
    # ),
    path("ajax/order/", order_ajax, name="order_ajax"),
    path("ajax/delivery/", delivery_ajax, name="delivery_ajax"),
    path(
        "ajax/my-cart_amount/<int:permanence_id>/",
        my_cart_amount_ajax,
        name="my_cart_amount_ajax",
    ),
    path("ajax/my-balance/", my_balance_ajax, name="my_balance"),
    path("ajax/order-name/", customer_name_ajax, name="order_name"),
    path("ajax/home-info/", home_info_ajax, name="home_info"),
    path("ajax/order-init/", order_init_ajax, name="order_init_ajax"),
    path("ajax/reservation-status/", reservation_status_ajax, name="reservation_status_ajax"),
    path("ajax/reservation-extend/", reservation_extend_ajax, name="reservation_extend_ajax"),
    path("ajax/pickup-slot/", select_pickup_slot, name="select_pickup_slot"),
    path("ajax/order-select/", order_select_ajax, name="order_select_ajax"),
    path("ajax/delivery-select/", delivery_select_ajax, name="delivery_select_ajax"),
    path("ajax/permanence/", task_form_ajax, name="task_form_ajax"),
    path(
        "ajax/customer-product-description/",
        order_product_description_ajax,
        name="order_product_description_ajax",
    ),
    path(
        "ajax/upload-picture/<path:upload_to>/<int:size>/",
        ajax_picture,
        name="ajax_picture",
    ),
    path(
        "ajax/btn-confirm-order/", login_required(never_cache(btn_confirm_order_ajax)), name="btn_confirm_order_ajax"
    ),
    path(
        "ajax/display-status/<int:permanence_id>/",
        login_required(never_cache(display_status)),
        name="display_status",
    ),
    path("ajax/like/", login_required(never_cache(like_ajax)), name="like_ajax"),
    path("ajax/is-into-offer/<int:product_id>/", is_into_offer, name="is_into_offer"),
    path("ajax/test-mail-config/", test_mail_config_ajax, name="test_mail_config_ajax"),
    path("task-view/", never_cache(TaskView.as_view()), name="task_view"),
    path(
        "customer-invoice/<int:invoice_id>/<int:customer_id>/<int:permanence_id>/",
        login_required(CustomerInvoiceView.as_view()),
        name="customer_invoice_view",
    ),
    path(
        "customer-invoice/<int:invoice_id>/<int:customer_id>/",
        login_required(CustomerInvoiceView.as_view()),
        name="customer_invoice_view",
    ),
    path(
        "customer-history/<int:customer_id>/<int:permanence_id>/",
        login_required(CustomerHistoryView.as_view()),
        name="customer_history_view",
    ),
    path(
        "customer-history/<int:customer_id>/",
        login_required(CustomerHistoryView.as_view()),
        name="customer_history_view",
    ),
    path(
        "producer-invoice/<int:invoice_id>/<int:producer_id>/",
        login_required(ProducerInvoiceView.as_view()),
        name="producer_invoice_view",
    ),
    path(
        "coordinators/",
        send_mail_to_coordinators_view,
        name="send_mail_to_coordinators_view",
    ),
    path("who/", login_required(never_cache(csrf_protect(who_is_who_view))), name="who_is_who_view"),
    path("me/", login_required(never_cache(csrf_protect(my_profile_view))), name="my_profile_view"),
    # path("rest/permanences/", permanences_rest, name="permanences_rest"),
    # path(
    #     "rest/permanence/<int:permanence_id>/<str:producer_name>/<str:reference>/",
    #     permanence_producer_product_rest,
    #     name="permanence_producer_product_rest",
    # ),
    # path(
    #     "rest/permanence/<int:permanence_id>/<str:producer_name>/",
    #     permanence_producer_rest,
    #     name="permanence_producer_rest",
    # ),
    # path(
    #     "rest/departments-for-customers/",
    #     departments_for_customers_rest,
    #     name="departments_for_customers_rest",
    # ),
    # path(
    #     "rest/department-for-customer/<str:short_name>/",
    #     department_for_customer_rest,
    #     name="department_for_customer_rest",
    # ),
    # path("rest/producers/", producers_list, name="producers_rest"),
    # path(
    #     "rest/producer/<str:short_profile_name>/", producer_detail, name="producer_rest"
    # ),
    # path(
    #     "rest/products/<str:producer_short_profile_name>/",
    #     products_rest,
    #     name="products_rest",
    # ),
    # path(
    #     "rest/product/<str:producer_short_profile_name>/<str:reference>/",
    #     product_rest,
    #     name="product_rest",
    # ),
    path("rest/version/", version_rest, name="version_rest"),
    path(
        "dowload-customer-invoice/<int:customer_invoice_id>/",
        download_customer_invoice,
        name="download_customer_invoice",
    ),
    path(
        "download-order-confirmation/<int:customer_invoice_id>/",
        download_order_confirmation,
        name="download_order_confirmation",
    ),
    path(
        "download-last-order-confirmation/<int:customer_invoice_id>/",
        download_order_confirmation_entry,
        name="download_order_confirmation_entry",
    ),
    path(
        "unsubscribe/<str:customer_id>/<token>/",
        unsubscribe_view,
        name="unsubscribe_view",
    ),
    path(
        "task-history/",
        never_cache(TaskHistoryView.as_view()),
        name="task_history_view",
    ),
    path("rappeler/<str:token>/",
         reminder_view,
         name="reminder_view"),
    path("poll/<uuid:token>/", poll_vote, name="poll_vote"),
    path("admin-guide/", admin_guide_view, name="admin_guide"),
    path("admin-guide/<str:lang>/", admin_guide_view, name="admin_guide_lang"),
    path("member-guide/", member_guide_view, name="member_guide"),
    path("member-guide/<str:lang>/", member_guide_view, name="member_guide_lang"),
]
