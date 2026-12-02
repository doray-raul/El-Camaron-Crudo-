import json
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.db.models import F, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from crm.models import Cliente, DireccionCliente, MovimientoMonedero, TicketAtencion
from scm.models import Proveedor, SCMPedido
from scm.services import verificar_stock

from .api_views import _wants_json, api_catalogo_detalle, api_catalogo_list
from .forms import ImpuestoForm, PromocionForm, RegistroClienteForm
from .models import Categoria, Impuesto, Pago, Pedido, Producto, Promocion
from .services import (
    enviar_correo_bienvenida,
    obtener_cliente_de_usuario,
    procesar_compra_transaccional,
    recargar_o_ajustar_monedero,
    registrar_ticket_atencion,
    responder_ticket_atencion,
)


def _es_staff(user):
    return user.is_authenticated and user.is_staff


def _es_soporte(user):
    return (
        user.is_authenticated
        and user.is_staff
        and not user.is_superuser
        and user.groups.filter(name='Soporte').exists()
    )


def _contexto_roles_panel(user):
    grupos = list(user.groups.values_list('name', flat=True))
    is_ventas = 'Ventas' in grupos
    is_logistica = 'Logistica' in grupos
    is_soporte = 'Soporte' in grupos and not user.is_superuser
    is_super = user.is_superuser or (user.is_staff and not is_ventas and not is_logistica and not is_soporte)
    return {
        'panel_is_ventas': is_ventas,
        'panel_is_logistica': is_logistica,
        'panel_is_soporte': is_soporte,
        'panel_is_super': is_super,
    }


def _promociones_vigentes():
    hoy = timezone.localdate()
    return Promocion.objects.filter(
        estado='ACTIVA',
        fecha_inicio__lte=hoy,
        fecha_fin__gte=hoy,
    ).prefetch_related('productos')


# ── Pantalla 1: Inicio / Tienda ───────────────────────────────────────────────

def home(request):
    for prod in Producto.objects.filter(stock__lte=F('stock_minimo'), estrategia='PUSH'):
        verificar_stock(prod)

    productos_activos = Producto.objects.filter(disponible=True)
    promos_vigentes = list(_promociones_vigentes())

    novedades = list(productos_activos.filter(es_novedad=True).order_by('-id')[:4])
    if not novedades:
        novedades = list(productos_activos.order_by('-id')[:4])

    mas_vendidos = list(
        productos_activos.annotate(ventas_qty=Sum('detalles_pedido__cantidad'))
        .order_by('-ventas_qty', '-destacado', '-id')[:4]
    )

    productos_promocion = [p for p in productos_activos if p.descuento_activo > 0][:4]
    destacados = list(productos_activos.filter(destacado=True).order_by('-id')[:4])
    productos = productos_activos.order_by('-destacado', '-id')

    cliente = obtener_cliente_de_usuario(request.user) if request.user.is_authenticated else None
    return render(request, 'index.html', {
        'productos': productos,
        'promos_vigentes': promos_vigentes,
        'novedades': novedades,
        'productos_promocion': productos_promocion,
        'mas_vendidos': mas_vendidos,
        'destacados': destacados,
        'cliente_tienda': cliente,
    })


# ── Pantalla 2: Catálogo de artículos ─────────────────────────────────────────

def productos_view(request):
    if _wants_json(request):
        return api_catalogo_list(request)

    buscar = request.GET.get('buscar', '').strip() or request.GET.get('q', '').strip()
    categoria = request.GET.get('categoria', '').strip()
    orden = request.GET.get('orden', 'recientes').strip()
    filtro = request.GET.get('filtro', '').strip()

    productos = Producto.objects.filter(disponible=True)

    if categoria and categoria.lower() != 'todas':
        productos = productos.filter(categoria__iexact=categoria)
    if buscar:
        productos = productos.filter(
            Q(nombre__icontains=buscar)
            | Q(descripcion__icontains=buscar)
            | Q(categoria__icontains=buscar)
        )

    if filtro == 'novedades':
        productos = productos.filter(es_novedad=True)
    elif filtro == 'destacados':
        productos = productos.filter(destacado=True)

    if orden == 'precio_asc':
        productos = productos.order_by('precio', 'nombre')
    elif orden == 'precio_desc':
        productos = productos.order_by('-precio', 'nombre')
    elif orden == 'destacados':
        productos = productos.order_by('-destacado', '-id')
    elif orden == 'mas_vendidos':
        productos = productos.annotate(
            ventas_qty=Sum('detalles_pedido__cantidad')
        ).order_by('-ventas_qty', '-id')
    else:
        productos = productos.order_by('-id')

    lista_productos = list(productos)
    if filtro == 'promociones':
        lista_productos = [p for p in lista_productos if p.descuento_activo > 0]

    categorias = list(
        Categoria.objects.filter(activa=True).order_by('nombre').values_list('nombre', flat=True)
    )
    if not categorias:
        categorias = list(Producto.objects.values_list('categoria', flat=True).distinct().order_by('categoria'))

    return render(request, 'productos.html', {
        'productos': lista_productos,
        'categorias': categorias,
        'buscar': buscar,
        'categoria_actual': categoria,
        'orden_actual': orden,
        'filtro_actual': filtro,
        'promos_vigentes': _promociones_vigentes(),
    })


# ── Pantalla 3: Detalle del producto ──────────────────────────────────────────

def producto_detalle_view(request, producto_id):
    if _wants_json(request):
        return api_catalogo_detalle(request, producto_id)

    producto = get_object_or_404(Producto, id=producto_id)
    promo, descuento = producto.obtener_promocion_activa()
    relacionados = Producto.objects.filter(
        disponible=True,
        categoria__iexact=producto.categoria,
    ).exclude(id=producto.id)[:4]

    return render(request, 'producto_detalle.html', {
        'producto': producto,
        'promocion': promo,
        'descuento': descuento,
        'precio_final': producto.precio_con_promocion,
        'relacionados': relacionados,
    })


def ubicacion_view(request):
    return render(request, 'ubicacion.html')


def politicas_privacidad(request):
    return render(request, 'politicas.html')


# ── Pantalla 4: Carrito de compras ────────────────────────────────────────────

def carrito_view(request):
    impuesto = Impuesto.obtener_activo()
    cliente = obtener_cliente_de_usuario(request.user) if request.user.is_authenticated else None
    return render(request, 'carrito.html', {
        'impuesto_activo': impuesto,
        'cliente_tienda': cliente,
    })


# ── Pantallas 5, 6 y 7: Checkout, Monedero y Confirmación ─────────────────────

def pago_view(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body.decode('utf-8'))
        except Exception:
            return JsonResponse({'success': False, 'error': 'Formato de datos no válido.'}, status=400)

        try:
            pedido, pago, orden_erp, cliente = procesar_compra_transaccional(
                items_raw=data.get('items', []),
                datos_cliente=data,
                metodo_pago=data.get('metodo_pago', 'TARJETA'),
                usuario=request.user if request.user.is_authenticated else None,
                referencia=data.get('referencia', ''),
            )
        except ValueError as exc:
            return JsonResponse({'success': False, 'error': str(exc)}, status=400)

        return JsonResponse({
            'success': True,
            'pedido_id': pedido.id,
            'folio': pedido.codigo_orden,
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
            'mensaje': f'¡Orden {pedido.codigo_orden} registrada y pagada con éxito!',
        })

    cliente = obtener_cliente_de_usuario(request.user) if request.user.is_authenticated else None
    direcciones = list(cliente.direcciones.all()) if cliente else []
    direccion_default = cliente.direccion if cliente else ''
    if not direccion_default and direcciones:
        direccion_default = direcciones[0].direccion

    return render(request, 'pago.html', {
        'cliente_tienda': cliente,
        'direcciones': direcciones,
        'direccion_default': direccion_default,
        'impuesto_activo': Impuesto.obtener_activo(),
    })


# ── Pantallas 8 y 9: Registro y Login ─────────────────────────────────────────

def login_view(request):
    if request.user.is_authenticated:
        if _es_soporte(request.user):
            return redirect('admin_tickets')
        return redirect('admin_panel' if request.user.is_staff else 'home')
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == 'POST':
        identificador = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        usuario = authenticate(request, username=identificador, password=password)
        if usuario is None:
            candidatos = User.objects.filter(
                Q(username__iexact=identificador)
                | Q(email__iexact=identificador)
                | Q(first_name__iexact=identificador)
            )
            if candidatos.count() == 1:
                usuario = authenticate(
                    request,
                    username=candidatos.first().username,
                    password=password,
                )

        if usuario is not None:
            login(request, usuario)
            if request.POST.get('remember_me'):
                request.session.set_expiry(60 * 60 * 24 * 30)  # 30 días
            else:
                request.session.set_expiry(0)  # Expira al cerrar el navegador
            obtener_cliente_de_usuario(usuario)
            destino = request.POST.get('next')
            if not destino:
                if _es_soporte(usuario):
                    destino = 'admin_tickets'
                elif usuario.is_staff:
                    destino = 'admin_panel'
                else:
                    destino = 'home'
            return redirect(destino)

        form.add_error(None, 'Usuario, correo o contraseña incorrectos.')
    return render(request, 'login.html', {'form': form})


def logout_view(request):
    logout(request)
    messages.success(request, 'Sesión cerrada correctamente.')
    return redirect('login')


def registro(request):
    if request.user.is_authenticated:
        return redirect('home')
    form = RegistroClienteForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        nombre = form.cleaned_data['nombre'].strip()
        correo = form.cleaned_data['correo'].strip().lower()
        telefono = form.cleaned_data['telefono'].strip()
        password = form.cleaned_data['password1']
        partes = nombre.split(maxsplit=1)

        user = User.objects.create_user(
            username=correo,
            email=correo,
            password=password,
            first_name=partes[0],
            last_name=partes[1] if len(partes) > 1 else '',
        )
        Cliente.objects.create(
            usuario=user,
            nombre=nombre,
            correo=correo,
            telefono=telefono,
            etapa_crm='PROSPECTO',
            estado='ACTIVO',
        )
        enviar_correo_bienvenida(user, nombre=nombre)
        login(request, user)
        messages.success(request, '¡Cuenta creada exitosamente! Bienvenido a El Camarón Crudo.')
        return redirect('home')
    return render(request, 'registro.html', {'form': form})


# ── Pantallas 10, 11, 12, 13: Área del Cliente ────────────────────────────────

@login_required(login_url='login')
def mi_perfil_view(request):
    cliente = obtener_cliente_de_usuario(request.user)
    if request.method == 'POST':
        accion = request.POST.get('accion', 'perfil')
        if accion == 'perfil':
            nombre = request.POST.get('nombre', '').strip()
            correo = request.POST.get('correo', '').strip().lower()
            telefono = request.POST.get('telefono', '').strip()
            direccion = request.POST.get('direccion', '').strip()

            if correo and correo != (request.user.email or '').lower():
                if User.objects.exclude(id=request.user.id).filter(
                    Q(email__iexact=correo) | Q(username__iexact=correo)
                ).exists():
                    messages.error(request, 'Ese correo ya pertenece a otra cuenta.')
                    return redirect('mi_perfil')
                request.user.email = correo
                cliente.correo = correo

            if nombre:
                cliente.nombre = nombre
                partes = nombre.split(maxsplit=1)
                request.user.first_name = partes[0]
                request.user.last_name = partes[1] if len(partes) > 1 else ''
            cliente.telefono = telefono
            cliente.direccion = direccion
            request.user.save()
            cliente.save()
            messages.success(request, 'Tus datos se actualizaron correctamente.')
            return redirect('mi_perfil')

        elif accion == 'agregar_direccion':
            alias = request.POST.get('alias', '').strip() or 'Casa'
            texto_dir = request.POST.get('nueva_direccion', '').strip()
            referencia = request.POST.get('referencia', '').strip()
            es_principal = request.POST.get('es_principal') == 'on'
            if texto_dir:
                if es_principal:
                    cliente.direcciones.update(es_principal=False)
                DireccionCliente.objects.create(
                    cliente=cliente,
                    alias=alias,
                    direccion=texto_dir,
                    referencia=referencia,
                    es_principal=es_principal or not cliente.direcciones.exists(),
                )
                if es_principal or not cliente.direccion:
                    cliente.direccion = texto_dir
                    cliente.save(update_fields=['direccion'])
                messages.success(request, 'Dirección agregada correctamente.')
            return redirect('mi_perfil')

        elif accion == 'eliminar_direccion':
            dir_id = request.POST.get('direccion_id')
            DireccionCliente.objects.filter(id=dir_id, cliente=cliente).delete()
            messages.success(request, 'Dirección eliminada.')
            return redirect('mi_perfil')

    return render(request, 'mi_perfil.html', {
        'cliente_tienda': cliente,
        'direcciones': cliente.direcciones.all(),
        'seccion_activa': 'perfil',
    })


@login_required(login_url='login')
def mis_pedidos_view(request):
    cliente = obtener_cliente_de_usuario(request.user)
    pedidos = Pedido.objects.filter(
        Q(cliente=cliente) | Q(usuario=request.user)
    ).select_related('pago').prefetch_related('detalles').distinct()

    return render(request, 'mis_pedidos.html', {
        'cliente_tienda': cliente,
        'pedidos': pedidos,
        'seccion_activa': 'pedidos',
    })


@login_required(login_url='login')
def mi_pedido_detalle_view(request, pedido_id):
    cliente = obtener_cliente_de_usuario(request.user)
    pedido = get_object_or_404(
        Pedido.objects.select_related('pago', 'orden_erp').prefetch_related('detalles'),
        Q(id=pedido_id) & (Q(cliente=cliente) | Q(usuario=request.user)),
    )
    return render(request, 'mi_pedido_detalle.html', {
        'cliente_tienda': cliente,
        'pedido': pedido,
        'seccion_activa': 'pedidos',
    })


@login_required(login_url='login')
def mi_monedero_view(request):
    cliente = obtener_cliente_de_usuario(request.user)
    if request.method == 'POST':
        monto_raw = request.POST.get('monto', '').strip()
        metodo = request.POST.get('metodo_pago', 'TARJETA').strip()
        try:
            monto = Decimal(monto_raw)
            recargar_o_ajustar_monedero(
                cliente=cliente,
                monto=monto,
                tipo='RECARGA',
                metodo_pago=metodo if metodo in {'TARJETA', 'PAYPAL', 'TRANSFERENCIA'} else 'TARJETA',
                concepto=f'Recarga de saldo ({metodo.title()})',
            )
            messages.success(request, f'¡Recarga exitosa de ${monto:.2f} en tu monedero!')
            return redirect('mi_monedero')
        except (InvalidOperation, ValueError) as exc:
            messages.error(request, str(exc) if isinstance(exc, ValueError) else 'Ingresa un monto válido.')

    movimientos = MovimientoMonedero.objects.filter(cliente=cliente)
    return render(request, 'mi_monedero.html', {
        'cliente_tienda': cliente,
        'movimientos': movimientos,
        'seccion_activa': 'monedero',
    })


@login_required(login_url='login')
def atencion_clientes_view(request):
    cliente = obtener_cliente_de_usuario(request.user)
    if request.method == 'POST':
        asunto = request.POST.get('asunto', '').strip()
        mensaje = request.POST.get('mensaje', '').strip()
        pedido_id = request.POST.get('pedido_id') or None
        if not asunto or not mensaje:
            messages.error(request, 'Por favor indica el asunto y tu consulta.')
        else:
            pedido = Pedido.objects.filter(id=pedido_id, cliente=cliente).first() if pedido_id else None
            ticket = registrar_ticket_atencion(cliente, asunto, mensaje, pedido=pedido)
            messages.success(request, f'Ticket {ticket.folio} enviado. Nuestro equipo te responderá pronto.')
            return redirect('atencion_clientes')

    tickets = TicketAtencion.objects.filter(cliente=cliente).select_related('pedido')
    pedidos_cliente = Pedido.objects.filter(Q(cliente=cliente) | Q(usuario=request.user)).distinct()[:20]
    return render(request, 'atencion_clientes.html', {
        'cliente_tienda': cliente,
        'tickets': tickets,
        'pedidos_cliente': pedidos_cliente,
        'seccion_activa': 'atencion',
    })


# ── Administración (Panel General + Agregados Etapa 4) ────────────────────────

@user_passes_test(_es_staff, login_url='login')
def admin_panel_view(request):
    if _es_soporte(request.user):
        return redirect('admin_tickets')
    roles = _contexto_roles_panel(request.user)
    if roles['panel_is_super']:
        for prod in Producto.objects.filter(stock__lte=F('stock_minimo')):
            verificar_stock(prod)

    pedidos = Pedido.objects.select_related('pago').prefetch_related('detalles').all()
    stock_bajo_count = Producto.objects.filter(stock__lte=F('stock_minimo')).count()
    context = {
        'total_usuarios': User.objects.count(),
        'total_productos': Producto.objects.count(),
        'total_pedidos': pedidos.count(),
        'ingresos': pedidos.filter(
            estado__in=[Pedido.Estado.PAGADO, Pedido.Estado.ENTREGADO]
        ).aggregate(total=Sum('total'))['total'] or Decimal('0.00'),
        'ultimos_pedidos': pedidos[:10],
        'stock_bajo_count': stock_bajo_count,
        'total_proveedores': Proveedor.objects.count(),
        'pedidos_scm_count': SCMPedido.objects.filter(estado__in=['PENDIENTE', 'EN_PROCESO']).count(),
        'estados_pedido': Pedido.Estado.choices,
        'promociones_activas_count': _promociones_vigentes().count(),
        'impuesto_activo': Impuesto.obtener_activo(),
        'saldo_total_monederos': Cliente.objects.aggregate(s=Sum('saldo_monedero'))['s'] or Decimal('0.00'),
        'tickets_abiertos_count': TicketAtencion.objects.filter(estado__in=['ABIERTO', 'EN_PROCESO']).count(),
        **roles,
    }
    return render(request, 'admin_panel.html', context)


@user_passes_test(_es_staff, login_url='login')
def pedido_cambiar_estado_view(request, pedido_id):
    if _es_soporte(request.user):
        return redirect('admin_tickets')
    pedido = get_object_or_404(Pedido, id=pedido_id)
    if request.method == 'POST':
        nuevo_estado = request.POST.get('estado')
        if nuevo_estado in Pedido.Estado.values:
            pedido.estado = nuevo_estado
            pedido.save()
            messages.success(request, f'Estado del pedido #{pedido.id} actualizado a {pedido.get_estado_display()}.')
    return redirect('admin_panel')


@user_passes_test(_es_staff, login_url='login')
def admin_promociones_view(request):
    if _es_soporte(request.user):
        return redirect('admin_tickets')
    promo_editar = None
    edit_id = request.GET.get('editar')
    if edit_id:
        promo_editar = get_object_or_404(Promocion, id=edit_id)

    if request.method == 'POST':
        accion = request.POST.get('accion', 'guardar')
        if accion == 'toggle':
            promo = get_object_or_404(Promocion, id=request.POST.get('promo_id'))
            promo.estado = 'INACTIVA' if promo.estado == 'ACTIVA' else 'ACTIVA'
            promo.save(update_fields=['estado'])
            messages.success(request, f'Promoción "{promo.nombre}" ahora está {promo.get_estado_display()}.')
            return redirect('admin_promociones')

        instancia = None
        if request.POST.get('promo_id'):
            instancia = get_object_or_404(Promocion, id=request.POST.get('promo_id'))
        form = PromocionForm(request.POST, instance=instancia)
        if form.is_valid():
            promo = form.save()
            messages.success(request, f'Promoción "{promo.nombre}" guardada correctamente.')
            return redirect('admin_promociones')
    else:
        form = PromocionForm(instance=promo_editar)

    return render(request, 'admin_promociones.html', {
        'form': form,
        'promo_editar': promo_editar,
        'promociones': Promocion.objects.prefetch_related('productos').all(),
        **_contexto_roles_panel(request.user),
    })


@user_passes_test(_es_staff, login_url='login')
def admin_impuestos_view(request):
    if _es_soporte(request.user):
        return redirect('admin_tickets')
    imp_editar = None
    if request.GET.get('editar'):
        imp_editar = get_object_or_404(Impuesto, id=request.GET.get('editar'))

    if request.method == 'POST':
        accion = request.POST.get('accion', 'guardar')
        if accion == 'activar_defecto':
            imp = get_object_or_404(Impuesto, id=request.POST.get('impuesto_id'))
            Impuesto.objects.exclude(id=imp.id).update(aplica_por_defecto=False)
            imp.estado = 'ACTIVO'
            imp.aplica_por_defecto = True
            imp.save()
            messages.success(request, f'{imp.nombre} ({imp.porcentaje}%) configurado como impuesto activo por defecto.')
            return redirect('admin_impuestos')

        instancia = get_object_or_404(Impuesto, id=request.POST.get('impuesto_id')) if request.POST.get('impuesto_id') else None
        form = ImpuestoForm(request.POST, instance=instancia)
        if form.is_valid():
            imp = form.save(commit=False)
            if imp.aplica_por_defecto:
                Impuesto.objects.exclude(id=imp.id).update(aplica_por_defecto=False)
            imp.save()
            messages.success(request, f'Impuesto "{imp.nombre}" guardado.')
            return redirect('admin_impuestos')
    else:
        form = ImpuestoForm(instance=imp_editar)

    return render(request, 'admin_impuestos.html', {
        'form': form,
        'imp_editar': imp_editar,
        'impuestos': Impuesto.objects.all(),
        **_contexto_roles_panel(request.user),
    })


@user_passes_test(_es_staff, login_url='login')
def admin_monedero_view(request):
    if _es_soporte(request.user):
        return redirect('admin_tickets')
    if request.method == 'POST':
        cliente = get_object_or_404(Cliente, id=request.POST.get('cliente_id'))
        tipo = request.POST.get('tipo', 'RECARGA')
        monto_raw = request.POST.get('monto', '')
        concepto = request.POST.get('concepto', '').strip()
        notas = request.POST.get('notas', '').strip()

        if tipo not in {'RECARGA', 'AJUSTE_POS', 'AJUSTE_NEG'}:
            tipo = 'RECARGA'
        try:
            monto = Decimal(monto_raw)
            recargar_o_ajustar_monedero(
                cliente=cliente,
                monto=monto,
                tipo=tipo,
                metodo_pago='ADMIN',
                concepto=concepto or ('Recarga manual admin' if tipo == 'RECARGA' else 'Ajuste administrativo'),
                usuario_admin=request.user,
                notas=notas,
            )
            messages.success(request, f'Movimiento aplicado al monedero de {cliente.nombre}.')
        except (InvalidOperation, ValueError) as exc:
            messages.error(request, str(exc) if isinstance(exc, ValueError) else 'Monto inválido.')
        return redirect('admin_monedero')

    clientes = Cliente.objects.all().order_by('-saldo_monedero', 'nombre')
    movimientos = MovimientoMonedero.objects.select_related('cliente', 'usuario_admin', 'pedido')[:50]
    total_recargado = MovimientoMonedero.objects.filter(
        tipo__in=['RECARGA', 'AJUSTE_POS']
    ).aggregate(s=Sum('monto'))['s'] or Decimal('0.00')
    total_consumido = abs(
        MovimientoMonedero.objects.filter(tipo='COMPRA').aggregate(s=Sum('monto'))['s'] or Decimal('0.00')
    )
    saldo_circulante = Cliente.objects.aggregate(s=Sum('saldo_monedero'))['s'] or Decimal('0.00')

    return render(request, 'admin_monedero.html', {
        'clientes': clientes,
        'movimientos': movimientos,
        'total_recargado': total_recargado,
        'total_consumido': total_consumido,
        'saldo_circulante': saldo_circulante,
        **_contexto_roles_panel(request.user),
    })


@user_passes_test(_es_staff, login_url='login')
def admin_tickets_view(request):
    if request.method == 'POST':
        ticket = get_object_or_404(TicketAtencion, id=request.POST.get('ticket_id'))
        respuesta = request.POST.get('respuesta', '').strip()
        estado = request.POST.get('estado', 'RESPONDIDO')
        responder_ticket_atencion(ticket, respuesta, estado=estado, usuario=request.user)
        messages.success(request, f'Ticket {ticket.folio} actualizado.')
        return redirect('admin_tickets')

    estado_filtro = request.GET.get('estado', '').strip()
    tickets = TicketAtencion.objects.select_related('cliente', 'pedido', 'respondido_por').all()
    if estado_filtro:
        tickets = tickets.filter(estado=estado_filtro)

    return render(request, 'admin_tickets.html', {
        'tickets': tickets,
        'estado_filtro': estado_filtro,
        'estados_ticket': TicketAtencion.ESTADOS,
        **_contexto_roles_panel(request.user),
    })
