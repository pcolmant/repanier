from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from repanier.const import DECIMAL_ZERO
from repanier.models import Staff


@receiver(pre_save, sender=Staff)
def staff_pre_save(sender, **kwargs):
    staff = kwargs["instance"]
    staff.login_attempt_counter = DECIMAL_ZERO


@receiver(post_save, sender=Staff)
def staff_post_save(sender, **kwargs):
    # A role change must take effect immediately, not at the next login:
    # resync the auth groups of the responsible user from the new flags.
    staff = kwargs["instance"]
    from repanier.auth_backend import RepanierAuthBackend
    from repanier.models import Customer

    customer = (
        Customer.objects.filter(pk=staff.customer_responsible_id)
        .select_related("user", "as_staff")
        .first()
    )
    if customer is not None and customer.user_id and customer.user.is_staff:
        RepanierAuthBackend.sync_user_groups(customer.user, customer.as_staff)


# @receiver(post_delete, sender=Staff)
# def staff_post_delete(sender, **kwargs):
#     staff = kwargs["instance"]
#     user = staff.user
#     user.delete()
