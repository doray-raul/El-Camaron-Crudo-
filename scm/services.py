from django.contrib import messages
from django.db.models import F
from core.models import Producto
from .models import Proveedor, MovimientoInventario, SCMPedido, NotificacionStock


def verificar_stock(producto, request=None):
    """
    Evalúa el stock de un producto contra su stock mínimo.
    Si está bajo en stock:
      1. Genera una Notificación de Stock si no existe una activa.
      2. Si la estrategia es PUSH, genera automáticamente un pedido de reposición (si no hay uno en trámite).
      3. Si se proporciona request, emite una alerta con el sistema de mensajes de Django.
    """
    if producto.stock <= producto.stock_minimo:
        # Verificar si ya existe una notificación no atendida
        notif_existente = NotificacionStock.objects.filter(
            producto=producto,
            atendida=False
        ).first()

        es_nuevo = False
        if not notif_existente:
            es_nuevo = True
            es_agotado = (producto.stock == 0)
            nivel = NotificacionStock.Nivel.AGOTADO if es_agotado else NotificacionStock.Nivel.STOCK_BAJO
            titulo = f"¡AGOTADO! {producto.nombre}" if es_agotado else f"¡Stock bajo! {producto.nombre}"
            
            prov_str = f" al proveedor {producto.proveedor.nombre}" if producto.proveedor else ""
            mensaje = (
                f"El producto '{producto.nombre}' cuenta con {producto.stock} unidades "
                f"(stock mínimo: {producto.stock_minimo}). Se requiere pedir más suministro{prov_str}."
            )

            notif = NotificacionStock.objects.create(
                producto=producto,
                titulo=titulo,
                mensaje=mensaje,
                nivel=nivel,
                leida=False,
                atendida=False,
            )
        else:
            notif = notif_existente

        # Si la estrategia es PUSH, se genera pedido automáticamente si no hay uno pendiente o en proceso
        if producto.estrategia == 'PUSH':
            pedido_activo = SCMPedido.objects.filter(
                producto=producto,
                estado__in=[SCMPedido.EstadoPedido.PENDIENTE, SCMPedido.EstadoPedido.EN_PROCESO]
            ).first()

            if not pedido_activo:
                cant_sugerida = max((producto.stock_minimo * 2) - producto.stock, producto.stock_minimo * 2, 20)
                nuevo_pedido = SCMPedido.objects.create(
                    folio=SCMPedido.generar_siguiente_folio(),
                    producto=producto,
                    proveedor=producto.proveedor,
                    cantidad=cant_sugerida,
                    tipo=SCMPedido.TipoPedido.REPOSICION,
                    estado=SCMPedido.EstadoPedido.PENDIENTE,
                    notas=(
                        f"Pedido generado automáticamente por sistema SCM (Estrategia PUSH) "
                        f"al alcanzar umbral mínimo de stock ({producto.stock} <= {producto.stock_minimo})."
                    )
                )
                notif.pedido_generado = nuevo_pedido
                notif.nivel = NotificacionStock.Nivel.REPOSICION_AUTO
                notif.mensaje += f" [PUSH] Se generó automáticamente la orden de reposición {nuevo_pedido.folio} con {cant_sugerida} unidades."
                notif.save()

        if request and es_nuevo:
            messages.warning(
                request,
                f"⚠️ ALERTA DE STOCK: '{producto.nombre}' ha alcanzado nivel crítico ({producto.stock} disponibles vs {producto.stock_minimo} mínimo). ¡Pida más a su proveedor!"
            )

        return notif

    else:
        # El stock se normalizó: marcar notificaciones anteriores como atendidas
        NotificacionStock.objects.filter(producto=producto, atendida=False).update(atendida=True, leida=True)
        return None


def registrar_movimiento(producto, tipo, cantidad, motivo, usuario=None, fecha=None, notas='', request=None):
    """
    Registra una Entrada o Salida de inventario y ajusta el stock actual del producto.
    Posteriormente verifica el stock para disparar alertas o pedidos automáticos PUSH.
    """
    cantidad = int(cantidad)
    if tipo == MovimientoInventario.TipoMovimiento.ENTRADA:
        producto.stock += cantidad
    elif tipo == MovimientoInventario.TipoMovimiento.SALIDA:
        producto.stock = max(0, producto.stock - cantidad)

    producto.save()

    movimiento_kwargs = {
        'producto': producto,
        'tipo': tipo,
        'cantidad': cantidad,
        'motivo': motivo,
        'usuario': usuario,
        'notas': notas,
    }
    if fecha:
        movimiento_kwargs['fecha'] = fecha

    movimiento = MovimientoInventario.objects.create(**movimiento_kwargs)

    # Disparar validación de stock
    verificar_stock(producto, request=request)

    return movimiento


def surtir_pedido(pedido, usuario=None):
    """
    Marca un pedido como SURTIDO, registra la entrada en MovimientoInventario
    e incrementa el stock del producto.
    """
    if pedido.estado == SCMPedido.EstadoPedido.SURTIDO:
        return pedido

    pedido.estado = SCMPedido.EstadoPedido.SURTIDO
    pedido.save()

    # Registrar movimiento de entrada automático
    registrar_movimiento(
        producto=pedido.producto,
        tipo=MovimientoInventario.TipoMovimiento.ENTRADA,
        cantidad=pedido.cantidad,
        motivo='Reposición',
        usuario=usuario,
        notas=f'Entrada automática al surtir pedido {pedido.folio}'
    )

    # Marcar notificación asociada como atendida
    NotificacionStock.objects.filter(pedido_generado=pedido).update(atendida=True, leida=True)

    return pedido


def obtener_resumen_scm():
    """Calcula las métricas y estado global del módulo SCM."""
    productos = Producto.objects.all()
    total_productos = productos.count()
    total_proveedores = Proveedor.objects.count()
    
    pedidos_en_proceso = SCMPedido.objects.filter(
        estado__in=[SCMPedido.EstadoPedido.PENDIENTE, SCMPedido.EstadoPedido.EN_PROCESO]
    ).count()

    productos_stock_bajo = [p for p in productos if p.stock <= p.stock_minimo]
    total_stock_bajo = len(productos_stock_bajo)

    push_count = productos.filter(estrategia='PUSH').count()
    pull_count = productos.filter(estrategia='PULL').count()

    notificaciones_activas = NotificacionStock.objects.filter(atendida=False).order_by('-creado_en')

    return {
        'total_productos': total_productos,
        'total_proveedores': total_proveedores,
        'pedidos_en_proceso': pedidos_en_proceso,
        'total_stock_bajo': total_stock_bajo,
        'productos_stock_bajo': productos_stock_bajo,
        'push_count': push_count,
        'pull_count': pull_count,
        'notificaciones_activas': notificaciones_activas,
        'total_notificaciones': notificaciones_activas.count(),
    }
