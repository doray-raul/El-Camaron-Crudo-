from datetime import timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Max, Count
from django.utils import timezone

from core.models import Producto
from .models import Cliente, Interaccion, sincronizar_clientes_registrados
from .forms import ClienteForm, InteraccionForm, UsuarioForm


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        identificador = request.POST.get('correo', '').strip()
        password = request.POST.get('password')
        candidatos = User.objects.filter(
            Q(username__iexact=identificador)
            | Q(email__iexact=identificador)
            | Q(first_name__iexact=identificador)
        )
        usuario = authenticate(request, username=identificador, password=password)
        if usuario is None and candidatos.count() == 1:
            usuario = authenticate(
                request,
                username=candidatos.first().username,
                password=password,
            )

        if usuario is not None:
            login(request, usuario)
            return redirect('dashboard')

        messages.error(request, 'Usuario, correo o contraseña incorrectos.')

    return render(request, 'crm/login.html')


def logout_view(request):
    logout(request)
    messages.success(request, 'Sesión cerrada correctamente.')
    return redirect('home')


@login_required(login_url='/crm/login/')
def dashboard_view(request):
    sincronizar_clientes_registrados()
    clientes = Cliente.objects.filter(Q(usuario__isnull=True) | Q(usuario__is_staff=False))
    total_clientes = clientes.count()

    clientes_activos = clientes.filter(
        estado='ACTIVO'
    ).count()

    ahora = timezone.now()

    inicio_mes = ahora.replace(
        day=1,
        hour=0,
        minute=0,
        second=0,
        microsecond=0
    )

    interacciones = Interaccion.objects.filter(
        fecha__gte=inicio_mes
    ).count()

    fecha_limite = ahora - timedelta(days=30)

    clientes_con_ultima_interaccion = clientes.annotate(
        ultima_interaccion=Max('interacciones__fecha')
    )

    clientes_en_riesgo = clientes_con_ultima_interaccion.filter(
        Q(ultima_interaccion__isnull=True) |
        Q(ultima_interaccion__lt=fecha_limite)
    ).count()

    porcentaje_activos = (
        round((clientes_activos / total_clientes) * 100)
        if total_clientes > 0
        else 0
    )

    clientes_por_etapa = clientes.values(
        'etapa_crm'
        ).annotate(
            total=Count('id')
        ).order_by('-total')

    context = {
        'total_clientes': total_clientes,
        'clientes_activos': clientes_activos,
        'interacciones': interacciones,
        'clientes_en_riesgo': clientes_en_riesgo,
        'porcentaje_activos': porcentaje_activos,
        'clientes_por_etapa': list(clientes_por_etapa),
    }

    return render(request, 'crm/dashboard.html', context)


@login_required(login_url='/crm/login/')
def productos_view(request):
    query = request.GET.get('q', '').strip()
    categoria = request.GET.get('categoria', '').strip()
    productos = Producto.objects.select_related('proveedor').all()

    if query:
        productos = productos.filter(
            Q(nombre__icontains=query) |
            Q(categoria__icontains=query) |
            Q(descripcion__icontains=query)
        )

    if categoria:
        productos = productos.filter(categoria=categoria)

    categorias = Producto.objects.values_list('categoria', flat=True).distinct()

    return render(request, 'crm/productos.html', {
        'productos': productos,
        'query': query,
        'categoria_seleccionada': categoria,
        'categorias': categorias,
    })


@login_required(login_url='/crm/login/')
def clientes_view(request):
    sincronizar_clientes_registrados()
    clientes = Cliente.objects.filter(usuario__isnull=False)

    busqueda = request.GET.get('busqueda', '').strip()

    if busqueda:
        clientes = clientes.filter(
            Q(nombre__icontains=busqueda) |
            Q(correo__icontains=busqueda) |
            Q(telefono__icontains=busqueda)
        )

    etapa = request.GET.get('etapa', '')

    if etapa:
        clientes = clientes.filter(etapa_crm=etapa)

    estado = request.GET.get('estado', '')

    if estado:
        clientes = clientes.filter(estado=estado)

    context = {
        'clientes': clientes,
        'busqueda': busqueda,
        'etapa_seleccionada': etapa,
        'estado_seleccionado': estado,
    }

    return render(request, 'crm/clientes.html', context)


@login_required(login_url='/crm/login/')
def detalle_cliente_view(request, cliente_id):
    cliente = get_object_or_404(
        Cliente,
        id=cliente_id
    )

    interacciones = Interaccion.objects.filter(
        cliente=cliente
    ).select_related(
        'usuario'
    ).order_by('-fecha')

    if not request.user.is_superuser:
        interacciones = interacciones.filter(usuario=request.user)

    context = {
        'cliente': cliente,
        'interacciones': interacciones,
    }

    return render(
        request,
        'crm/detalle_cliente.html',
        context
    )


@login_required(login_url='/crm/login/')
def interacciones_view(request, cliente_id=None):
    interacciones = Interaccion.objects.select_related(
        'cliente',
        'usuario',
    ).order_by('-fecha')

    if not request.user.is_superuser:
        interacciones = interacciones.filter(usuario=request.user)

    # La pantalla general puede recibir el cliente por query string, mientras
    # que la ruta /interacciones/cliente/<id>/ lo entrega como argumento.
    cliente_id = cliente_id or request.GET.get('cliente')
    cliente = None
    if cliente_id:
        cliente = get_object_or_404(Cliente, id=cliente_id)
        interacciones = interacciones.filter(cliente=cliente)

    return render(request, 'crm/interacciones.html', {
        'interacciones': interacciones,
        'cliente_seleccionado': cliente,
    })


@login_required(login_url='/crm/login/')
def nueva_interaccion_view(request):
    cliente_id = request.GET.get('cliente') or request.POST.get('cliente')
    cliente = get_object_or_404(Cliente, id=cliente_id) if cliente_id else None

    if request.method == 'POST':
        form = InteraccionForm(request.POST)
        if form.is_valid():
            interaccion = form.save(commit=False)
            interaccion.usuario = request.user
            interaccion.save()
            messages.success(request, 'Interacción registrada correctamente.')
            return redirect('interacciones_cliente', cliente_id=interaccion.cliente_id)
    else:
        form = InteraccionForm(initial={'cliente': cliente})

    return render(request, 'crm/nueva_interaccion.html', {
        'form': form,
        'cliente_preseleccionado': cliente,
    })

@login_required(login_url='/crm/login/')
def nuevo_cliente_view(request):
    # Los clientes se crean a partir de cuentas de usuario; así se evita que
    # aparezcan registros distintos en el directorio y en interacciones.
    if request.user.is_staff:
        return redirect('nuevo_usuario')
    messages.error(request, 'Solo un administrador puede registrar clientes.')
    return redirect('dashboard')


@login_required(login_url='/crm/login/')
def editar_cliente_view(request, cliente_id):
    cliente = get_object_or_404(Cliente, id=cliente_id)

    if not request.user.is_staff and not request.user.is_superuser:
        messages.error(
            request,
            'No tienes permisos para editar clientes.'
        )
        return redirect('detalle_cliente', cliente_id=cliente.id)

    if request.method == 'POST':
        form = ClienteForm(request.POST, request.FILES, instance=cliente)

        if form.is_valid():
            cliente = form.save()
            if cliente.usuario:
                nombre, *apellidos = cliente.nombre.strip().split(maxsplit=1)
                cliente.usuario.first_name = nombre
                cliente.usuario.last_name = apellidos[0] if apellidos else ''
                cliente.usuario.email = cliente.correo
                cliente.usuario.save(update_fields=['first_name', 'last_name', 'email'])
            messages.success(
                request,
                'Cliente actualizado correctamente.'
            )
            return redirect(
                'detalle_cliente',
                cliente_id=cliente.id
            )
    else:
        form = ClienteForm(instance=cliente)

    return render(
        request,
        'crm/editar_cliente.html',
        {
            'form': form,
            'cliente': cliente,
        }
    )
    
    
@login_required(login_url='/crm/login/')
def mi_actividad_view(request):
    # Cada usuario consulta exclusivamente las interacciones que registró.
    # El campo ``usuario`` se asigna al crear la interacción, por lo que el
    # historial se conserva al cerrar sesión y volver a entrar con esa cuenta.
    interacciones = Interaccion.objects.filter(
        usuario=request.user
    ).select_related(
        'cliente',
    ).order_by('-fecha')

    context = {
        'interacciones': interacciones,
        'total_interacciones': interacciones.count(),
    }

    return render(
        request,
        'crm/mi_actividad.html',
        context
    )

@login_required(login_url='/crm/login/')
def reportes_metricas_view(request):
    ahora = timezone.now()
    fecha_limite = ahora - timedelta(days=30)

    total_clientes = Cliente.objects.count()

    clientes_activos = Cliente.objects.filter(
        estado='ACTIVO'
    ).count()

    clientes_inactivos = Cliente.objects.filter(
        estado='INACTIVO'
    ).count()

    prospectos = Cliente.objects.filter(
        etapa_crm='PROSPECTO'
    ).count()

    clientes_frecuentes = Cliente.objects.filter(
        etapa_crm='FRECUENTE'
    ).count()

    interacciones_totales = Interaccion.objects.count()

    interacciones_mes = Interaccion.objects.filter(
        fecha__gte=ahora.replace(
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0
        )
    ).count()

    clientes_con_ultima_interaccion = Cliente.objects.annotate(
        ultima_interaccion=Max('interacciones__fecha')
    )

    clientes_en_riesgo = clientes_con_ultima_interaccion.filter(
        Q(ultima_interaccion__isnull=True) |
        Q(ultima_interaccion__lt=fecha_limite)
    ).count()

    clientes_por_etapa = Cliente.objects.values(
        'etapa_crm'
    ).annotate(
        total=Count('id')
    ).order_by('-total')

    context = {
        'total_clientes': total_clientes,
        'clientes_activos': clientes_activos,
        'clientes_inactivos': clientes_inactivos,
        'prospectos': prospectos,
        'clientes_frecuentes': clientes_frecuentes,
        'interacciones_totales': interacciones_totales,
        'interacciones_mes': interacciones_mes,
        'clientes_en_riesgo': clientes_en_riesgo,
        'clientes_por_etapa': clientes_por_etapa,
    }

    return render(
        request,
        'crm/reportes_metricas.html',
        context
    )
    
@login_required(login_url='/crm/login/')
def usuarios_view(request):
    if request.user.groups.filter(name__in=['Ventas', 'Logistica']).exists():
        messages.error(request, 'Tu rol no tiene permisos para ver ni gestionar usuarios.')
        return redirect('erp:dashboard')
    if not request.user.is_staff and not request.user.is_superuser:
        messages.error(
            request,
            'No tienes permisos para acceder a esta sección.'
        )
        return redirect('dashboard')

    usuarios = User.objects.all().order_by('id')

    total_usuarios = User.objects.count()
    usuarios_activos = User.objects.filter(is_active=True).count()
    usuarios_inactivos = User.objects.filter(is_active=False).count()
    administradores = User.objects.filter(is_staff=True).count()

    context = {
        'usuarios': usuarios,
        'total_usuarios': total_usuarios,
        'usuarios_activos': usuarios_activos,
        'usuarios_inactivos': usuarios_inactivos,
        'administradores': administradores,
    }

    return render(
        request,
        'crm/usuarios.html',
        context
    )


@login_required(login_url='/crm/login/')
def nuevo_usuario_view(request):
    if request.user.groups.filter(name__in=['Ventas', 'Logistica']).exists():
        messages.error(request, 'Tu rol no tiene permisos para crear usuarios.')
        return redirect('erp:dashboard')
    if not request.user.is_staff:
        messages.error(request, 'No tienes permisos para crear usuarios.')
        return redirect('dashboard')

    if request.method == 'POST':
        form = UsuarioForm(request.POST, permitir_administrador=request.user.is_superuser,
                           requerir_contrasena=True)

        if form.is_valid():
            form.save()

            messages.success(
                request,
                'Usuario creado correctamente.'
            )
        return redirect('usuarios')
    else:
        form = UsuarioForm(permitir_administrador=request.user.is_superuser,
                           requerir_contrasena=True)

    return render(
        request,
        'crm/nuevo_usuario.html',
        {'form': form, 'puede_crear_administradores': request.user.is_superuser}
    )


@login_required(login_url='/crm/login/')
def editar_usuario_view(request, usuario_id):
    usuario = get_object_or_404(User, id=usuario_id)

    if request.user != usuario and not request.user.is_staff:
        messages.error(
            request,
            'No tienes permisos para editar este usuario.'
        )
        return redirect('dashboard')

    # Un administrador no puede modificar otra cuenta administrativa. Solo el
    # superusuario puede hacerlo, para evitar que un administrador cambie el
    # rol, contraseña o datos de otro administrador.
    if usuario.is_staff and usuario != request.user and not request.user.is_superuser:
        messages.error(
            request,
            'Solo el superusuario puede modificar a otro administrador.'
        )
        return redirect('usuarios')

    if request.method == 'POST':
        form = UsuarioForm(request.POST, instance=usuario,
                           permitir_administrador=request.user.is_superuser)

        if form.is_valid():
            usuario = form.save()
            usuario.refresh_from_db()
            messages.success(request, 'Usuario actualizado correctamente.')
            return redirect('usuarios')
    else:
        form = UsuarioForm(instance=usuario,
                           permitir_administrador=request.user.is_superuser)

    return render(
        request,
        'crm/editar_usuario.html',
        {
            'form': form,
            'usuario': usuario,
        }
    )


@login_required(login_url='/crm/login/')
def eliminar_usuario_view(request, usuario_id):
    """Solo el superusuario puede eliminar cuentas del CRM."""
    if not request.user.is_superuser:
        messages.error(request, 'Solo el superusuario puede eliminar usuarios.')
        return redirect('usuarios')

    usuario = get_object_or_404(User, id=usuario_id)
    if usuario == request.user:
        messages.error(request, 'No puedes eliminar tu propia cuenta.')
        return redirect('usuarios')

    if request.method == 'POST':
        nombre_usuario = usuario.username
        usuario.delete()
        messages.success(request, f'Usuario {nombre_usuario} eliminado correctamente.')

    return redirect('usuarios')


@login_required(login_url='/crm/login/')
def perfil_view(request):
    return render(
        request,
        'crm/perfil.html',
        {'usuario': request.user}
    )


@login_required(login_url='/crm/login/')
def editar_perfil_view(request):
    usuario = request.user

    if request.method == 'POST':
        form = UsuarioForm(
            request.POST,
            instance=usuario
        )
        form.fields.pop('es_administrador', None)

        if form.is_valid():
                usuario = form.save()
                usuario.refresh_from_db()
                messages.success(request, 'Tu perfil fue actualizado correctamente.')
        return redirect('perfil')
    else:
        form = UsuarioForm(instance=usuario)
        form.fields.pop('es_administrador', None)

    return render(
        request,
        'crm/editar_perfil.html',
        {'form': form}
    )
    
