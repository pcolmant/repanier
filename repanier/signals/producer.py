from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from repanier.const import DECIMAL_ZERO, DECIMAL_ONE
from repanier.models import Producer, Product


@receiver(pre_save, sender=Producer)
def producer_pre_save(sender, **kwargs):
    producer = kwargs["instance"]
    if producer.represent_this_buyinggroup:
        # The buying group may not be de activated
        producer.is_active = True
    if producer.email:
        producer.email = producer.email.lower()
    if producer.email2:
        producer.email2 = producer.email2.lower()
    if producer.email3:
        producer.email3 = producer.email3.lower()
    if producer.price_list_multiplier <= DECIMAL_ZERO:
        producer.price_list_multiplier = DECIMAL_ONE

    producer._price_fields_changed = True
    if producer.pk:
        # DB still holds old values at pre_save time.
        producer._price_fields_changed = (
            Producer.objects.filter(pk=producer.pk)
            .exclude(
                price_list_multiplier=producer.price_list_multiplier,
                producer_price_are_wo_vat=producer.producer_price_are_wo_vat,
            )
            .exists()
        )


@receiver(post_save, sender=Producer)
def producer_post_save(sender, **kwargs):
    producer = kwargs["instance"]
    if not getattr(producer, "_price_fields_changed", True):
        return
    for a_product in (
        Product.objects.filter(producer_id=producer.id)
        .select_related("producer")
        .iterator(chunk_size=200)
    ):
        a_product.save()
