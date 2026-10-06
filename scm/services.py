from django.contrib import messages
from core.models import Producto
from .models import MovimientoInventario, SCMPedido, NotificacionStock, Proveedor


def verificar_stock(producto, request=None):
    """
    Evalúa el stock de un producto contra su stock mínimo.
    - PUSH: Repone el stock AUTOMÁTICAMENTE: agrega unidades, registra movimiento
            de entrada y marca el pedido como SURTIDO. Notifica al usuario.
    - PULL: Solo genera una alerta/notificación para reposición manual.
    """
    if producto.stock <= producto.stock_minimo:
        es_agotado = (producto.stock == 0)

        # ── PUSH: Reposición automática completa ──────────────────────────────
        if producto.estrategia == 'PUSH':
            # Calcular cuánto agregar para llevar el stock a stock_minimo * 2
            cant_a_reponer = max(
                (producto.stock_minimo * 2) - producto.stock,
                producto.stock_minimo,
                10,
            )
            stock_antes = producto.stock

            # 1. Crear el pedido ya marcado como SURTIDO (registra la reposición)
            folio = SCMPedido.generar_siguiente_folio()
            pedido = SCMPedido.objects.create(
                folio=folio,
                producto=producto,
                proveedor=producto.proveedor,
                cantidad=cant_a_reponer,
                tipo=SCMPedido.TipoPedido.REPOSICION,
                estado=SCMPedido.EstadoPedido.SURTIDO,
                notas=(
                    f"Reposición PUSH automática ejecutada por el sistema SCM. "
                    f"Stock previo: {stock_antes} uds (mínimo: {producto.stock_minimo}). "
                    f"Se reabastecieron {cant_a_reponer} unidades."
                )
            )

            # 2. Incrementar el stock del producto directamente en BD
            #    (usamos update() para no volver a disparar la señal post_save)
            nuevo_stock = stock_antes + cant_a_reponer
            Producto.objects.filter(pk=producto.pk).update(stock=nuevo_stock)
            producto.stock = nuevo_stock  # sincronizar instancia en memoria

            # 3. Registrar el movimiento de entrada en el historial
            MovimientoInventario.objects.create(
                producto=producto,
                tipo=MovimientoInventario.TipoMovimiento.ENTRADA,
                cantidad=cant_a_reponer,
                motivo='Reposición',
                notas=(
                    f"Reposición automática PUSH – Folio {folio}. "
                    f"Stock: {stock_antes} → {nuevo_stock} uds."
                ),
            )

            # 4. Crear / actualizar la notificación
            notif, _ = NotificacionStock.objects.get_or_create(
                producto=producto,
                atendida=False,
                defaults={
                    'titulo': f"⚡ Reposición PUSH: {producto.nombre}",
                    'mensaje': '',
                    'nivel': NotificacionStock.Nivel.REPOSICION_AUTO,
                    'leida': False,
                }
            )
            notif.pedido_generado = pedido
            notif.nivel = NotificacionStock.Nivel.REPOSICION_AUTO
            notif.titulo = f"⚡ Reposición PUSH completada: {producto.nombre}"
            notif.mensaje = (
                f"Stock bajo detectado ({stock_antes} uds, mínimo: {producto.stock_minimo}). "
                f"PUSH automático ejecutó reposición {folio}: "
                f"se agregaron {cant_a_reponer} unidades. "
                f"Stock actual: {nuevo_stock} uds."
            )
            notif.leida = False
            notif.atendida = True  # La reposición ya fue ejecutada
            notif.save()

            if request:
                messages.success(
                    request,
                    f"⚡ PUSH AUTOMÁTICO: '{producto.nombre}' tenía {stock_antes} uds. "
                    f"Se reabastecieron {cant_a_reponer} uds (folio {folio}). "
                    f"Stock actual: {nuevo_stock} uds."
                )
            return notif

        # ── PULL: Solo alerta, reposición manual ──────────────────────────────
        elif producto.estrategia == 'PULL':
            prov_str = (
                f" Contactar a {producto.proveedor.nombre}."
                if producto.proveedor else ""
            )
            notif, creada = NotificacionStock.objects.get_or_create(
                producto=producto,
                atendida=False,
                defaults={
                    'titulo': f"⚠️ Stock bajo (PULL): {producto.nombre}",
                    'mensaje': '',
                    'nivel': NotificacionStock.Nivel.AGOTADO if es_agotado else NotificacionStock.Nivel.STOCK_BAJO,
                    'leida': False,
                }
            )
            notif.nivel = NotificacionStock.Nivel.AGOTADO if es_agotado else NotificacionStock.Nivel.STOCK_BAJO
            notif.titulo = f"⚠️ Stock {'agotado' if es_agotado else 'bajo'} (PULL): {producto.nombre}"
            notif.mensaje = (
                f"El producto '{producto.nombre}' tiene {producto.stock} uds "
                f"(mínimo: {producto.stock_minimo}). Requiere reposición manual.{prov_str}"
            )
            notif.save()

            if request and creada:
                messages.warning(
                    request,
                    f"⚠️ STOCK BAJO (PULL): '{producto.nombre}' tiene {producto.stock} uds "
                    f"(mínimo: {producto.stock_minimo}). Requiere pedido manual."
                )
            return notif

        return None

    else:
        # El stock está OK: marcar notificaciones anteriores PULL como atendidas
        # (las PUSH ya se marcan atendidas al ejecutar la reposición)
        NotificacionStock.objects.filter(
            producto=producto, atendida=False
        ).update(atendida=True, leida=True)
        return None


def registrar_movimiento(producto, tipo, cantidad, motivo, usuario=None, fecha=None, notas='', request=None):
    """
    Registra una Entrada o Salida de inventario y ajusta el stock actual del producto.
    Valida que no se pueda dar salida a más unidades de las disponibles.
    """
    cantidad = int(cantidad)
    if cantidad <= 0:
        raise ValueError("La cantidad debe ser mayor a 0.")

    if tipo == MovimientoInventario.TipoMovimiento.SALIDA:
        if cantidad > producto.stock:
            raise ValueError(
                f"No es posible pedir/dar salida a más de lo que hay. "
                f"Stock disponible de '{producto.nombre}': {producto.stock} unidades (solicitadas: {cantidad})."
            )
        producto.stock -= cantidad
    elif tipo == MovimientoInventario.TipoMovimiento.ENTRADA:
        producto.stock += cantidad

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

    # Verificar stock tras el movimiento (PUSH repone si bajó del mínimo)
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

    # Registrar movimiento de entrada
    registrar_movimiento(
        producto=pedido.producto,
        tipo=MovimientoInventario.TipoMovimiento.ENTRADA,
        cantidad=pedido.cantidad,
        motivo='Reposición',
        usuario=usuario,
        notas=f'Entrada al surtir pedido {pedido.folio}'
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
