import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from crm.models import Cliente, DireccionCliente, MovimientoMonedero, TicketAtencion

from .models import (
    Carrito,
    CarritoDetalle,
    Categoria,
    Impuesto,
    Pago,
    Pedido,
    Producto,
    Promocion,
)
from .services import (
    calcular_totales_items,
    enviar_correo_bienvenida,
    obtener_carrito_activo,
    obtener_cliente_de_usuario,
    procesar_compra_transaccional,
    recargar_o_ajustar_monedero,
    registrar_ticket_atencion,
    responder_ticket_atencion,
    sincronizar_carrito_local_a_bd,
)


def _parse_json(request):
    if not request.body:
        return {}
    try:
        return json.loads(request.body.decode('utf-8'))
    except Exception:
        return None


def _wants_json(request):
    accept = request.headers.get('Accept', '')
    return (
        request.GET.get('format') == 'json'
        or 'application/json' in accept
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    )


def _serialize_producto(producto):
    promo, desc = producto.obtener_promocion_activa()
    return {
        'id': producto.id,
        'nombre': producto.nombre,
        'descripcion': producto.descripcion,
        'categoria': producto.categoria,
        'precio': float(producto.precio),
        'descuento': float(desc),
        'precio_final': float(max(Decimal('0.00'), producto.precio - desc)),
        'promocion': promo.nombre if promo else None,
        'stock_actual': producto.stock,
        'imagen_url': producto.imagen_url,
        'estado': producto.estado,
        'destacado': producto.destacado,
        'es_novedad': producto.es_novedad,
    }


def _serialize_carrito(carrito):
    detalles = list(carrito.detalles.select_related('producto').all())
    items_spec = [(d.producto, d.cantidad) for d in detalles if d.producto]
    totales = calcular_totales_items(items_spec) if items_spec else None

    lineas_json = []
    for d in detalles:
        promo, desc = d.producto.obtener_promocion_activa()
        precio_vigente = max(Decimal('0.00'), d.producto.precio - desc)
        lineas_json.append({
            'item_id': d.id,
            'producto_id': d.producto_id,
            'nombre': d.producto.nombre,
            'imagen_url': d.producto.imagen_url,
            'stock': d.producto.stock,
            'cantidad': d.cantidad,
            'precio_original': float(d.producto.precio),
            'descuento_unitario': float(desc),
            'precio_unitario': float(precio_vigente),
            'subtotal': float((precio_vigente * d.cantidad).quantize(Decimal('0.01'))),
            'promocion': promo.nombre if promo else None,
        })

    return {
        'carrito_id': carrito.id,
        'cliente_id': carrito.cliente_id,
        'estado': carrito.estado,
        'total_articulos': sum(d.cantidad for d in detalles),
        'items': lineas_json,
        'subtotal_bruto': float(totales['subtotal_bruto']) if totales else 0.0,
        'descuento_total': float(totales['descuento_total']) if totales else 0.0,
        'subtotal': float(totales['subtotal_neto']) if totales else 0.0,
        'impuesto_nombre': totales['impuesto_nombre'] if totales else 'IVA',
        'impuesto_porcentaje': float(totales['impuesto_porcentaje']) if totales else 0.0,
        'impuesto_monto': float(totales['impuesto_monto']) if totales else 0.0,
        'total': float(totales['total']) if totales else 0.0,
    }


def _usuario_puede_ver_cliente(request, cliente):
    if not request.user.is_authenticated:
        return False
    if request.user.is_staff:
        return True
    return cliente.usuario_id == request.user.id


# ── 4.1.1 Catálogo API ────────────────────────────────────────────────────────

@require_http_methods(['GET'])
def api_catalogo_list(request):
    productos = Producto.objects.filter(disponible=True)
    categoria = request.GET.get('categoria', '').strip()
    buscar = request.GET.get('buscar', '').strip() or request.GET.get('q', '').strip()
    orden = request.GET.get('orden', '').strip()

    if categoria and categoria.lower() != 'todas':
        productos = productos.filter(categoria__iexact=categoria)
    if buscar:
        productos = productos.filter(
            Q(nombre__icontains=buscar)
            | Q(descripcion__icontains=buscar)
            | Q(categoria__icontains=buscar)
        )

    if orden == 'precio_asc':
        productos = productos.order_by('precio', 'nombre')
    elif orden == 'precio_desc':
        productos = productos.order_by('-precio', 'nombre')
    elif orden == 'destacados':
        productos = productos.order_by('-destacado', '-id')
    elif orden == 'mas_vendidos':
        productos = productos.annotate(
            unidades_vendidas=Sum('detalles_pedido__cantidad')
        ).order_by('-unidades_vendidas', '-id')
    else:
        productos = productos.order_by('-id')

    categorias = list(
        Categoria.objects.filter(activa=True).order_by('nombre').values_list('nombre', flat=True)
    )
    return JsonResponse({
        'productos': [_serialize_producto(p) for p in productos],
        'categorias': categorias,
        'total': productos.count(),
    })


@require_http_methods(['GET'])
def api_catalogo_detalle(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)
    return JsonResponse(_serialize_producto(producto))


# ── 4.1.3 Carrito de compras API ──────────────────────────────────────────────

@csrf_exempt
@require_http_methods(['POST'])
def api_carrito_agregar(request):
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    cliente = None
    if data.get('cliente_id'):
        cliente = get_object_or_404(Cliente, id=data.get('cliente_id'))
        if not _usuario_puede_ver_cliente(request, cliente):
            return JsonResponse({'error': 'No autorizado para este carrito.'}, status=403)
    elif request.user.is_authenticated:
        cliente = obtener_cliente_de_usuario(request.user)
    else:
        return JsonResponse({'error': 'Debes iniciar sesión o indicar un cliente válido.'}, status=401)

    try:
        producto_id = int(data.get('producto_id') or data.get('id'))
        cantidad = int(data.get('cantidad', 1))
    except (TypeError, ValueError):
        return JsonResponse({'error': 'Datos de producto o cantidad inválidos.'}, status=400)

    if cantidad <= 0:
        return JsonResponse({'error': 'La cantidad debe ser mayor a 0.'}, status=400)

    producto = get_object_or_404(Producto, id=producto_id, disponible=True)
    if producto.stock <= 0:
        return JsonResponse({'error': f"'{producto.nombre}' está agotado."}, status=400)

    carrito = obtener_carrito_activo(cliente)
    detalle = CarritoDetalle.objects.filter(carrito=carrito, producto=producto).first()
    nueva_cantidad = cantidad + (detalle.cantidad if detalle else 0)
    if nueva_cantidad > producto.stock:
        return JsonResponse({
            'error': f"Stock insuficiente de '{producto.nombre}'. Disponible: {producto.stock}."
        }, status=400)

    precio_vigente = producto.precio_con_promocion
    if detalle:
        detalle.cantidad = nueva_cantidad
        detalle.precio_unitario = precio_vigente
        detalle.save(update_fields=['cantidad', 'precio_unitario'])
    else:
        CarritoDetalle.objects.create(
            carrito=carrito,
            producto=producto,
            cantidad=cantidad,
            precio_unitario=precio_vigente,
        )

    return JsonResponse({'success': True, 'carrito': _serialize_carrito(carrito)}, status=201)


@require_http_methods(['GET'])
def api_carrito_cliente(request, cliente_id):
    cliente = get_object_or_404(Cliente, id=cliente_id)
    if not _usuario_puede_ver_cliente(request, cliente):
        return JsonResponse({'error': 'No autorizado.'}, status=403)
    carrito = obtener_carrito_activo(cliente)
    return JsonResponse(_serialize_carrito(carrito))


@require_http_methods(['GET'])
def api_mi_carrito(request):
    if not request.user.is_authenticated:
        return JsonResponse({'authenticated': False, 'items': [], 'total_articulos': 0})
    cliente = obtener_cliente_de_usuario(request.user)
    carrito = obtener_carrito_activo(cliente)
    data = _serialize_carrito(carrito)
    data['authenticated'] = True
    data['saldo_monedero'] = float(cliente.saldo_monedero)
    return JsonResponse(data)


@csrf_exempt
@require_http_methods(['POST'])
def api_carrito_sincronizar(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'No autenticado.'}, status=401)
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)
    cliente = obtener_cliente_de_usuario(request.user)
    sincronizar_carrito_local_a_bd(cliente, data.get('items', []))
    carrito = obtener_carrito_activo(cliente)
    return JsonResponse({'success': True, 'carrito': _serialize_carrito(carrito)})


@csrf_exempt
@require_http_methods(['POST'])
def api_carrito_cotizar(request):
    """Devuelve desglose de subtotal, descuento por promociones, IVA y total."""
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)
    items_raw = data.get('items', [])
    items_spec = []
    for item in items_raw:
        try:
            prod_id = int(item.get('id') or item.get('producto_id'))
            cant = int(item.get('cantidad', 1))
        except (TypeError, ValueError):
            continue
        if cant <= 0:
            continue
        prod = Producto.objects.filter(id=prod_id, disponible=True).first()
        if prod:
            items_spec.append((prod, cant))

    if not items_spec:
        imp = Impuesto.obtener_activo()
        return JsonResponse({
            'subtotal_bruto': 0.0,
            'descuento_total': 0.0,
            'subtotal_neto': 0.0,
            'impuesto_nombre': imp.nombre if imp else 'IVA',
            'impuesto_porcentaje': float(imp.porcentaje) if imp else 0.0,
            'impuesto_monto': 0.0,
            'total': 0.0,
            'lineas': [],
        })

    totales = calcular_totales_items(items_spec)
    return JsonResponse({
        'subtotal_bruto': float(totales['subtotal_bruto']),
        'descuento_total': float(totales['descuento_total']),
        'subtotal_neto': float(totales['subtotal_neto']),
        'impuesto_nombre': totales['impuesto_nombre'],
        'impuesto_porcentaje': float(totales['impuesto_porcentaje']),
        'impuesto_monto': float(totales['impuesto_monto']),
        'total': float(totales['total']),
        'lineas': [
            {
                'producto_id': l['producto'].id,
                'nombre': l['producto'].nombre,
                'cantidad': l['cantidad'],
                'precio_original': float(l['precio_original']),
                'descuento_unitario': float(l['descuento_unitario']),
                'precio_final': float(l['precio_final']),
                'subtotal_neto': float(l['subtotal_neto']),
                'promocion': l['promocion'].nombre if l['promocion'] else None,
            }
            for l in totales['lineas']
        ],
    })


@csrf_exempt
@require_http_methods(['PUT', 'DELETE'])
def api_carrito_item(request, item_id):
    detalle = get_object_or_404(CarritoDetalle.objects.select_related('carrito', 'producto'), id=item_id)
    if not _usuario_puede_ver_cliente(request, detalle.carrito.cliente):
        return JsonResponse({'error': 'No autorizado.'}, status=403)

    carrito = detalle.carrito
    if request.method == 'DELETE':
        detalle.delete()
        return JsonResponse({'success': True, 'carrito': _serialize_carrito(carrito)})

    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)
    try:
        cantidad = int(data.get('cantidad', 1))
    except (TypeError, ValueError):
        return JsonResponse({'error': 'Cantidad inválida.'}, status=400)

    if cantidad <= 0:
        detalle.delete()
    else:
        if cantidad > detalle.producto.stock:
            return JsonResponse({
                'error': f"Stock insuficiente. Disponible: {detalle.producto.stock}."
            }, status=400)
        detalle.cantidad = cantidad
        detalle.precio_unitario = detalle.producto.precio_con_promocion
        detalle.save(update_fields=['cantidad', 'precio_unitario'])

    return JsonResponse({'success': True, 'carrito': _serialize_carrito(carrito)})


@csrf_exempt
@require_http_methods(['DELETE'])
def api_carrito_vaciar(request, cliente_id):
    cliente = get_object_or_404(Cliente, id=cliente_id)
    if not _usuario_puede_ver_cliente(request, cliente):
        return JsonResponse({'error': 'No autorizado.'}, status=403)
    carrito = obtener_carrito_activo(cliente)
    carrito.detalles.all().delete()
    return JsonResponse({'success': True, 'carrito': _serialize_carrito(carrito)})


# ── 4.1.2 Procesos de pago API ────────────────────────────────────────────────

@csrf_exempt
@require_http_methods(['POST'])
def api_pagos_procesar(request):
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'success': False, 'error': 'Formato JSON inválido.'}, status=400)

    items = data.get('items', [])
    cliente = None
    if not items and request.user.is_authenticated:
        cliente = obtener_cliente_de_usuario(request.user)
        carrito = obtener_carrito_activo(cliente)
        items = [{'id': d.producto_id, 'cantidad': d.cantidad} for d in carrito.detalles.all()]

    try:
        pedido, pago, orden_erp, cliente = procesar_compra_transaccional(
            items_raw=items,
            datos_cliente=data,
            metodo_pago=data.get('metodo_pago', 'TARJETA'),
            usuario=request.user if request.user.is_authenticated else None,
            cliente=cliente,
            referencia=data.get('referencia', ''),
        )
    except ValueError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)

    return JsonResponse({
        'success': True,
        'pedido_id': pedido.id,
        'folio': pedido.codigo_orden,
        'orden_erp_id': orden_erp.id,
        'pago_id': pago.id,
        'metodo_pago': pago.metodo_pago,
        'metodo_pago_display': pago.get_metodo_pago_display(),
        'subtotal': float(pedido.subtotal),
        'descuento': float(pedido.descuento),
        'impuesto_nombre': pedido.impuesto_nombre,
        'impuesto_porcentaje': float(pedido.impuesto_porcentaje),
        'impuesto_monto': float(pedido.impuesto_monto),
        'total': float(pedido.total),
        'saldo_monedero': float(cliente.saldo_monedero),
        'cliente': pedido.nombre_cliente,
        'correo': pedido.correo,
        'mensaje': f'¡Compra realizada con éxito! Orden {pedido.codigo_orden}',
    }, status=201)


@require_http_methods(['GET'])
def api_pago_detalle(request, pago_id):
    pago = get_object_or_404(Pago.objects.select_related('pedido', 'cliente'), id=pago_id)
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'No autenticado.'}, status=401)
    if not request.user.is_staff and (not pago.cliente or pago.cliente.usuario_id != request.user.id):
        return JsonResponse({'error': 'No autorizado.'}, status=403)

    return JsonResponse({
        'id': pago.id,
        'pedido_id': pago.pedido_id,
        'folio': pago.pedido.codigo_orden,
        'cliente_id': pago.cliente_id,
        'monto': float(pago.monto),
        'metodo_pago': pago.metodo_pago,
        'estado': pago.estado,
        'referencia': pago.referencia,
        'fecha': pago.fecha.isoformat(),
    })


# ── 4.1.4 Promociones API ─────────────────────────────────────────────────────

@csrf_exempt
@require_http_methods(['GET', 'POST'])
def api_promociones(request):
    if request.method == 'GET':
        qs = Promocion.objects.prefetch_related('productos').all()
        if request.GET.get('solo_vigentes') == '1':
            hoy = timezone.localdate()
            qs = qs.filter(estado='ACTIVA', fecha_inicio__lte=hoy, fecha_fin__gte=hoy)
        return JsonResponse({
            'promociones': [
                {
                    'id': p.id,
                    'nombre': p.nombre,
                    'descripcion': p.descripcion,
                    'tipo_descuento': p.tipo_descuento,
                    'valor': float(p.valor),
                    'fecha_inicio': p.fecha_inicio.isoformat(),
                    'fecha_fin': p.fecha_fin.isoformat(),
                    'estado': p.estado,
                    'aplica_todos': p.aplica_todos,
                    'vigente': p.esta_vigente(),
                    'productos_ids': list(p.productos.values_list('id', flat=True)),
                }
                for p in qs
            ]
        })

    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse({'error': 'Solo personal autorizado puede crear promociones.'}, status=403)

    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    try:
        valor = Decimal(str(data.get('valor', 0)))
        fecha_inicio = date.fromisoformat(data.get('fecha_inicio')) if data.get('fecha_inicio') else timezone.localdate()
        fecha_fin = date.fromisoformat(data.get('fecha_fin')) if data.get('fecha_fin') else timezone.localdate()
    except (ValueError, InvalidOperation, TypeError):
        return JsonResponse({'error': 'Valor o fechas inválidas.'}, status=400)

    promo = Promocion.objects.create(
        nombre=(data.get('nombre') or '').strip() or 'Promoción',
        descripcion=(data.get('descripcion') or '').strip(),
        tipo_descuento=data.get('tipo_descuento', 'PORCENTAJE'),
        valor=valor,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        estado=data.get('estado', 'ACTIVA'),
        aplica_todos=bool(data.get('aplica_todos', False)),
    )
    if data.get('productos_ids'):
        promo.productos.set(Producto.objects.filter(id__in=data['productos_ids']))

    return JsonResponse({'success': True, 'id': promo.id}, status=201)


@csrf_exempt
@require_http_methods(['PUT'])
def api_promocion_detalle(request, promo_id):
    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse({'error': 'No autorizado.'}, status=403)
    promo = get_object_or_404(Promocion, id=promo_id)
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    for campo in ('nombre', 'descripcion', 'tipo_descuento', 'estado'):
        if campo in data:
            setattr(promo, campo, data[campo])
    if 'valor' in data:
        promo.valor = Decimal(str(data['valor']))
    if 'fecha_inicio' in data:
        promo.fecha_inicio = date.fromisoformat(data['fecha_inicio'])
    if 'fecha_fin' in data:
        promo.fecha_fin = date.fromisoformat(data['fecha_fin'])
    if 'aplica_todos' in data:
        promo.aplica_todos = bool(data['aplica_todos'])
    promo.save()
    if 'productos_ids' in data:
        promo.productos.set(Producto.objects.filter(id__in=data['productos_ids']))

    return JsonResponse({'success': True, 'id': promo.id})


# ── 4.1.5 Impuestos API ───────────────────────────────────────────────────────

@csrf_exempt
@require_http_methods(['GET', 'POST'])
def api_impuestos(request):
    if request.method == 'GET':
        impuestos = Impuesto.objects.all()
        return JsonResponse({
            'impuestos': [
                {
                    'id': i.id,
                    'nombre': i.nombre,
                    'porcentaje': float(i.porcentaje),
                    'estado': i.estado,
                    'aplica_por_defecto': i.aplica_por_defecto,
                }
                for i in impuestos
            ]
        })

    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse({'error': 'Solo personal autorizado.'}, status=403)
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    try:
        porcentaje = Decimal(str(data.get('porcentaje', 16)))
    except (InvalidOperation, TypeError):
        return JsonResponse({'error': 'Porcentaje inválido.'}, status=400)

    aplica_def = bool(data.get('aplica_por_defecto', False))
    if aplica_def:
        Impuesto.objects.update(aplica_por_defecto=False)
    imp = Impuesto.objects.create(
        nombre=(data.get('nombre') or 'IVA').strip(),
        porcentaje=porcentaje,
        estado=data.get('estado', 'ACTIVO'),
        aplica_por_defecto=aplica_def,
    )
    return JsonResponse({'success': True, 'id': imp.id}, status=201)


@csrf_exempt
@require_http_methods(['PUT'])
def api_impuesto_detalle(request, impuesto_id):
    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse({'error': 'No autorizado.'}, status=403)
    imp = get_object_or_404(Impuesto, id=impuesto_id)
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    if 'nombre' in data:
        imp.nombre = data['nombre'].strip()
    if 'porcentaje' in data:
        imp.porcentaje = Decimal(str(data['porcentaje']))
    if 'estado' in data:
        imp.estado = data['estado']
    if data.get('aplica_por_defecto'):
        Impuesto.objects.exclude(id=imp.id).update(aplica_por_defecto=False)
        imp.aplica_por_defecto = True
    elif 'aplica_por_defecto' in data:
        imp.aplica_por_defecto = False
    imp.save()
    return JsonResponse({'success': True, 'id': imp.id})


# ── 4.1.6 Atención a clientes (Tickets) API ───────────────────────────────────

@csrf_exempt
@require_http_methods(['POST'])
def api_ticket_crear(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Debes iniciar sesión para enviar un ticket.'}, status=401)
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    asunto = (data.get('asunto') or '').strip()
    mensaje = (data.get('mensaje') or '').strip()
    if not asunto or not mensaje:
        return JsonResponse({'error': 'Asunto y mensaje son obligatorios.'}, status=400)

    cliente = obtener_cliente_de_usuario(request.user)
    pedido = None
    if data.get('pedido_id'):
        pedido = Pedido.objects.filter(id=data['pedido_id'], cliente=cliente).first()

    ticket = registrar_ticket_atencion(cliente, asunto, mensaje, pedido=pedido)
    return JsonResponse({
        'success': True,
        'id': ticket.id,
        'folio': ticket.folio,
        'estado': ticket.estado,
    }, status=201)


@require_http_methods(['GET'])
def api_tickets_lista(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'No autenticado.'}, status=401)

    qs = TicketAtencion.objects.select_related('cliente', 'pedido')
    if not request.user.is_staff:
        cliente = obtener_cliente_de_usuario(request.user)
        qs = qs.filter(cliente=cliente)

    return JsonResponse({
        'tickets': [
            {
                'id': t.id,
                'folio': t.folio,
                'cliente_id': t.cliente_id,
                'cliente': t.cliente.nombre,
                'asunto': t.asunto,
                'mensaje': t.mensaje,
                'estado': t.estado,
                'estado_display': t.get_estado_display(),
                'respuesta': t.respuesta,
                'fecha': t.fecha.isoformat(),
            }
            for t in qs
        ]
    })


@require_http_methods(['GET'])
def api_ticket_detalle(request, ticket_id):
    ticket = get_object_or_404(TicketAtencion.objects.select_related('cliente'), id=ticket_id)
    if not _usuario_puede_ver_cliente(request, ticket.cliente):
        return JsonResponse({'error': 'No autorizado.'}, status=403)
    return JsonResponse({
        'id': ticket.id,
        'folio': ticket.folio,
        'cliente_id': ticket.cliente_id,
        'cliente': ticket.cliente.nombre,
        'asunto': ticket.asunto,
        'mensaje': ticket.mensaje,
        'estado': ticket.estado,
        'estado_display': ticket.get_estado_display(),
        'respuesta': ticket.respuesta,
        'fecha': ticket.fecha.isoformat(),
    })


@csrf_exempt
@require_http_methods(['PUT'])
def api_ticket_responder(request, ticket_id):
    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse({'error': 'Solo personal autorizado puede responder tickets.'}, status=403)
    ticket = get_object_or_404(TicketAtencion, id=ticket_id)
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    respuesta = (data.get('respuesta') or '').strip()
    estado = data.get('estado', 'RESPONDIDO')
    responder_ticket_atencion(ticket, respuesta, estado=estado, usuario=request.user)
    return JsonResponse({'success': True, 'folio': ticket.folio, 'estado': ticket.estado})


# ── 4.3 Autenticación y Perfil API ────────────────────────────────────────────

@csrf_exempt
@require_http_methods(['POST'])
def api_auth_registro(request):
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    nombre = (data.get('nombre') or '').strip()
    correo = (data.get('correo') or data.get('email') or '').strip().lower()
    password = data.get('contraseña') or data.get('password') or ''
    telefono = (data.get('telefono') or '').strip()
    direccion = (data.get('direccion') or '').strip()

    if not nombre or not correo or not password:
        return JsonResponse({'error': 'Nombre, correo y contraseña son obligatorios.'}, status=400)
    if len(password) < 6:
        return JsonResponse({'error': 'La contraseña debe tener al menos 6 caracteres.'}, status=400)
    if User.objects.filter(Q(email__iexact=correo) | Q(username__iexact=correo)).exists():
        return JsonResponse({'error': 'Ya existe una cuenta registrada con ese correo.'}, status=400)

    partes = nombre.split(maxsplit=1)
    user = User.objects.create_user(
        username=correo,
        email=correo,
        password=password,
        first_name=partes[0],
        last_name=partes[1] if len(partes) > 1 else '',
    )
    cliente = Cliente.objects.create(
        usuario=user,
        nombre=nombre,
        correo=correo,
        telefono=telefono,
        direccion=direccion,
        etapa_crm='PROSPECTO',
        estado='ACTIVO',
    )
    if direccion:
        DireccionCliente.objects.create(
            cliente=cliente,
            alias='Principal',
            direccion=direccion,
            es_principal=True,
        )

    enviar_correo_bienvenida(user, nombre=nombre)
    login(request, user)
    return JsonResponse({
        'success': True,
        'usuario_id': user.id,
        'cliente_id': cliente.id,
        'nombre': cliente.nombre,
        'correo': cliente.correo,
    }, status=201)


@csrf_exempt
@require_http_methods(['POST'])
def api_auth_login(request):
    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    identificador = (data.get('correo') or data.get('username') or '').strip()
    password = data.get('contraseña') or data.get('password') or ''

    usuario = authenticate(request, username=identificador, password=password)
    if usuario is None:
        cand = User.objects.filter(Q(username__iexact=identificador) | Q(email__iexact=identificador)).first()
        if cand:
            usuario = authenticate(request, username=cand.username, password=password)

    if usuario is None:
        return JsonResponse({'error': 'Credenciales inválidas.'}, status=401)

    login(request, usuario)
    if data.get('remember_me') or data.get('recordar'):
        request.session.set_expiry(60 * 60 * 24 * 30)
    else:
        request.session.set_expiry(0)
    cliente = obtener_cliente_de_usuario(usuario)
    return JsonResponse({
        'success': True,
        'usuario_id': usuario.id,
        'cliente_id': cliente.id,
        'nombre': cliente.nombre,
        'correo': cliente.correo,
        'saldo_monedero': float(cliente.saldo_monedero),
    })


@csrf_exempt
@require_http_methods(['POST'])
def api_auth_logout(request):
    logout(request)
    return JsonResponse({'success': True, 'mensaje': 'Sesión cerrada correctamente.'})


@csrf_exempt
@require_http_methods(['GET', 'PUT'])
def api_auth_perfil(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'No autenticado.'}, status=401)

    cliente = obtener_cliente_de_usuario(request.user)
    if request.method == 'GET':
        return JsonResponse({
            'usuario_id': request.user.id,
            'cliente_id': cliente.id,
            'nombre': cliente.nombre,
            'correo': cliente.correo,
            'telefono': cliente.telefono,
            'direccion': cliente.direccion,
            'saldo_monedero': float(cliente.saldo_monedero),
            'fecha_registro': cliente.fecha_registro.isoformat(),
            'estado': cliente.estado,
        })

    data = _parse_json(request)
    if data is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)

    nuevo_correo = (data.get('correo') or '').strip().lower()
    if nuevo_correo and nuevo_correo != (request.user.email or '').lower():
        if User.objects.exclude(id=request.user.id).filter(Q(email__iexact=nuevo_correo) | Q(username__iexact=nuevo_correo)).exists():
            return JsonResponse({'error': 'Ese correo ya está en uso.'}, status=400)
        request.user.email = nuevo_correo
        cliente.correo = nuevo_correo

    if 'nombre' in data and data['nombre'].strip():
        cliente.nombre = data['nombre'].strip()
        partes = cliente.nombre.split(maxsplit=1)
        request.user.first_name = partes[0]
        request.user.last_name = partes[1] if len(partes) > 1 else ''
    if 'telefono' in data:
        cliente.telefono = data['telefono'].strip()
    if 'direccion' in data:
        cliente.direccion = data['direccion'].strip()

    request.user.save()
    cliente.save()
    return JsonResponse({'success': True, 'nombre': cliente.nombre, 'correo': cliente.correo})
