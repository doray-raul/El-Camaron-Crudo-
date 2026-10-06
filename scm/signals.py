from django.db.models.signals import post_save
from django.dispatch import receiver
from core.models import Producto
from .services import verificar_stock


@receiver(post_save, sender=Producto)
def auto_verificar_stock_on_save(sender, instance, raw=False, **kwargs):
    """
    Cada vez que un producto es guardado o actualizado (en admin, SCM, altas o ventas),
    se evalúa automáticamente el stock para disparar alertas y pedidos automáticos PUSH.
    """
    if raw:
        return
    try:
        verificar_stock(instance)
    except Exception:
        pass
