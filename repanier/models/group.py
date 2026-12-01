from django.db import models
from django.utils.translation import gettext_lazy as _

from repanier.models.customer import Customer


class GroupManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_group=True)


class Group(Customer):
    objects = GroupManager()

    def __str__(self):
        return "[{}]".format(self.short_basket_name)

    class Meta:
        proxy = True
        verbose_name = _("Group")
        verbose_name_plural = _("Groups")
