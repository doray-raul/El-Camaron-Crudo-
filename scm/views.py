from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Sum, Count, F
from django.utils import timezone
from django.http import JsonResponse

from core.models import Producto
from .models import Proveedor, MovimientoInventario, SCMPedido, NotificacionStock
from .forms import (
    ProductoForm,
    ProveedorForm,
    MovimientoForm,
    SCMPedidoForm,
    EstrategiaForm,
)
from .services import (
    verificar_stock,
    registrar_movimiento,
    surtir_pedido,
    obtener_resumen_scm,
)


def get_scm_context(extra_context=None):
    """Contexto base para inyectar datos globales en las plantillas de SCM."""
    ctx = {
        'notificaciones_pendientes_count': NotificacionStock.objects.filter(atendida=False).count(),
        'notificaciones_pendientes': NotificacionStock.objects.filter(atendida=False).order_by('-creado_en')[:5],
        'now': timezone.now(),
    }
    if extra_context:
        ctx.update(extra_context)
    return ctx


# ==========================================
# 1. INICIO / MENÚ SCM
# ==========================================
@login_required(login_url='/crm/login/')
def inicio_view(request):
    # Asegurar que los productos tengan alertas de stock calculadas
    for prod in Producto.objects.all():
        verificar_stock(prod)

    resumen = obtener_resumen_scm()
    context = get_scm_context({
        'resumen': resumen,
        'ultimos_movimientos': MovimientoInventario.objects.select_related('producto', 'usuario')[:6],
        'pedidos_recientes': SCMPedido.objects.select_related('producto', 'proveedor')[:5],
    })
    return render(request, 'scm/inicio.html', context)


# ==========================================
# 2 & 3. PRODUCTOS (LISTADO Y FORMULARIO)
# ==========================================
@login_required(login_url='/crm/login/')
def productos_view(request):
    query = request.GET.get('q', '').strip()
    categoria_filtro = request.GET.get('categoria', '').strip()

    productos = Producto.objects.select_related('proveedor').all()

    if query:
        productos = productos.filter(
            Q(nombre__icontains=query) | Q(descripcion__icontains=query) | Q(categoria__icontains=query)
        )
    if categoria_filtro:
        productos = productos.filter(categoria=categoria_filtro)

    categorias = Producto.objects.values_list('categoria', flat=True).distinct()

    context = get_scm_context({
        'productos': productos,
        'categorias': categorias,
        'query': query,
        'categoria_filtro': categoria_filtro,
        'form': ProductoForm(),
    })
    return render(request, 'scm/productos.html', context)


@login_required(login_url='/crm/login/')
def api_productos_view(request):
    productos = Producto.objects.select_related('proveedor').all()
    datos = []
    for producto in productos:
        datos.append({
            'id': producto.id,
            'nombre': producto.nombre,
            'descripcion': producto.descripcion,
            'categoria': producto.categoria,
            'proveedor': producto.proveedor.nombre if producto.proveedor else None,
            'stock': producto.stock,
            'stock_minimo': producto.stock_minimo,
            'estrategia': producto.estrategia,
            'precio': float(producto.precio),
            'imagen_url': producto.imagen_url,
        })
    return JsonResponse({'productos': datos})


@login_required(login_url='/crm/login/')
def producto_crear_view(request):
    if request.method == 'POST':
        form = ProductoForm(request.POST, request.FILES)
        if form.is_valid():
            producto = form.save()
            notif = verificar_stock(producto, request=request)
            if producto.estrategia == 'PUSH' and notif and notif.pedido_generado:
                messages.success(
                    request,
                    f"Producto '{producto.nombre}' dado de alta exitosamente. "
                    f"⚡ PUSH Automático: Stock bajo detectado ({producto.stock} <= {producto.stock_minimo}), "
                    f"se generó el pedido de reposición {notif.pedido_generado.folio} por {notif.pedido_generado.cantidad} piezas."
                )
            else:
                messages.success(request, f"Producto '{producto.nombre}' dado de alta exitosamente y disponible en el catálogo.")
            return redirect('scm:productos')
        else:
            for field, errs in form.errors.items():
                for e in errs:
                    messages.error(request, f"{field}: {e}")
    else:
        form = ProductoForm()

    context = get_scm_context({
        'form': form,
        'titulo': 'Nuevo producto',
        'boton_texto': 'Guardar',
    })
    return render(request, 'scm/producto_form.html', context)


@login_required(login_url='/crm/login/')
def producto_editar_view(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)
    if request.method == 'POST':
        form = ProductoForm(request.POST, request.FILES, instance=producto)
        if form.is_valid():
            prod = form.save()
            notif = verificar_stock(prod, request=request)
            if prod.estrategia == 'PUSH' and notif and notif.pedido_generado:
                messages.success(
                    request,
                    f"Producto '{prod.nombre}' actualizado. "
                    f"⚡ PUSH Automático: Stock bajo ({prod.stock} <= {prod.stock_minimo}), "
                    f"se generó la orden de reposición {notif.pedido_generado.folio} ({notif.pedido_generado.cantidad} uds)."
                )
            else:
                messages.success(request, f"Producto '{prod.nombre}' actualizado correctamente.")
            return redirect('scm:productos')
        else:
            for field, errs in form.errors.items():
                for e in errs:
                    messages.error(request, f"{field}: {e}")
    else:
        form = ProductoForm(instance=producto)

    context = get_scm_context({
        'form': form,
        'producto': producto,
        'titulo': f'Editar producto: {producto.nombre}',
        'boton_texto': 'Guardar cambios',
    })
    return render(request, 'scm/producto_form.html', context)


@login_required(login_url='/crm/login/')
def producto_eliminar_view(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)
    if request.method == 'POST':
        nombre = producto.nombre
        producto.delete()
        messages.success(request, f"Producto '{nombre}' eliminado correctamente.")
    return redirect('scm:productos')


# ==========================================
# 4 & 5. PROVEEDORES (LISTADO Y FORMULARIO)
# ==========================================
@login_required(login_url='/crm/login/')
def proveedores_view(request):
    query = request.GET.get('q', '').strip()
    proveedores = Proveedor.objects.all()

    if query:
        proveedores = proveedores.filter(
            Q(nombre__icontains=query) | Q(contacto__icontains=query) | Q(correo__icontains=query) | Q(telefono__icontains=query)
        )

    context = get_scm_context({
        'proveedores': proveedores,
        'query': query,
        'form': ProveedorForm(),
    })
    return render(request, 'scm/proveedores.html', context)


@login_required(login_url='/crm/login/')
def proveedor_crear_view(request):
    if request.method == 'POST':
        form = ProveedorForm(request.POST)
        if form.is_valid():
            proveedor = form.save()
            messages.success(request, f"Proveedor '{proveedor.nombre}' registrado con éxito.")
            return redirect('scm:proveedores')
    else:
        form = ProveedorForm()

    context = get_scm_context({
        'form': form,
        'titulo': 'Nuevo proveedor',
        'boton_texto': 'Guardar',
    })
    return render(request, 'scm/proveedor_form.html', context)


@login_required(login_url='/crm/login/')
def proveedor_editar_view(request, proveedor_id):
    proveedor = get_object_or_404(Proveedor, id=proveedor_id)
    if request.method == 'POST':
        form = ProveedorForm(request.POST, instance=proveedor)
        if form.is_valid():
            prov = form.save()
            messages.success(request, f"Proveedor '{prov.nombre}' actualizado con éxito.")
            return redirect('scm:proveedores')
    else:
        form = ProveedorForm(instance=proveedor)

    context = get_scm_context({
        'form': form,
        'proveedor': proveedor,
        'titulo': f'Editar proveedor: {proveedor.nombre}',
        'boton_texto': 'Guardar cambios',
    })
    return render(request, 'scm/proveedor_form.html', context)


@login_required(login_url='/crm/login/')
def proveedor_eliminar_view(request, proveedor_id):
    proveedor = get_object_or_404(Proveedor, id=proveedor_id)
    if request.method == 'POST':
        productos_relacionados = proveedor.productos.count()
        if productos_relacionados > 0:
            messages.error(
                request,
                f"No se puede eliminar: el proveedor tiene {productos_relacionados} productos asociados"
            )
            return redirect('scm:proveedores')
        nombre = proveedor.nombre
        proveedor.delete()
        messages.success(request, f"Proveedor '{nombre}' eliminado.")
    return redirect('scm:proveedores')


# ==========================================
# 6. INVENTARIO (VISTA GENERAL)
# ==========================================
@login_required(login_url='/crm/login/')
def inventario_view(request):
    query = request.GET.get('q', '').strip()
    productos = Producto.objects.select_related('proveedor').all()

    if query:
        productos = productos.filter(
            Q(nombre__icontains=query) | Q(categoria__icontains=query)
        )

    # Verificar stock
    for prod in productos:
        verificar_stock(prod)

    productos_bajo_stock = [p for p in productos if p.stock <= p.stock_minimo]

    context = get_scm_context({
        'productos': productos,
        'query': query,
        'total_productos': productos.count(),
        'productos_bajo_stock': productos_bajo_stock,
        'total_bajo_stock': len(productos_bajo_stock),
    })
    return render(request, 'scm/inventario.html', context)


# ==========================================
# 7 & 8. MOVIMIENTOS (LISTADO Y FORMULARIO)
# ==========================================
@login_required(login_url='/crm/login/')
def movimientos_view(request):
    tipo_filtro = request.GET.get('tipo', '').strip()
    producto_filtro = request.GET.get('producto', '').strip()

    movimientos = MovimientoInventario.objects.select_related('producto', 'usuario').all()

    if tipo_filtro in ['ENTRADA', 'SALIDA']:
        movimientos = movimientos.filter(tipo=tipo_filtro)
    if producto_filtro:
        movimientos = movimientos.filter(producto_id=producto_filtro)

    productos = Producto.objects.all()

    context = get_scm_context({
        'movimientos': movimientos,
        'productos': productos,
        'tipo_filtro': tipo_filtro,
        'producto_filtro': producto_filtro,
        'form': MovimientoForm(initial={'fecha': timezone.now().date(), 'usuario': request.user}),
    })
    return render(request, 'scm/movimientos.html', context)


@login_required(login_url='/crm/login/')
def movimiento_crear_view(request):
    if request.method == 'POST':
        form = MovimientoForm(request.POST)
        if form.is_valid():
            producto = form.cleaned_data['producto']
            tipo = form.cleaned_data['tipo']
            cantidad = form.cleaned_data['cantidad']
            motivo = form.cleaned_data['motivo']
            fecha = form.cleaned_data['fecha']
            usuario = form.cleaned_data.get('usuario') or request.user
            notas = form.cleaned_data.get('notas', '')

            registrar_movimiento(
                producto=producto,
                tipo=tipo,
                cantidad=cantidad,
                motivo=motivo,
                usuario=usuario,
                fecha=fecha,
                notas=notas,
                request=request
            )
            messages.success(request, f"Movimiento de {tipo.lower()} registrado ({cantidad} uds. para {producto.nombre}).")
            return redirect('scm:movimientos')
    else:
        producto_id = request.GET.get('producto')
        initial_data = {'fecha': timezone.now().date(), 'usuario': request.user}
        if producto_id:
            initial_data['producto'] = producto_id
        form = MovimientoForm(initial=initial_data)

    context = get_scm_context({
        'form': form,
        'titulo': 'Nuevo movimiento',
        'boton_texto': 'Guardar movimiento',
    })
    return render(request, 'scm/movimiento_form.html', context)


# ==========================================
# 9 & 10. LOGÍSTICA (PUSH VS PULL Y ESTRATEGIA)
# ==========================================
@login_required(login_url='/crm/login/')
def logistica_view(request):
    if request.method == 'POST':
        producto_id = request.POST.get('producto')
        estrategia = request.POST.get('estrategia')
        if producto_id and estrategia in ['PUSH', 'PULL']:
            producto = get_object_or_404(Producto, id=producto_id)
            producto.estrategia = estrategia
            producto.save()
            verificar_stock(producto, request=request)
            messages.success(request, f"Estrategia de '{producto.nombre}' actualizada a {estrategia}.")
            return redirect('scm:logistica')

    productos = Producto.objects.select_related('proveedor').all()
    push_productos = productos.filter(estrategia='PUSH')
    pull_productos = productos.filter(estrategia='PULL')

    context = get_scm_context({
        'productos': productos,
        'push_productos': push_productos,
        'pull_productos': pull_productos,
        'push_count': push_productos.count(),
        'pull_count': pull_productos.count(),
    })
    return render(request, 'scm/logistica.html', context)


# ==========================================
# 11 & 12. PEDIDOS (LISTADO Y FORMULARIO)
# ==========================================
@login_required(login_url='/crm/login/')
def pedidos_view(request):
    estado_filtro = request.GET.get('estado', '').strip()
    tipo_filtro = request.GET.get('tipo', '').strip()

    pedidos = SCMPedido.objects.select_related('producto', 'proveedor').all()

    if estado_filtro:
        pedidos = pedidos.filter(estado=estado_filtro)
    if tipo_filtro:
        pedidos = pedidos.filter(tipo=tipo_filtro)

    context = get_scm_context({
        'pedidos': pedidos,
        'estado_filtro': estado_filtro,
        'tipo_filtro': tipo_filtro,
        'estados': SCMPedido.EstadoPedido.choices,
        'tipos': SCMPedido.TipoPedido.choices,
        'form': SCMPedidoForm(initial={'fecha': timezone.now().date()}),
    })
    return render(request, 'scm/pedidos.html', context)


@login_required(login_url='/crm/login/')
def pedido_crear_view(request):
    if request.method == 'POST':
        form = SCMPedidoForm(request.POST)
        if form.is_valid():
            pedido = form.save(commit=False)
            pedido.folio = SCMPedido.generar_siguiente_folio()
            pedido.estado = SCMPedido.EstadoPedido.PENDIENTE
            pedido.save()
            messages.success(request, f"Pedido {pedido.folio} generado con éxito.")
            return redirect('scm:pedidos')
    else:
        producto_id = request.GET.get('producto')
        initial_data = {'fecha': timezone.now().date()}
        if producto_id:
            try:
                prod = Producto.objects.get(id=producto_id)
                initial_data['producto'] = prod
                if prod.proveedor:
                    initial_data['proveedor'] = prod.proveedor
                # Sugerir cantidad para reponer
                initial_data['cantidad'] = max((prod.stock_minimo * 2) - prod.stock, prod.stock_minimo * 2, 10)
            except Producto.DoesNotExist:
                pass
        form = SCMPedidoForm(initial=initial_data)

    context = get_scm_context({
        'form': form,
        'titulo': 'Nuevo pedido de suministro',
        'boton_texto': 'Generar pedido',
    })
    return render(request, 'scm/pedido_form.html', context)


@login_required(login_url='/crm/login/')
def pedido_cambiar_estado_view(request, pedido_id):
    pedido = get_object_or_404(SCMPedido, id=pedido_id)
    nuevo_estado = request.POST.get('estado') or request.GET.get('estado')

    if nuevo_estado in dict(SCMPedido.EstadoPedido.choices):
        if nuevo_estado == SCMPedido.EstadoPedido.SURTIDO:
            surtir_pedido(pedido, usuario=request.user)
            messages.success(request, f"¡Pedido {pedido.folio} surtido! El inventario de '{pedido.producto.nombre}' ha sido incrementado en +{pedido.cantidad} unidades.")
        else:
            pedido.estado = nuevo_estado
            pedido.save()
            messages.info(request, f"Estado del pedido {pedido.folio} actualizado a {pedido.get_estado_display()}.")

    return redirect('scm:pedidos')


# ==========================================
# 13. NIVEL DE MADUREZ SCM
# ==========================================
@login_required(login_url='/crm/login/')
def madurez_view(request):
    # Evaluar criterios de madurez basados en datos reales
    tiene_productos = Producto.objects.count() > 0
    tiene_proveedores = Proveedor.objects.count() > 0
    tiene_inventario = Producto.objects.filter(stock__gt=0).exists()
    tiene_movimientos = MovimientoInventario.objects.count() > 0
    tiene_estrategias = Producto.objects.filter(estrategia__in=['PUSH', 'PULL']).exists()
    tiene_pedidos = SCMPedido.objects.count() > 0

    criterios = [
        {
            'titulo': 'Productos y proveedores integrados',
            'cumplido': tiene_productos and tiene_proveedores,
            'detalle': f"{Producto.objects.count()} productos registrados, {Proveedor.objects.count()} proveedores vinculados."
        },
        {
            'titulo': 'Inventario funcionando',
            'cumplido': tiene_inventario,
            'detalle': "Existencias y stock mínimo configurados para control en tiempo real."
        },
        {
            'titulo': 'Trazabilidad de movimientos',
            'cumplido': tiene_movimientos,
            'detalle': f"{MovimientoInventario.objects.count()} entradas y salidas registradas con usuario y fecha."
        },
        {
            'titulo': 'Estrategia Push/Pull implementada',
            'cumplido': tiene_estrategias,
            'detalle': "Diferenciación de flujo anticipado (PUSH) y bajo pedido (PULL) por producto."
        },
        {
            'titulo': 'Reportes y métricas',
            'cumplido': tiene_movimientos and tiene_pedidos,
            'detalle': "Dashboards visuales, análisis de rotación e inventario crítico operativos."
        },
    ]

    completados = sum(1 for c in criterios if c['cumplido'])
    porcentaje = int((completados / len(criterios)) * 100)

    if completados <= 2:
        nivel_actual = 'Inicial'
        nivel_desc = 'Procesos básicos en fase de captura y catalogación inicial.'
    elif completados <= 4:
        nivel_actual = 'En desarrollo'
        nivel_desc = 'El sistema cuenta con los módulos principales funcionando. Se están implementando estrategias logísticas y reportes.'
    else:
        nivel_actual = 'Optimizado'
        nivel_desc = 'Cadena de suministro integrada, automatizada con reposición PUSH y reportes en tiempo real.'

    context = get_scm_context({
        'criterios': criterios,
        'porcentaje': porcentaje,
        'nivel_actual': nivel_actual,
        'nivel_desc': nivel_desc,
    })
    return render(request, 'scm/madurez.html', context)


# ==========================================
# 14. REPORTES SCM (DASHBOARD)
# ==========================================
@login_required(login_url='/crm/login/')
def reportes_view(request):
    resumen = obtener_resumen_scm()
    productos = Producto.objects.all()

    # Productos con mayor movimiento de salida (más demandados)
    productos_mas_vendidos = (
        MovimientoInventario.objects.filter(tipo='SALIDA')
        .values('producto__nombre')
        .annotate(total_salidas=Sum('cantidad'))
        .order_by('-total_salidas')[:5]
    )

    # Inventario crítico: stock <= stock_minimo
    inventario_critico = productos.filter(stock__lte=F('stock_minimo')).order_by('stock')

    # Datos para gráfico comparativo Push vs Pull
    push_stock_total = productos.filter(estrategia='PUSH').aggregate(total=Sum('stock'))['total'] or 0
    pull_stock_total = productos.filter(estrategia='PULL').aggregate(total=Sum('stock'))['total'] or 0

    context = get_scm_context({
        'resumen': resumen,
        'productos_mas_vendidos': productos_mas_vendidos,
        'inventario_critico': inventario_critico,
        'push_stock_total': push_stock_total,
        'pull_stock_total': pull_stock_total,
    })
    return render(request, 'scm/reportes.html', context)


# ==========================================
# NOTIFICACIONES DE STOCK
# ==========================================
@login_required(login_url='/crm/login/')
def notificaciones_view(request):
    notificaciones = NotificacionStock.objects.select_related('producto', 'pedido_generado').all()
    context = get_scm_context({
        'notificaciones': notificaciones,
    })
    return render(request, 'scm/notificaciones.html', context)


@login_required(login_url='/crm/login/')
def notificacion_marcar_leida_view(request, notif_id):
    notif = get_object_or_404(NotificacionStock, id=notif_id)
    notif.leida = True
    notif.save()
    return redirect(request.META.get('HTTP_REFERER', 'scm:notificaciones'))


@login_required(login_url='/crm/login/')
def api_alertas_push_view(request):
    """
    Endpoint JSON para polling del frontend.
    Devuelve notificaciones de stock no leídas (PUSH y stock bajo) de los últimos 5 minutos.
    Usado por el JavaScript de base.html para mostrar toasts en tiempo real.
    """
    from django.utils import timezone as tz
    import datetime

    # Solo notificaciones no leídas y no atendidas de los últimos 5 minutos
    hace_5min = tz.now() - datetime.timedelta(minutes=5)
    notifs = NotificacionStock.objects.select_related('producto', 'pedido_generado').filter(
        leida=False,
        atendida=False,
        creado_en__gte=hace_5min,
    ).order_by('-creado_en')[:10]

    data = []
    for n in notifs:
        data.append({
            'id': n.id,
            'titulo': n.titulo,
            'mensaje': n.mensaje,
            'nivel': n.nivel,
            'producto': n.producto.nombre,
            'stock': n.producto.stock,
            'stock_minimo': n.producto.stock_minimo,
            'folio': n.pedido_generado.folio if n.pedido_generado else None,
            'cantidad_pedida': n.pedido_generado.cantidad if n.pedido_generado else None,
            'creado_en': n.creado_en.strftime('%d/%m/%Y %H:%M'),
        })

    total_activas = NotificacionStock.objects.filter(atendida=False).count()
    return JsonResponse({'alertas': data, 'total_activas': total_activas})


@login_required(login_url='/crm/login/')
def verificar_push_view(request):
    """
    Dispara manualmente la verificación de stock PUSH en todos los productos.
    Crea pedidos de reposición si el stock está bajo el mínimo y aún no hay uno pendiente.
    """
    detalles = []
    for prod in Producto.objects.filter(estrategia='PUSH'):
        if prod.stock <= prod.stock_minimo:
            pedido_activo = SCMPedido.objects.filter(
                producto=prod,
                estado__in=[SCMPedido.EstadoPedido.PENDIENTE, SCMPedido.EstadoPedido.EN_PROCESO]
            ).first()
            if not pedido_activo:
                notif = verificar_stock(prod, request=None)
                if notif and notif.pedido_generado:
                    detalles.append(
                        f"'{prod.nombre}' → {notif.pedido_generado.folio} ({notif.pedido_generado.cantidad} uds)"
                    )
            else:
                # Ya tenía pedido, solo actualizar notif
                verificar_stock(prod, request=None)

    if detalles:
        lista = ' | '.join(detalles)
        messages.success(
            request,
            f"⚡ PUSH AUTOMÁTICO: Se generaron {len(detalles)} orden(es) de reposición → {lista}"
        )
    else:
        messages.info(
            request,
            "✅ Verificación PUSH: Todos los productos PUSH están al día (sin nuevas órdenes necesarias)."
        )

    next_url = request.META.get('HTTP_REFERER') or '/scm/'
    return redirect(next_url)
