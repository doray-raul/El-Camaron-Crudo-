from decimal import Decimal
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction

from crm.models import Cliente, Interaccion, MovimientoMonedero, TicketAtencion
from erp.models import DetalleOrdenCliente, OrdenCliente
from scm.models import MovimientoInventario
from scm.services import registrar_movimiento

from .models import Carrito, CarritoDetalle, DetallePedido, Impuesto, Pago, Pedido, Producto


def obtener_cliente_de_usuario(user):
    """Obtiene o crea el perfil CRM del usuario autenticado."""
    if not user or not user.is_authenticated:
        return None
    cliente, created = Cliente.objects.get_or_create(
        usuario=user,
        defaults={
            'nombre': user.get_full_name() or user.username,
            'correo': user.email,
            'estado': 'ACTIVO' if user.is_active else 'INACTIVO',
        },
    )
    if not created and user.email and not cliente.correo:
        cliente.correo = user.email
        cliente.save(update_fields=['correo'])
    return cliente


def obtener_carrito_activo(cliente):
    """Devuelve el carrito ACTIVO del cliente o crea uno nuevo."""
    carrito = Carrito.objects.filter(cliente=cliente, estado='ACTIVO').first()
    if not carrito:
        carrito = Carrito.objects.create(cliente=cliente, estado='ACTIVO')
    return carrito


def sincronizar_carrito_local_a_bd(cliente, items_locales):
    """Fusiona items provenientes de localStorage/sesión dentro del Carrito persistente."""
    if not cliente or not items_locales:
        return
    carrito = obtener_carrito_activo(cliente)
    for item in items_locales:
        try:
            prod_id = int(item.get('id'))
            cantidad = int(item.get('cantidad', 1))
        except (TypeError, ValueError):
            continue
        if cantidad <= 0:
            continue
        producto = Producto.objects.filter(id=prod_id, disponible=True).first()
        if not producto or producto.stock <= 0:
            continue
        precio_vigente = producto.precio_con_promocion
        detalle, creado = CarritoDetalle.objects.get_or_create(
            carrito=carrito,
            producto=producto,
            defaults={'cantidad': min(cantidad, producto.stock), 'precio_unitario': precio_vigente},
        )
        if not creado:
            nueva_cant = min(producto.stock, max(detalle.cantidad, cantidad))
            detalle.cantidad = nueva_cant
            detalle.precio_unitario = precio_vigente
            detalle.save(update_fields=['cantidad', 'precio_unitario'])


def calcular_totales_items(items_spec):
    """
    Calcula desglose comercial (subtotal bruto, descuento por promociones,
    subtotal neto, impuesto activo y total final) para una lista de (Producto, cantidad).
    """
    subtotal_bruto = Decimal('0.00')
    descuento_total = Decimal('0.00')
    lineas = []

    for producto, cantidad in items_spec:
        cantidad = int(cantidad)
        promo, desc_unit = producto.obtener_promocion_activa()
        precio_orig = Decimal(producto.precio)
        precio_final = max(Decimal('0.00'), (precio_orig - desc_unit).quantize(Decimal('0.01')))

        linea_bruta = (precio_orig * cantidad).quantize(Decimal('0.01'))
        linea_desc = (desc_unit * cantidad).quantize(Decimal('0.01'))
        linea_neta = (precio_final * cantidad).quantize(Decimal('0.01'))

        subtotal_bruto += linea_bruta
        descuento_total += linea_desc
        lineas.append({
            'producto': producto,
            'cantidad': cantidad,
            'precio_original': precio_orig,
            'descuento_unitario': desc_unit,
            'precio_final': precio_final,
            'promocion': promo,
            'subtotal_bruto': linea_bruta,
            'descuento_total': linea_desc,
            'subtotal_neto': linea_neta,
        })

    subtotal_neto = max(Decimal('0.00'), (subtotal_bruto - descuento_total).quantize(Decimal('0.01')))
    impuesto = Impuesto.obtener_activo()
    impuesto_nombre = impuesto.nombre if impuesto else 'IVA'
    impuesto_porcentaje = Decimal(impuesto.porcentaje) if impuesto else Decimal('0.00')
    impuesto_monto = ((subtotal_neto * impuesto_porcentaje) / Decimal('100')).quantize(Decimal('0.01'))
    total = (subtotal_neto + impuesto_monto).quantize(Decimal('0.01'))

    return {
        'lineas': lineas,
        'subtotal_bruto': subtotal_bruto,
        'descuento_total': descuento_total,
        'subtotal_neto': subtotal_neto,
        'impuesto_nombre': impuesto_nombre,
        'impuesto_porcentaje': impuesto_porcentaje,
        'impuesto_monto': impuesto_monto,
        'total': total,
    }


@transaction.atomic
def procesar_compra_transaccional(
    items_raw,
    datos_cliente,
    metodo_pago='TARJETA',
    usuario=None,
    cliente=None,
    referencia='',
):
    """
    Ejecuta de forma atómica el flujo completo de compra:
    1. Valida stock disponible con bloqueo de fila.
    2. Calcula promociones + impuesto configurado + total.
    3. Valida y descuenta saldo si metodo_pago == 'MONEDERO'.
    4. Genera OrdenCliente + DetalleOrdenCliente (ERP).
    5. Genera Pedido + DetallePedido + Pago (Tienda).
    6. Registra SALIDA en SCM y actualiza inventario/alertas PUSH-PULL.
    7. Actualiza etapa CRM, interacción y convierte el carrito activo.
    """
    if not items_raw:
        raise ValueError('El carrito no contiene productos.')

    metodo_pago = (metodo_pago or 'TARJETA').upper().strip()
    metodos_validos = {m[0] for m in Pago.METODOS}
    if metodo_pago not in metodos_validos:
        raise ValueError('Método de pago no válido.')

    items_spec = []
    cantidades_por_id = {}
    for item in items_raw:
        try:
            prod_id = int(item.get('id') or item.get('producto_id'))
            cant = int(item.get('cantidad', 1))
        except (TypeError, ValueError):
            continue
        if cant <= 0:
            continue
        cantidades_por_id[prod_id] = cantidades_por_id.get(prod_id, 0) + cant

    if not cantidades_por_id:
        raise ValueError('No se recibieron productos válidos para el pedido.')

    productos_bloqueados = {
        p.id: p
        for p in Producto.objects.select_for_update().filter(id__in=cantidades_por_id.keys())
    }
    for prod_id, cant in cantidades_por_id.items():
        prod = productos_bloqueados.get(prod_id)
        if not prod or not prod.disponible:
            raise ValueError(f'El producto #{prod_id} no está disponible.')
        if prod.stock <= 0:
            raise ValueError(f"El producto '{prod.nombre}' se encuentra agotado actualmente.")
        if cant > prod.stock:
            raise ValueError(
                f"Stock insuficiente para '{prod.nombre}'. Disponible: {prod.stock}, solicitado: {cant}."
            )
        items_spec.append((prod, cant))

    totales = calcular_totales_items(items_spec)
    total = totales['total']

    nombre = (datos_cliente.get('nombre') or '').strip()
    email = (datos_cliente.get('email') or datos_cliente.get('correo') or '').strip()
    telefono = (datos_cliente.get('telefono') or '').strip()
    direccion = (datos_cliente.get('direccion') or '').strip()

    if not cliente and usuario and usuario.is_authenticated:
        cliente = obtener_cliente_de_usuario(usuario)
    if not cliente and email:
        cliente = Cliente.objects.filter(correo__iexact=email).first()
    if not cliente:
        cliente = Cliente.objects.create(
            nombre=nombre or 'Cliente Web',
            correo=email,
            telefono=telefono,
            direccion=direccion,
            etapa_crm='ACTIVO',
            estado='ACTIVO',
        )

    cliente_locked = Cliente.objects.select_for_update().get(pk=cliente.pk)
    if direccion and not cliente_locked.direccion:
        cliente_locked.direccion = direccion
    if telefono and not cliente_locked.telefono:
        cliente_locked.telefono = telefono

    saldo_anterior = cliente_locked.saldo_monedero
    saldo_posterior = saldo_anterior
    if metodo_pago == 'MONEDERO':
        if not usuario or not usuario.is_authenticated:
            raise ValueError('Debes iniciar sesión para pagar con tu Monedero.')
        if saldo_anterior < total:
            raise ValueError(
                f'Saldo insuficiente en Monedero. Disponible: ${saldo_anterior:.2f}, total a pagar: ${total:.2f}.'
            )
        saldo_posterior = (saldo_anterior - total).quantize(Decimal('0.01'))
        cliente_locked.saldo_monedero = saldo_posterior

    # 1) Orden ERP
    orden_erp = OrdenCliente.objects.create(
        cliente=cliente_locked,
        estado='COMPLETADA',
        total=total,
        notas=f'Compra en línea ({dict(Pago.METODOS).get(metodo_pago, metodo_pago)})',
    )
    for linea in totales['lineas']:
        DetalleOrdenCliente.objects.create(
            orden=orden_erp,
            producto=linea['producto'],
            cantidad=linea['cantidad'],
            precio_unitario=linea['precio_final'],
        )

    # 2) Pedido tienda
    pedido = Pedido.objects.create(
        usuario=usuario if (usuario and usuario.is_authenticated) else None,
        cliente=cliente_locked,
        orden_erp=orden_erp,
        folio=orden_erp.folio,
        nombre_cliente=nombre or cliente_locked.nombre,
        correo=email or cliente_locked.correo or 'cliente@ejemplo.com',
        telefono=telefono or cliente_locked.telefono,
        direccion=direccion or cliente_locked.direccion,
        subtotal=totales['subtotal_bruto'],
        descuento=totales['descuento_total'],
        impuesto_nombre=totales['impuesto_nombre'],
        impuesto_porcentaje=totales['impuesto_porcentaje'],
        impuesto_monto=totales['impuesto_monto'],
        costo_envio=Decimal('0.00'),
        total=total,
        estado=Pedido.Estado.PAGADO,
    )

    nombres_resumen = []
    for linea in totales['lineas']:
        prod = linea['producto']
        cant = linea['cantidad']
        DetallePedido.objects.create(
            pedido=pedido,
            producto=prod,
            nombre_producto=prod.nombre,
            precio_unitario=linea['precio_final'],
            descuento_unitario=linea['descuento_unitario'],
            cantidad=cant,
        )
        nombres_resumen.append(f'{cant}x {prod.nombre}')

        # 3) Movimiento de salida SCM + alertas de stock
        registrar_movimiento(
            producto=prod,
            tipo=MovimientoInventario.TipoMovimiento.SALIDA,
            cantidad=cant,
            motivo=f'Venta – {orden_erp.folio}',
            usuario=usuario if (usuario and usuario.is_authenticated and usuario.is_staff) else None,
            notas=f'Venta web {orden_erp.folio} / Pedido #{pedido.id}',
        )

    # 4) Pago
    pago = Pago.objects.create(
        pedido=pedido,
        cliente=cliente_locked,
        monto=total,
        metodo_pago=metodo_pago,
        estado='PAGADO',
        referencia=referencia or f'{metodo_pago}-{orden_erp.folio}',
    )

    # 5) Movimiento de monedero si aplica
    if metodo_pago == 'MONEDERO':
        MovimientoMonedero.objects.create(
            cliente=cliente_locked,
            tipo='COMPRA',
            metodo_pago='MONEDERO',
            concepto=f'Compra ({orden_erp.folio})',
            monto=-total,
            saldo_anterior=saldo_anterior,
            saldo_posterior=saldo_posterior,
            pedido=pedido,
            notas=f'Pago de orden {orden_erp.folio}',
        )

    # 6) Actualizar CRM (etapa + interacción)
    if cliente_locked.etapa_crm == 'PROSPECTO':
        cliente_locked.etapa_crm = 'ACTIVO'
    elif cliente_locked.etapa_crm == 'ACTIVO':
        cliente_locked.etapa_crm = 'FRECUENTE'
    cliente_locked.save()

    Interaccion.objects.create(
        cliente=cliente_locked,
        usuario=usuario if (usuario and usuario.is_authenticated and usuario.is_staff) else None,
        tipo='CORREO',
        descripcion=(
            f'Compra web {orden_erp.folio} por ${total:.2f} '
            f'({pago.get_metodo_pago_display()}). Artículos: {", ".join(nombres_resumen)}.'
        ),
    )

    # 7) Convertir carrito activo en BD si existe
    carrito_activo = Carrito.objects.filter(cliente=cliente_locked, estado='ACTIVO').first()
    if carrito_activo:
        carrito_activo.estado = 'CONVERTIDO'
        carrito_activo.save(update_fields=['estado', 'actualizado_en'])

    # 8) Enviar comprobante por correo electrónico al cliente
    enviar_comprobante_compra(pedido, pago)

    return pedido, pago, orden_erp, cliente_locked


def enviar_comprobante_compra(pedido, pago):
    """Envía el comprobante de la orden al correo registrado en el checkout."""
    if not pedido.correo or pedido.correo == 'cliente@ejemplo.com':
        return False

    lineas_texto = [
        f'- {d.cantidad}x {d.nombre_producto}: ${d.subtotal:.2f}'
        for d in pedido.detalles.all()
    ]
    cuerpo = (
        f'Hola {pedido.nombre_cliente},\n\n'
        f'¡Gracias por tu compra en El Camarón Crudo!\n\n'
        f'Orden: {pedido.codigo_orden}\n'
        f'Método de pago: {pago.get_metodo_pago_display()}\n'
        f'Dirección de entrega: {pedido.direccion or "No especificada"}\n\n'
        f'Productos:\n' + '\n'.join(lineas_texto) + '\n\n'
        f'Subtotal: ${pedido.subtotal:.2f}\n'
        f'Descuento: -${pedido.descuento:.2f}\n'
        f'{pedido.impuesto_nombre} ({pedido.impuesto_porcentaje:.0f}%): ${pedido.impuesto_monto:.2f}\n'
        f'Total pagado: ${pedido.total:.2f}\n\n'
        f'Saludos,\nEl Camarón Crudo'
    )
    try:
        send_mail(
            subject=f'Comprobante de compra {pedido.codigo_orden} | El Camarón Crudo',
            message=cuerpo,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[pedido.correo],
            fail_silently=False,
        )
        return True
    except Exception as exc:
        logging.getLogger(__name__).warning('No se pudo enviar el correo a %s: %s', pedido.correo, exc)
        return False


def enviar_correo_bienvenida(usuario, nombre=None):
    """Envía un correo electrónico de bienvenida al usuario recién registrado."""
    correo = (getattr(usuario, 'email', '') or '').strip()
    if not correo:
        return False

    nombre_mostrar = (nombre or usuario.get_full_name() or usuario.username or 'Cliente').strip()
    cuerpo = (
        f'Hola {nombre_mostrar},\n\n'
        f'¡Bienvenido a El Camarón Crudo!\n\n'
        f'Te notificamos que tu cuenta ha sido registrada exitosamente en nuestra página '
        f'con el correo {correo}.\n'
        f'Ya puedes iniciar sesión para explorar nuestro catálogo, realizar pedidos y '
        f'consultar tu monedero.\n\n'
        f'Saludos,\nEl Camarón Crudo'
    )
    try:
        send_mail(
            subject='¡Bienvenido a El Camarón Crudo!',
            message=cuerpo,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[correo],
            fail_silently=False,
        )
        return True
    except Exception as exc:
        logging.getLogger(__name__).warning('No se pudo enviar el correo de bienvenida a %s: %s', correo, exc)
        return False


@transaction.atomic
def recargar_o_ajustar_monedero(
    cliente,
    monto,
    tipo='RECARGA',
    metodo_pago='TARJETA',
    concepto=None,
    usuario_admin=None,
    notas='',
):
    """Aplica una recarga o ajuste transaccional al saldo del monedero del cliente."""
    monto = Decimal(monto).quantize(Decimal('0.01'))
    if monto <= 0:
        raise ValueError('El monto debe ser mayor a $0.00.')

    cliente_locked = Cliente.objects.select_for_update().get(pk=cliente.pk)
    saldo_anterior = cliente_locked.saldo_monedero

    if tipo == 'AJUSTE_NEG':
        if saldo_anterior < monto:
            raise ValueError(
                f'No se puede descontar ${monto:.2f} porque el saldo actual es ${saldo_anterior:.2f}.'
            )
        delta = -monto
        saldo_posterior = (saldo_anterior - monto).quantize(Decimal('0.01'))
    else:
        delta = monto
        saldo_posterior = (saldo_anterior + monto).quantize(Decimal('0.01'))

    cliente_locked.saldo_monedero = saldo_posterior
    cliente_locked.save(update_fields=['saldo_monedero'])

    mov = MovimientoMonedero.objects.create(
        cliente=cliente_locked,
        tipo=tipo,
        metodo_pago=metodo_pago,
        concepto=concepto or ('Recarga de saldo' if tipo == 'RECARGA' else 'Ajuste de monedero'),
        monto=delta,
        saldo_anterior=saldo_anterior,
        saldo_posterior=saldo_posterior,
        usuario_admin=usuario_admin,
        notas=notas,
    )
    return mov, cliente_locked


def registrar_ticket_atencion(cliente, asunto, mensaje, pedido=None):
    """Crea un TicketAtencion y registra la interacción correspondiente en CRM."""
    ticket = TicketAtencion.objects.create(
        cliente=cliente,
        pedido=pedido,
        asunto=asunto.strip(),
        mensaje=mensaje.strip(),
        estado='ABIERTO',
    )
    Interaccion.objects.create(
        cliente=cliente,
        tipo='CORREO',
        descripcion=f'Ticket {ticket.folio} abierto por cliente: {ticket.asunto}.',
    )
    return ticket


def responder_ticket_atencion(ticket, respuesta, estado='RESPONDIDO', usuario=None):
    """Actualiza respuesta/estado del ticket y registra seguimiento en CRM."""
    ticket.respuesta = respuesta.strip()
    if estado in dict(TicketAtencion.ESTADOS):
        ticket.estado = estado
    elif ticket.respuesta:
        ticket.estado = 'RESPONDIDO'
    if usuario and usuario.is_authenticated:
        ticket.respondido_por = usuario
    ticket.save()

    Interaccion.objects.create(
        cliente=ticket.cliente,
        usuario=usuario if (usuario and usuario.is_authenticated) else None,
        tipo='CORREO',
        descripcion=f'Seguimiento Ticket {ticket.folio} [{ticket.get_estado_display()}]: {ticket.respuesta[:140]}',
    )
    return ticket
