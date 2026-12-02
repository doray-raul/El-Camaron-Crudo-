"""
Context processor para proveer el rol del usuario autenticado de forma dinámica
a todas las plantillas del sistema (Administrador, Ventas, Logística).
"""

def user_role_context(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {
            'user_role': 'Anonimo',
            'is_admin_role': False,
            'is_ventas_role': False,
            'is_logistica_role': False,
            'is_soporte_role': False,
            'is_superadmin': False,
        }

    # Determinación del rol basado en grupos o permisos de Django
    if user.is_superuser or (user.is_staff and not user.groups.filter(name__in=['Ventas', 'Logistica', 'Soporte']).exists()):
        role = 'Administrador'
    elif user.groups.filter(name='Ventas').exists():
        role = 'Ventas'
    elif user.groups.filter(name='Logistica').exists():
        role = 'Logística'
    elif user.groups.filter(name='Soporte').exists():
        role = 'Soporte'
    elif user.is_staff:
        role = 'Administrador'
    else:
        role = 'Cliente'

    return {
        'user_role': role,
        'is_admin_role': role == 'Administrador',
        'is_ventas_role': role == 'Ventas',
        'is_logistica_role': role == 'Logística',
        'is_soporte_role': role == 'Soporte',
        'is_superadmin': bool(user.is_superuser),
    }
