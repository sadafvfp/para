from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver


from para_backend.apps.device.models import Device

ACTIONS = ["view", "edit"]


def device_codename(action, device):
    return f"{action}_{device}"


@receiver(post_save, sender=Device)
def create_device_permissions(sender, instance, **kwargs):
    ct = ContentType.objects.get_for_model(Device)
    for action in ACTIONS:
        Permission.objects.update_or_create(
            content_type=ct,
            codename=device_codename(action, str(instance)),
            defaults={"name": f"Can {action} {str(instance)}"},
        )


@receiver(post_delete, sender=Device)
def delete_device_permissions(sender, instance, **kwargs):
    Permission.objects.filter(
        content_type=ContentType.objects.get_for_model(Device),
        codename__in=[device_codename(a, str(instance)) for a in ACTIONS],
    ).delete()
