"""
ERP Views – Integración CRM + SCM para gestión de órdenes empresariales.
"""
import json
from datetime import date, timedelta
from calendar import month_abbr

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User, Group
from django.db.models import Sum, Q, Count, ExpressionWrapper, FloatField, F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import Producto
from crm.models import Cliente
from .models import DetalleOrdenCliente, OrdenCliente

LOGIN_URL = '/crm/login/'


# ─────────────────────────────────────────────────────────────────────────────
# Helper utilities
# ─────────────────────────────────────────────────────────────────────────────

def get_user_role(user):
    """Retorna el nombre del rol del usuario (Administrador, Ventas, Logística, Cliente)."""
    if not user or not user.is_authenticated:
        return 'Anonimo'
    if user.is_superuser or (user.is_staff and not user.groups.filter(name__in=['Ventas', 'Logistica']).exists()):
        return 'Administrador'
    elif user.groups.filter(name='Ventas').exists():
        return 'Ventas'
    elif user.groups.filter(name='Logistica').exists():
        return 'Logística'
    elif user.is_staff:
        return 'Administrador'
    return 'Cliente'

def _ventas_por_mes(meses=6):
    """Return list of (label, total) for the last *meses* months."""
    today = date.today()
    resultado = []
    for i in range(meses - 1, -1, -1):
        # first day of the month that is `i` months back
        mes = today.month - i
        anio = today.year
        while mes <= 0:
            mes += 12
            anio -= 1
        total = (
            OrdenCliente.objects
            .filter(fecha__year=anio, fecha__month=mes, estado__in=['COMPLETADA', 'PROCESANDO'])
            .aggregate(t=Sum('total'))['t'] or 0
        )
        resultado.append({
            'label': f'{month_abbr[mes]} {anio}',
            'total': float(total),
        })
    return resultado


def _top_productos(limit=5):
    """Return queryset of top-selling products by quantity."""
    return (
        DetalleOrdenCliente.objects
        .filter(orden__estado__in=['COMPLETADA', 'PROCESANDO'])
        .values('producto__nombre')
        .annotate(
            total_qty=Sum('cantidad'),
            total_venta=Sum(
                ExpressionWrapper(F('cantidad') * F('precio_unitario'), output_field=FloatField())
            )
        )
        .order_by('-total_qty')[:limit]
    )


# ─────────────────────────────────────────────────────────────────────────────
# Productos (SCM) embebido dentro del ERP
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def productos_view(request):
    """Muestra el catálogo de productos SCM dentro del layout ERP (sin salir)."""
    from scm.forms import ProductoForm
    from django.db.models import Q as Qscm

    query = request.GET.get('q', '').strip()
    categoria_filtro = request.GET.get('categoria', '').strip()

    productos = Producto.objects.select_related('proveedor').all()
    if query:
        productos = productos.filter(
            Qscm(nombre__icontains=query) | Qscm(descripcion__icontains=query) | Qscm(categoria__icontains=query)
        )
    if categoria_filtro:
        productos = productos.filter(categoria=categoria_filtro)

    categorias = Producto.objects.values_list('categoria', flat=True).distinct()

    ctx = {
        'page_title': 'Productos (SCM)',
        'active_page': 'productos',
        'productos': productos,
        'categorias': categorias,
        'query': query,
        'categoria_filtro': categoria_filtro,
        'form': ProductoForm(),
    }
    return render(request, 'erp/productos.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Mi Actividad (CRM) embebido dentro del ERP
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def mi_actividad_erp_view(request):
    """Muestra las interacciones CRM del usuario actual dentro del layout ERP."""
    from crm.models import Interaccion

    interacciones = Interaccion.objects.filter(
        usuario=request.user
    ).select_related('cliente').order_by('-fecha')

    ctx = {
        'page_title': 'Mi Actividad',
        'active_page': 'mi_actividad',
        'interacciones': interacciones,
        'total_interacciones': interacciones.count(),
    }
    return render(request, 'erp/mi_actividad.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Usuarios integrados en ERP (sin salir al CRM)
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def usuarios_erp_view(request):
    """Muestra y gestiona los usuarios del sistema dentro del layout ERP (sin salir al CRM)."""
    if get_user_role(request.user) != 'Administrador':
        messages.error(request, 'Tu rol no tiene permisos para ver ni gestionar usuarios.')
        return redirect('erp:dashboard')

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'crear_usuario':
            first_name = request.POST.get('first_name', '').strip()
            last_name = request.POST.get('last_name', '').strip()
            email = request.POST.get('email', '').strip()
            username = request.POST.get('username', '').strip() or email
            password = request.POST.get('password', '')
            password_confirmacion = request.POST.get('password_confirmacion', '')
            rol = request.POST.get('rol', 'Cliente')

            errores = []
            if not email:
                errores.append('El correo electrónico es obligatorio.')
            if User.objects.filter(username=username).exists():
                errores.append(f'El nombre de usuario «{username}» ya está registrado.')
            if User.objects.filter(email=email).exists():
                errores.append(f'El correo «{email}» ya está registrado.')
            if not password:
                errores.append('La contraseña es obligatoria.')
            elif password != password_confirmacion:
                errores.append('Las contraseñas no coinciden.')
            elif len(password) < 6:
                errores.append('La contraseña debe tener al menos 6 caracteres.')

            if rol in ['Administrador', 'Ventas', 'Logística'] and not request.user.is_superuser and not request.user.is_staff:
                errores.append('No tienes permisos para asignar roles administrativos.')

            if errores:
                for err in errores:
                    messages.error(request, err)
                return redirect('erp:usuarios')

            nuevo_u = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
            )

            if rol == 'Administrador':
                nuevo_u.is_staff = True
            elif rol == 'Ventas':
                nuevo_u.is_staff = True
                grupo_ventas, _ = Group.objects.get_or_create(name='Ventas')
                nuevo_u.groups.add(grupo_ventas)
            elif rol == 'Logística':
                nuevo_u.is_staff = True
                grupo_log, _ = Group.objects.get_or_create(name='Logistica')
                nuevo_u.groups.add(grupo_log)
            else:
                nuevo_u.is_staff = False
                Cliente.objects.update_or_create(
                    usuario=nuevo_u,
                    defaults={
                        'nombre': nuevo_u.get_full_name() or nuevo_u.username,
                        'correo': nuevo_u.email,
                        'estado': 'ACTIVO',
                    }
                )

            nuevo_u.save()
            messages.success(request, f'Usuario «{nuevo_u.username}» creado exitosamente con rol {rol}.')
            return redirect('erp:usuarios')

        elif action == 'editar_usuario':
            usuario_id = request.POST.get('usuario_id')
            usuario = get_object_or_404(User, pk=usuario_id)

            if usuario.is_staff and usuario != request.user and not request.user.is_superuser:
                messages.error(request, 'Solo el superusuario puede modificar a otro administrador.')
                return redirect('erp:usuarios')

            first_name = request.POST.get('first_name', '').strip()
            last_name = request.POST.get('last_name', '').strip()
            email = request.POST.get('email', '').strip()
            rol = request.POST.get('rol')
            password = request.POST.get('password', '').strip()
            password_confirmacion = request.POST.get('password_confirmacion', '').strip()

            if email and User.objects.filter(email=email).exclude(pk=usuario.pk).exists():
                messages.error(request, f'El correo «{email}» ya pertenece a otro usuario.')
                return redirect('erp:usuarios')

            if password:
                if password != password_confirmacion:
                    messages.error(request, 'Las contraseñas no coinciden.')
                    return redirect('erp:usuarios')
                if len(password) < 6:
                    messages.error(request, 'La contraseña debe tener al menos 6 caracteres.')
                    return redirect('erp:usuarios')
                usuario.set_password(password)

            usuario.first_name = first_name
            usuario.last_name = last_name
            if email:
                usuario.email = email

            if request.user.is_superuser and rol and usuario != request.user:
                usuario.groups.clear()
                if rol == 'Administrador':
                    usuario.is_staff = True
                elif rol == 'Ventas':
                    usuario.is_staff = True
                    grupo_ventas, _ = Group.objects.get_or_create(name='Ventas')
                    usuario.groups.add(grupo_ventas)
                elif rol == 'Logística':
                    usuario.is_staff = True
                    grupo_log, _ = Group.objects.get_or_create(name='Logistica')
                    usuario.groups.add(grupo_log)
                elif rol == 'Cliente':
                    usuario.is_staff = False
                    Cliente.objects.update_or_create(
                        usuario=usuario,
                        defaults={
                            'nombre': usuario.get_full_name() or usuario.username,
                            'correo': usuario.email,
                            'estado': 'ACTIVO' if usuario.is_active else 'INACTIVO',
                        }
                    )

            usuario.save()
            messages.success(request, f'Usuario «{usuario.username}» actualizado correctamente.')
            return redirect('erp:usuarios')

        elif action == 'toggle_activo':
            usuario_id = request.POST.get('usuario_id')
            usuario = get_object_or_404(User, pk=usuario_id)

            if usuario == request.user:
                messages.error(request, 'No puedes desactivar tu propia cuenta.')
                return redirect('erp:usuarios')

            usuario.is_active = not usuario.is_active
            usuario.save(update_fields=['is_active'])
            estado_txt = 'activado' if usuario.is_active else 'desactivado'
            messages.success(request, f'Usuario «{usuario.username}» {estado_txt}.')
            return redirect('erp:usuarios')

        elif action == 'eliminar_usuario':
            if not request.user.is_superuser:
                messages.error(request, 'Solo el superusuario puede eliminar usuarios.')
                return redirect('erp:usuarios')

            usuario_id = request.POST.get('usuario_id')
            usuario = get_object_or_404(User, pk=usuario_id)

            if usuario == request.user:
                messages.error(request, 'No puedes eliminar tu propia cuenta.')
                return redirect('erp:usuarios')

            username_del = usuario.username
            usuario.delete()
            messages.success(request, f'Usuario «{username_del}» eliminado correctamente.')
            return redirect('erp:usuarios')

    usuarios_list = list(User.objects.all().order_by('id'))
    for u in usuarios_list:
        if u.is_superuser:
            u.computed_role = 'Super Admin'
            u.role_badge_class = 'bg-rose-50 text-rose-700 border-rose-200'
        elif u.groups.filter(name='Ventas').exists():
            u.computed_role = 'Ventas'
            u.role_badge_class = 'bg-blue-50 text-blue-700 border-blue-200'
        elif u.groups.filter(name='Logistica').exists():
            u.computed_role = 'Logística'
            u.role_badge_class = 'bg-emerald-50 text-emerald-700 border-emerald-200'
        elif u.is_staff:
            u.computed_role = 'Administrador'
            u.role_badge_class = 'bg-purple-50 text-purple-700 border-purple-200'
        else:
            u.computed_role = 'Cliente'
            u.role_badge_class = 'bg-slate-50 text-slate-700 border-slate-200'

    total_usuarios = len(usuarios_list)
    usuarios_activos = sum(1 for u in usuarios_list if u.is_active)
    usuarios_inactivos = sum(1 for u in usuarios_list if not u.is_active)
    administradores = sum(1 for u in usuarios_list if u.is_staff or u.is_superuser)

    ctx = {
        'page_title': 'Usuarios',
        'active_page': 'usuarios',
        'usuarios': usuarios_list,
        'total_usuarios': total_usuarios,
        'usuarios_activos': usuarios_activos,
        'usuarios_inactivos': usuarios_inactivos,
        'administradores': administradores,
        'puede_crear_administradores': request.user.is_superuser,
    }
    return render(request, 'erp/usuarios.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Dashboard
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def dashboard_view(request):
    estados_activos = ['COMPLETADA', 'PROCESANDO']

    ventas_totales = (
        OrdenCliente.objects
        .filter(estado__in=estados_activos)
        .aggregate(t=Sum('total'))['t'] or 0
    )
    ordenes_count       = OrdenCliente.objects.count()
    clientes_activos    = Cliente.objects.filter(estado='ACTIVO').count()
    productos_vendidos  = (
        DetalleOrdenCliente.objects
        .filter(orden__estado__in=estados_activos)
        .aggregate(t=Sum('cantidad'))['t'] or 0
    )

    ventas_por_mes  = _ventas_por_mes(6)
    top_productos   = list(_top_productos(5))
    ordenes_recientes = OrdenCliente.objects.select_related('cliente').order_by('-creado_en')[:8]

    ctx = {
        'page_title':       'Dashboard ERP',
        'active_page':      'dashboard',
        'ventas_totales':   ventas_totales,
        'ordenes_count':    ordenes_count,
        'clientes_activos': clientes_activos,
        'productos_vendidos': productos_vendidos,
        'ventas_por_mes':   json.dumps(ventas_por_mes),
        'top_productos':    top_productos,
        'ordenes_recientes': ordenes_recientes,
    }
    return render(request, 'erp/dashboard.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Listado de órdenes
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def ordenes_view(request):
    qs = OrdenCliente.objects.select_related('cliente').order_by('-creado_en')
    q  = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '').strip()

    if q:
        qs = qs.filter(Q(folio__icontains=q) | Q(cliente__nombre__icontains=q))
    if estado:
        qs = qs.filter(estado=estado)

    ctx = {
        'page_title': 'Órdenes de Clientes',
        'active_page': 'ordenes',
        'ordenes': qs,
        'q': q,
        'estado_filtro': estado,
        'estados': OrdenCliente.ESTADOS,
    }
    return render(request, 'erp/ordenes.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Nueva orden – paso 1: seleccionar cliente
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def nueva_orden_paso1_view(request):
    cliente_id_param = request.GET.get('cliente_id')
    if cliente_id_param:
        try:
            c = Cliente.objects.get(pk=int(cliente_id_param))
            request.session['erp_orden_cliente_id'] = c.pk
            request.session['erp_orden_items'] = []
            return redirect('erp:nueva_orden_paso2')
        except (Cliente.DoesNotExist, ValueError):
            pass

    if request.method == 'POST':
        cliente_id = request.POST.get('cliente_id')
        if cliente_id:
            request.session['erp_orden_cliente_id'] = int(cliente_id)
            # Reset items when restarting
            request.session['erp_orden_items'] = []
            return redirect('erp:nueva_orden_paso2')

    q        = request.GET.get('q', '').strip()
    clientes = Cliente.objects.filter(estado='ACTIVO').order_by('nombre')
    if q:
        clientes = clientes.filter(Q(nombre__icontains=q) | Q(correo__icontains=q) | Q(telefono__icontains=q))

    ctx = {
        'page_title':  'Nueva Orden – Paso 1',
        'active_page': 'nueva_orden',
        'clientes':    clientes,
        'q':           q,
    }
    return render(request, 'erp/nueva_orden_paso1.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Nueva orden – paso 2: agregar productos
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def nueva_orden_paso2_view(request):
    cliente_id = request.session.get('erp_orden_cliente_id')
    if not cliente_id:
        return redirect('erp:nueva_orden_paso1')

    cliente = get_object_or_404(Cliente, pk=cliente_id)

    if request.method == 'POST':
        # Build items list from posted form data
        producto_ids = request.POST.getlist('producto_id')
        cantidades   = request.POST.getlist('cantidad')
        items = []
        for pid, qty in zip(producto_ids, cantidades):
            try:
                qty_int = int(qty)
                if qty_int > 0:
                    items.append({'producto_id': int(pid), 'cantidad': qty_int})
            except (ValueError, TypeError):
                pass
        if items:
            request.session['erp_orden_items'] = items
            return redirect('erp:nueva_orden_paso3')

    q        = request.GET.get('q', '').strip()
    productos = Producto.objects.order_by('nombre')
    if q:
        productos = productos.filter(Q(nombre__icontains=q) | Q(categoria__icontains=q))

    ctx = {
        'page_title':  'Nueva Orden – Paso 2',
        'active_page': 'nueva_orden',
        'cliente':     cliente,
        'productos':   productos,
        'q':           q,
    }
    return render(request, 'erp/nueva_orden_paso2.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Nueva orden – paso 3: resumen y confirmación
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def nueva_orden_paso3_view(request):
    cliente_id = request.session.get('erp_orden_cliente_id')
    items      = request.session.get('erp_orden_items', [])

    if not cliente_id or not items:
        return redirect('erp:nueva_orden_paso1')

    cliente = get_object_or_404(Cliente, pk=cliente_id)

    # Build summary lines
    lineas = []
    for item in items:
        try:
            prod = Producto.objects.get(pk=item['producto_id'])
            qty  = item['cantidad']
            lineas.append({
                'producto':        prod,
                'cantidad':        qty,
                'precio_unitario': prod.precio,
                'subtotal':        prod.precio * qty,
            })
        except Producto.DoesNotExist:
            pass

    total = sum(l['subtotal'] for l in lineas)

    if request.method == 'POST':
        notas = request.POST.get('notas', '')

        # ── Validación de stock antes de confirmar ───────────────────────────
        errores_stock = []
        for linea in lineas:
            prod = linea['producto']
            qty  = linea['cantidad']
            if qty > prod.stock:
                errores_stock.append(
                    f"⚠️ «{prod.nombre}»: solicitaste {qty} unidades pero solo hay {prod.stock} en existencia."
                )

        if errores_stock:
            for msg in errores_stock:
                messages.error(request, msg)
            ctx = {
                'page_title':  'Nueva Orden – Paso 3',
                'active_page': 'nueva_orden',
                'cliente':     cliente,
                'lineas':      lineas,
                'total':       total,
            }
            return render(request, 'erp/nueva_orden_paso3.html', ctx)
        # ─────────────────────────────────────────────────────────────────────

        # Create order
        orden = OrdenCliente.objects.create(
            cliente=cliente,
            total=total,
            notas=notas,
            estado='PROCESANDO',
        )

        # Create detail lines
        for linea in lineas:
            DetalleOrdenCliente.objects.create(
                orden=orden,
                producto=linea['producto'],
                cantidad=linea['cantidad'],
                precio_unitario=linea['precio_unitario'],
            )

        # Process: create movements + update stock + mark COMPLETADA (asociado al usuario)
        orden.procesar_orden(usuario=request.user)

        # Clear session
        request.session.pop('erp_orden_cliente_id', None)
        request.session.pop('erp_orden_items', None)

        return redirect('erp:orden_exito', pk=orden.pk)

    ctx = {
        'page_title':  'Nueva Orden – Paso 3',
        'active_page': 'nueva_orden',
        'cliente':     cliente,
        'lineas':      lineas,
        'total':       total,
    }
    return render(request, 'erp/nueva_orden_paso3.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Orden exitosa
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def orden_exito_view(request, pk):
    orden = get_object_or_404(OrdenCliente.objects.select_related('cliente'), pk=pk)
    ctx = {
        'page_title':  f'Orden {orden.folio} – Éxito',
        'active_page': 'ordenes',
        'orden':       orden,
    }
    return render(request, 'erp/orden_exito.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Detalle de orden
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def orden_detalle_view(request, pk):
    orden = get_object_or_404(
        OrdenCliente.objects.select_related('cliente').prefetch_related('detalles__producto'),
        pk=pk,
    )
    ctx = {
        'page_title':  f'Orden {orden.folio}',
        'active_page': 'ordenes',
        'orden':       orden,
    }
    return render(request, 'erp/orden_detalle.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Nivel ERP
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def nivel_erp_view(request):
    if get_user_role(request.user) != 'Administrador':
        messages.warning(request, 'El módulo de Nivel ERP es exclusivo para el Administrador.')
        return redirect('erp:dashboard')

    ctx = {
        'page_title':  'Nivel de Implementación ERP',
        'active_page': 'nivel_erp',
    }
    return render(request, 'erp/nivel_erp.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Reportes ERP
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def reportes_erp_view(request):
    estados_activos = ['COMPLETADA', 'PROCESANDO']

    ventas_totales = (
        OrdenCliente.objects
        .filter(estado__in=estados_activos)
        .aggregate(t=Sum('total'))['t'] or 0
    )
    ordenes_count      = OrdenCliente.objects.count()
    clientes_activos   = Cliente.objects.filter(estado='ACTIVO').count()
    productos_vendidos = (
        DetalleOrdenCliente.objects
        .filter(orden__estado__in=estados_activos)
        .aggregate(t=Sum('cantidad'))['t'] or 0
    )

    ventas_por_mes = _ventas_por_mes(6)
    top_productos  = list(_top_productos(5))

    # Inventory rotation data based on stock levels
    total_prod = Producto.objects.count() or 1
    alta  = Producto.objects.filter(stock__gt=50).count()
    media = Producto.objects.filter(stock__gt=10, stock__lte=50).count()
    baja  = Producto.objects.filter(stock__lte=10).count()

    ctx = {
        'page_title':          'Reportes ERP',
        'active_page':         'reportes',
        'ventas_totales':      ventas_totales,
        'ordenes_count':       ordenes_count,
        'clientes_activos':    clientes_activos,
        'productos_vendidos':  productos_vendidos,
        'ventas_por_mes':      json.dumps(ventas_por_mes),
        'top_productos':       top_productos,
        'rotacion_alta':       alta,
        'rotacion_media':      media,
        'rotacion_baja':       baja,
    }
    return render(request, 'erp/reportes.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Panel por roles
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def panel_roles_view(request):
    if not request.user.is_superuser:
        messages.warning(request, 'Solo el super administrador tiene acceso a Configuración / Roles.')
        return redirect('erp:dashboard')

    # Opciones de menú según tabla oficial de roles (Panel por rol dinámico)
    admin_menu = [
        'Inicio', 'Clientes (CRM)', 'Productos (SCM)', 'Inventario (SCM)',
        'Órdenes (ERP)', 'Reportes', 'Nivel ERP', 'Usuarios', 'Configuración'
    ]
    ventas_menu = [
        'Inicio', 'Clientes (CRM)', 'Productos (SCM)', 'Órdenes (ERP)',
        'Reportes', 'Mi actividad'
    ]
    ventas_no_menu = [
        'Inventario (SCM)', 'Nivel ERP', 'Usuarios', 'Configuración'
    ]
    logistica_menu = [
        'Inicio', 'Productos (SCM)', 'Inventario (SCM)', 'Órdenes (ERP)',
        'Reportes'
    ]
    logistica_no_menu = [
        'Clientes (CRM)', 'Mi actividad', 'Nivel ERP', 'Usuarios', 'Configuración'
    ]

    access_matrix = [
        {'modulo': 'Inicio',            'admin': True,  'ventas': True,  'logistica': True},
        {'modulo': 'Clientes (CRM)',    'admin': True,  'ventas': True,  'logistica': False},
        {'modulo': 'Productos (SCM)',   'admin': True,  'ventas': True,  'logistica': True},
        {'modulo': 'Inventario (SCM)',  'admin': True,  'ventas': False, 'logistica': True},
        {'modulo': 'Órdenes (ERP)',     'admin': True,  'ventas': True,  'logistica': True},
        {'modulo': 'Reportes',          'admin': True,  'ventas': True,  'logistica': True},
        {'modulo': 'Mi actividad',      'admin': False, 'ventas': True,  'logistica': False},
        {'modulo': 'Nivel ERP',         'admin': True,  'ventas': False, 'logistica': False},
        {'modulo': 'Usuarios',          'admin': True,  'ventas': False, 'logistica': False},
        {'modulo': 'Configuración',     'admin': True,  'ventas': False, 'logistica': False},
    ]

    ctx = {
        'page_title':       'Panel por Rol',
        'active_page':      'panel_roles',
        'admin_menu':       admin_menu,
        'ventas_menu':      ventas_menu,
        'ventas_no_menu':   ventas_no_menu,
        'logistica_menu':   logistica_menu,
        'logistica_no_menu': logistica_no_menu,
        'access_matrix':    access_matrix,
    }
    return render(request, 'erp/panel_roles.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# JSON APIs
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def api_buscar_clientes_view(request):
    q       = request.GET.get('q', '').strip()
    clientes = Cliente.objects.filter(estado='ACTIVO')
    if q:
        clientes = clientes.filter(Q(nombre__icontains=q) | Q(correo__icontains=q) | Q(telefono__icontains=q))
    data = [
        {
            'id':       c.pk,
            'nombre':   c.nombre,
            'correo':   c.correo or '',
            'telefono': c.telefono or '',
            'etapa':    c.etapa_crm or '',
        }
        for c in clientes[:20]
    ]
    return JsonResponse({'clientes': data})


@login_required(login_url=LOGIN_URL)
def api_buscar_productos_view(request):
    q        = request.GET.get('q', '').strip()
    productos = Producto.objects.all()
    if q:
        productos = productos.filter(Q(nombre__icontains=q) | Q(categoria__icontains=q))
    data = [
        {
            'id':       p.pk,
            'nombre':   p.nombre,
            'precio':   float(p.precio),
            'stock':    p.stock,
            'categoria': p.categoria or '',
        }
        for p in productos[:20]
    ]
    return JsonResponse({'productos': data})


# ─────────────────────────────────────────────────────────────────────────────
# Módulo Clientes en ERP
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def clientes_view(request):
    if get_user_role(request.user) == 'Logística':
        messages.warning(request, 'El rol de Logística no tiene acceso al módulo de Clientes.')
        return redirect('erp:dashboard')

    from crm.models import sincronizar_clientes_registrados
    sincronizar_clientes_registrados()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'crear_cliente':
            nombre = request.POST.get('nombre', '').strip()
            correo = request.POST.get('correo', '').strip()
            telefono = request.POST.get('telefono', '').strip()
            etapa = request.POST.get('etapa_crm', 'PROSPECTO')
            if nombre:
                c = Cliente.objects.create(
                    nombre=nombre,
                    correo=correo,
                    telefono=telefono,
                    etapa_crm=etapa,
                    estado='ACTIVO'
                )
                messages.success(request, f"Cliente «{c.nombre}» creado con éxito en el ERP.")
            else:
                messages.error(request, "El nombre del cliente es obligatorio.")
            return redirect('erp:clientes')

        elif action == 'editar_cliente':
            cliente_id = request.POST.get('cliente_id')
            cliente = get_object_or_404(Cliente, pk=cliente_id)
            cliente.nombre = request.POST.get('nombre', cliente.nombre).strip()
            cliente.correo = request.POST.get('correo', cliente.correo).strip()
            cliente.telefono = request.POST.get('telefono', cliente.telefono).strip()
            cliente.etapa_crm = request.POST.get('etapa_crm', cliente.etapa_crm)
            cliente.estado = request.POST.get('estado', cliente.estado)
            cliente.save()
            messages.success(request, f"Cliente «{cliente.nombre}» actualizado correctamente.")
            return redirect('erp:clientes')

        elif action == 'cambiar_estado':
            cliente_id = request.POST.get('cliente_id')
            cliente = get_object_or_404(Cliente, pk=cliente_id)
            cliente.estado = 'INACTIVO' if cliente.estado == 'ACTIVO' else 'ACTIVO'
            cliente.save()
            messages.success(request, f"Estado de «{cliente.nombre}» cambiado a {cliente.estado}.")
            return redirect('erp:clientes')

    q = request.GET.get('q', '').strip()
    etapa_filtro = request.GET.get('etapa', '').strip()
    estado_filtro = request.GET.get('estado', '').strip()

    clientes_qs = Cliente.objects.annotate(
        num_ordenes=Count('ordenes_erp', distinct=True),
        total_gastado=Sum('ordenes_erp__total')
    ).order_by('-fecha_registro')

    if q:
        clientes_qs = clientes_qs.filter(
            Q(nombre__icontains=q) |
            Q(correo__icontains=q) |
            Q(telefono__icontains=q)
        )

    if etapa_filtro:
        clientes_qs = clientes_qs.filter(etapa_crm=etapa_filtro)

    if estado_filtro:
        clientes_qs = clientes_qs.filter(estado=estado_filtro)

    total_clientes = Cliente.objects.count()
    clientes_activos = Cliente.objects.filter(estado='ACTIVO').count()
    clientes_frecuentes = Cliente.objects.filter(etapa_crm='FRECUENTE').count()
    clientes_con_ordenes = OrdenCliente.objects.values('cliente').distinct().count()

    ctx = {
        'page_title': 'Clientes – ERP',
        'active_page': 'clientes',
        'clientes': clientes_qs,
        'q': q,
        'etapa_filtro': etapa_filtro,
        'estado_filtro': estado_filtro,
        'etapas': Cliente.ETAPAS,
        'estados': Cliente.ESTADOS,
        'total_clientes': total_clientes,
        'clientes_activos': clientes_activos,
        'clientes_frecuentes': clientes_frecuentes,
        'clientes_con_ordenes': clientes_con_ordenes,
    }
    return render(request, 'erp/clientes.html', ctx)


@login_required(login_url=LOGIN_URL)
def cliente_detalle_view(request, pk):
    if get_user_role(request.user) == 'Logística':
        messages.warning(request, 'El rol de Logística no tiene acceso al detalle de Clientes.')
        return redirect('erp:dashboard')

    cliente = get_object_or_404(
        Cliente.objects.annotate(
            num_ordenes=Count('ordenes_erp', distinct=True),
            total_gastado=Sum('ordenes_erp__total')
        ),
        pk=pk
    )
    ordenes = cliente.ordenes_erp.all().order_by('-creado_en')

    interacciones = []
    try:
        interacciones = cliente.interacciones.select_related('usuario').order_by('-fecha')[:10]
    except Exception:
        pass

    ctx = {
        'page_title': f'{cliente.nombre} – ERP Clientes',
        'active_page': 'clientes',
        'cliente': cliente,
        'ordenes': ordenes,
        'interacciones': interacciones,
    }
    return render(request, 'erp/cliente_detalle.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# Módulo Inventario en ERP
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def inventario_view(request):
    if get_user_role(request.user) == 'Ventas':
        messages.warning(request, 'El rol de Ventas no tiene acceso al módulo de Inventario.')
        return redirect('erp:dashboard')

    from scm.models import MovimientoInventario

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'ajustar_stock':
            prod_id = request.POST.get('producto_id')
            tipo = request.POST.get('tipo', 'ENTRADA')
            motivo = request.POST.get('motivo', 'Ajuste manual desde ERP').strip() or 'Ajuste manual desde ERP'
            notas = request.POST.get('notas', '').strip()

            try:
                cantidad = int(request.POST.get('cantidad', 1))
            except (ValueError, TypeError):
                cantidad = 0

            prod = get_object_or_404(Producto, pk=prod_id)

            if cantidad <= 0:
                messages.error(request, "La cantidad debe ser mayor a 0.")
            elif tipo == 'SALIDA' and prod.stock < cantidad:
                messages.error(request, f"Existencias insuficientes. Stock actual: {prod.stock}, solicitado: {cantidad}.")
            else:
                if tipo == 'ENTRADA':
                    prod.stock += cantidad
                else:
                    prod.stock = max(0, prod.stock - cantidad)
                prod.save(update_fields=['stock'])

                MovimientoInventario.objects.create(
                    producto=prod,
                    tipo=tipo,
                    cantidad=cantidad,
                    motivo=motivo,
                    usuario=request.user,
                    notas=notas
                )
                messages.success(request, f"Movimiento registrado: {tipo} de {cantidad} unidad(es) en «{prod.nombre}». Stock resultante: {prod.stock}.")
            return redirect('erp:inventario')

    q = request.GET.get('q', '').strip()
    categoria_filtro = request.GET.get('categoria', '').strip()
    estado_stock_filtro = request.GET.get('estado_stock', '').strip()

    productos_qs = Producto.objects.select_related('proveedor').order_by('nombre')

    if q:
        productos_qs = productos_qs.filter(
            Q(nombre__icontains=q) |
            Q(categoria__icontains=q) |
            Q(descripcion__icontains=q)
        )

    if categoria_filtro:
        productos_qs = productos_qs.filter(categoria=categoria_filtro)

    productos_list = list(productos_qs)

    if estado_stock_filtro == 'bajo':
        productos_list = [p for p in productos_list if p.stock <= p.stock_minimo and p.stock > 0]
    elif estado_stock_filtro == 'agotado':
        productos_list = [p for p in productos_list if p.stock == 0]
    elif estado_stock_filtro == 'normal':
        productos_list = [p for p in productos_list if p.stock > p.stock_minimo]

    all_prods = Producto.objects.all()
    total_productos = all_prods.count()
    bajo_stock_count = sum(1 for p in all_prods if p.stock <= p.stock_minimo and p.stock > 0)
    agotados_count = sum(1 for p in all_prods if p.stock == 0)
    unidades_totales = sum(p.stock for p in all_prods)
    valor_inventario = sum(p.stock * p.precio for p in all_prods)

    categorias = Producto.objects.values_list('categoria', flat=True).distinct()

    ctx = {
        'page_title': 'Inventario – ERP',
        'active_page': 'inventario',
        'productos': productos_list,
        'q': q,
        'categoria_filtro': categoria_filtro,
        'estado_stock_filtro': estado_stock_filtro,
        'categorias': categorias,
        'total_productos': total_productos,
        'bajo_stock_count': bajo_stock_count,
        'agotados_count': agotados_count,
        'alerta_critica_count': bajo_stock_count + agotados_count,
        'unidades_totales': unidades_totales,
        'valor_inventario': valor_inventario,
    }
    return render(request, 'erp/inventario.html', ctx)


# ─────────────────────────────────────────────────────────────────────────────
# JSON APIs adicionales
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url=LOGIN_URL)
def api_producto_movimientos_view(request, pk):
    from scm.models import MovimientoInventario
    prod = get_object_or_404(Producto, pk=pk)
    movimientos = MovimientoInventario.objects.filter(producto=prod).select_related('usuario').order_by('-fecha', '-id')[:15]
    data = [
        {
            'id': m.id,
            'tipo': m.tipo,
            'cantidad': m.cantidad,
            'motivo': m.motivo,
            'fecha': m.fecha.strftime('%Y-%m-%d') if m.fecha else '',
            'usuario': m.usuario.get_full_name() or m.usuario.username if m.usuario else 'Sistema',
            'notas': m.notas or '',
        }
        for m in movimientos
    ]
    return JsonResponse({'producto': prod.nombre, 'stock': prod.stock, 'movimientos': data})


@login_required(login_url=LOGIN_URL)
def api_cliente_detalle_view(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    ordenes = cliente.ordenes_erp.all().order_by('-creado_en')[:10]
    data_ordenes = [
        {
            'folio': o.folio,
            'fecha': o.fecha.strftime('%Y-%m-%d') if o.fecha else '',
            'total': float(o.total),
            'estado': o.estado,
            'url': f'/erp/ordenes/{o.pk}/',
        }
        for o in ordenes
    ]
    return JsonResponse({
        'id': cliente.pk,
        'nombre': cliente.nombre,
        'correo': cliente.correo or '',
        'telefono': cliente.telefono or '',
        'etapa': cliente.etapa_crm,
        'estado': cliente.estado,
        'foto_url': cliente.foto_url,
        'ordenes': data_ordenes,
    })
