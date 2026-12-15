import uuid

from django.contrib import messages
from django.utils.translation import gettext_lazy as _

from repanier.const import EMPTY_STRING
from repanier.models import Product
from repanier.tools import cap


def flip_flop_is_into_offer(queryset):
    for product in queryset.filter(is_active=True):
        product.is_into_offer = not product.is_into_offer
        product.save(update_fields=["is_into_offer", "stock"])


def admin_duplicate(product, producer):
    user_message = _("The product is duplicated. Please review the reference of the new product.")
    user_message_level = messages.INFO
    long_name_postfix = "{}".format(_(" (COPY)"))
    max_length = Product._meta.get_field("long_name_v2").max_length - len(
        long_name_postfix
    )
    new_long_name = "{}{}".format(
        cap(product.long_name_v2, max_length), long_name_postfix
    )
    old_product_production_mode = product.production_mode.all()
    product.id = None
    # Keep reference user-managed (do not auto-generate a UUID here).
    product.reference = EMPTY_STRING
    # technical_uuid is UNIQUE/NOT NULL on production databases
    # (migrate_product_reference): never reuse the original product's uuid.
    product.technical_uuid = uuid.uuid4()
    product.producer = producer
    product.long_name_v2 = new_long_name
    product.offer_description_v2 = EMPTY_STRING
    product.save()
    for production_mode in old_product_production_mode:
        product.production_mode.add(production_mode.id)
    return user_message, user_message_level
