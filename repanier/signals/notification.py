from django.db.models.signals import post_save
from django.dispatch import receiver
from django.conf import settings

from repanier.const import EMPTY_STRING
from repanier.models.notification import Notification


@receiver(post_save, sender=Notification)
def configuration_post_save(sender, **kwargs):

    notification = kwargs["instance"]
    if notification.id is not None:
        settings.REPANIER_SETTINGS_NOTIFICATION = notification
    else:
        settings.REPANIER_SETTINGS_NOTIFICATION = EMPTY_STRING
