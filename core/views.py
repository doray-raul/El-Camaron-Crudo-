import json
from decimal import Decimal

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.contrib import messages
from django.db.models import Q, Sum, F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from .models import DetallePedido, Pedido, Producto
from scm.models import MovimientoInventario, Proveedor, SCMPedido
from scm.services import registrar_movimiento, verificar_stock
from crm.models import Cliente, Interaccion


def home(request):
    for prod in Producto.objects.filter(stock__lte=F('stock_minimo'), estrategia='PUSH'):
        verificar_stock(prod)
    productos = Producto.objects.all().order_by('-id')
    return render(request, 'index.html', {'productos': productos})


def productos_view(request):
    productos = Producto.objects.all().order_by('-id')
    return render(request, 'productos.html', {'productos': productos})


def ubicacion_view(request):
    return render(request, 'ubicacion.html')


@user_passes_test(lambda user: user.is_staff, login_url='login')
def admin_panel_view(request):
    # Determinar rol del usuario para limitar la vista del panel
    user = request.user
    grupos = list(user.groups.values_list('name', flat=True))
    is_ventas = 'Ventas' in grupos
    is_logistica = 'Logistica' in grupos
    is_super = user.is_superuser or (user.is_staff and not is_ventas and not is_logistica)

    # Solo superadmin/admin evalúan stock masivamente
    if is_super:
        for prod in Producto.objects.filter(stock__lte=F('stock_minimo')):
            verificar_stock(prod)

    pedidos = Pedido.objects.prefetch_related('detalles').all()
    stock_bajo_count = Producto.objects.filter(stock__lte=F('stock_minimo')).count()
    context = {
        'total_usuarios': User.objects.count(),
        'total_productos': Producto.objects.count(),
        'total_pedidos': pedidos.count(),
        'ingresos': pedidos.filter(estado__in=[Pedido.Estado.PAGADO, Pedido.Estado.ENTREGADO]).aggregate(total=Sum('total'))['total'] or Decimal('0.00'),
        'ultimos_pedidos': pedidos[:10],
        'stock_bajo_count': stock_bajo_count,
        'total_proveedores': Proveedor.objects.count(),
        'pedidos_scm_count': SCMPedido.objects.filter(estado__in=['PENDIENTE', 'EN_PROCESO']).count(),
        'estados_pedido': Pedido.Estado.choices,
        # Rol flags para el template
        'panel_is_ventas': is_ventas,
        'panel_is_logistica': is_logistica,
        'panel_is_super': is_super,
    }
    return render(request, 'admin_panel.html', context)


@user_passes_test(lambda user: user.is_staff, login_url='login')
def pedido_cambiar_estado_view(request, pedido_id):
    pedido = get_object_or_404(Pedido, id=pedido_id)
    if request.method == 'POST':
        nuevo_estado = request.POST.get('estado')
        if nuevo_estado in Pedido.Estado.values:
            pedido.estado = nuevo_estado
            pedido.save()
            messages.success(request, f'Estado del pedido #{pedido.id} actualizado a {pedido.get_estado_display()}.')
    return redirect('admin_panel')


def login_view(request):
    if request.user.is_authenticated:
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
            destino = request.POST.get('next')
            if not destino:
                destino = 'admin_panel' if usuario.is_staff else 'home'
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
    form = UserCreationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        Cliente.objects.get_or_create(
            usuario=user,
            defaults={
                'nombre': user.get_full_name() or user.username,
                'correo': user.email,
            },
        )
        login(request, user)
        messages.success(request, '¡Cuenta creada exitosamente! Bienvenido a El Camarón Crudo.')
        return redirect('home')
    return render(request, 'registro.html', {'form': form})


def politicas_privacidad(request):
    return render(request, 'politicas.html')


def carrito_view(request):
    return render(request, 'carrito.html')


def pago_view(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body.decode('utf-8'))
        except Exception:
            return JsonResponse({'success': False, 'error': 'Formato de datos no válido.'}, status=400)

        nombre = data.get('nombre', '').strip()
        email = data.get('email', '').strip()
        telefono = data.get('telefono', '').strip()
        direccion = data.get('direccion', '').strip()
        items = data.get('items', [])

        if not items:
            return JsonResponse({'success': False, 'error': 'El carrito no contiene productos.'}, status=400)

        subtotal = Decimal('0.00')
        detalles_data = []

        for item in items:
            try:
                prod_id = int(item.get('id'))
                cant = int(item.get('cantidad', 1))
            except (ValueError, TypeError):
                continue

            if cant <= 0:
                continue

            prod = Producto.objects.filter(id=prod_id).first()
            if not prod:
                return JsonResponse({'success': False, 'error': f'Producto #{prod_id} no encontrado.'}, status=400)

            # Validación estricta: NO permitir pedir más de lo que hay en inventario
            if prod.stock <= 0:
                return JsonResponse({
                    'success': False,
                    'error': f"El producto '{prod.nombre}' se encuentra agotado actualmente."
                }, status=400)

            if cant > prod.stock:
                return JsonResponse({
                    'success': False,
                    'error': f"No es posible pedir más de lo que hay en existencia. Stock disponible de '{prod.nombre}': {prod.stock} unidad(es), y solicitaste {cant}."
                }, status=400)

            subtotal += prod.precio * cant
            detalles_data.append((prod, cant, prod.precio))

        if not detalles_data:
            return JsonResponse({'success': False, 'error': 'No se encontraron productos disponibles en el pedido.'}, status=400)

        costo_envio = Decimal('0.00')
        total = subtotal + costo_envio

        usuario = request.user if request.user.is_authenticated else None

        pedido = Pedido.objects.create(
            usuario=usuario,
            nombre_cliente=nombre or (usuario.get_full_name() if usuario else 'Cliente Mostrador'),
            correo=email or (usuario.email if usuario else 'cliente@ejemplo.com'),
            telefono=telefono,
            direccion=direccion,
            subtotal=subtotal,
            costo_envio=costo_envio,
            total=total,
            estado=Pedido.Estado.PAGADO,
        )

        nombres_resumen = []
        for prod, cant, precio in detalles_data:
            DetallePedido.objects.create(
                pedido=pedido,
                producto=prod,
                nombre_producto=prod.nombre,
                precio_unitario=precio,
                cantidad=cant,
            )
            nombres_resumen.append(f'{cant}x {prod.nombre}')

            # Descontar stock e integrar al SCM de forma transparente
            try:
                registrar_movimiento(
                    producto=prod,
                    tipo=MovimientoInventario.TipoMovimiento.SALIDA,
                    cantidad=cant,
                    motivo='Venta',
                    usuario=usuario if (usuario and usuario.is_staff) else None,
                    notas=f'Venta web - Pedido #{pedido.id}'
                )
            except Exception as e:
                # Si falla el movimiento, asegurar que el stock al menos disminuya
                prod.stock = max(0, prod.stock - cant)
                prod.save(update_fields=['stock'])

        # Integrar con CRM: sincronizar cliente y registrar interacción
        try:
            cliente = None
            if usuario:
                cliente = getattr(usuario, 'perfil_cliente', None)
            if not cliente and email:
                cliente = Cliente.objects.filter(correo__iexact=email).first()
            if not cliente and (nombre or email):
                cliente = Cliente.objects.create(
                    nombre=nombre or 'Cliente Web',
                    correo=email,
                    telefono=telefono,
                    etapa_crm='ACTIVO',
                    estado='ACTIVO'
                )
            if cliente:
                if cliente.etapa_crm == 'PROSPECTO':
                    cliente.etapa_crm = 'ACTIVO'
                elif cliente.etapa_crm == 'ACTIVO':
                    cliente.etapa_crm = 'FRECUENTE'
                cliente.save()

                Interaccion.objects.create(
                    cliente=cliente,
                    usuario=usuario if (usuario and usuario.is_staff) else None,
                    tipo='CORREO',
                    descripcion=f'Compra web confirmada - Pedido #{pedido.id} por ${total:.2f}. Artículos: {", ".join(nombres_resumen)}.'
                )
        except Exception:
            pass

        return JsonResponse({
            'success': True,
            'pedido_id': pedido.id,
            'total': float(total),
            'cliente': pedido.nombre_cliente,
            'mensaje': f'¡Pedido #{pedido.id} registrado y pagado con éxito!',
        })

    return render(request, 'pago.html')
