from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from repanier.const import EMPTY_STRING
from repanier.models.customer import Customer
from repanier.models.group import Group
from repanier.signals.customer import customer_pre_save, customer_post_delete


@receiver(pre_save, sender=Group)
def group_pre_save(sender, **kwargs):
    customer_pre_save(sender, **kwargs)
    group = kwargs["instance"]
    group.is_group = True
    group.may_order = False
    group.delivery_point = None


@receiver(post_save, sender=Customer)
@receiver(post_save, sender=Group)
def group_post_save(sender, **kwargs):
    # Same behaviour as the group admin (GroupWithUserDataAdmin.save_model):
    # every group carries a delivery point, created on first save and kept
    # in sync (short name, active flag) - also for groups created in code,
    # outside the admin (e.g. the passport mirror groups).
    group = kwargs["instance"]
    if not group.is_group or not group.pk:
        return
    from repanier.models import LUT_DeliveryPoint

    delivery_point = LUT_DeliveryPoint.objects.filter(group_id=group.pk).first()
    if delivery_point is None:
        delivery_point = LUT_DeliveryPoint(group_id=group.pk)
    delivery_point.short_name_v2 = (group.short_basket_name or EMPTY_STRING)[:50]
    delivery_point.is_active = group.is_active
    delivery_point.save()


@receiver(post_delete, sender=Group)
def group_post_delete(sender, **kwargs):
    customer_post_delete(sender, **kwargs)
