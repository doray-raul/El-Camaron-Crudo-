from django.urls import path
from . import views

app_name = 'scm'

urlpatterns = [
    # 1. Inicio
    path('', views.inicio_view, name='inicio'),
    path('api/productos/', views.api_productos_view, name='api_productos'),

    # 2 & 3. Productos
    path('productos/', views.productos_view, name='productos'),
    path('productos/nuevo/', views.producto_crear_view, name='producto_crear'),
    path('productos/<int:producto_id>/editar/', views.producto_editar_view, name='producto_editar'),
    path('productos/<int:producto_id>/eliminar/', views.producto_eliminar_view, name='producto_eliminar'),

    # 4 & 5. Proveedores
    path('proveedores/', views.proveedores_view, name='proveedores'),
    path('proveedores/nuevo/', views.proveedor_crear_view, name='proveedor_crear'),
    path('proveedores/<int:proveedor_id>/editar/', views.proveedor_editar_view, name='proveedor_editar'),
    path('proveedores/<int:proveedor_id>/eliminar/', views.proveedor_eliminar_view, name='proveedor_eliminar'),

    # 6. Inventario
    path('inventario/', views.inventario_view, name='inventario'),

    # 7 & 8. Movimientos
    path('movimientos/', views.movimientos_view, name='movimientos'),
    path('movimientos/nuevo/', views.movimiento_crear_view, name='movimiento_crear'),

    # 9 & 10. Logística (Push vs Pull)
    path('logistica/', views.logistica_view, name='logistica'),

    # 11 & 12. Pedidos
    path('pedidos/', views.pedidos_view, name='pedidos'),
    path('pedidos/nuevo/', views.pedido_crear_view, name='pedido_crear'),
    path('pedidos/<int:pedido_id>/estado/', views.pedido_cambiar_estado_view, name='pedido_cambiar_estado'),

    # 13. Nivel de Madurez SCM
    path('madurez/', views.madurez_view, name='madurez'),

    # 14. Reportes SCM (Dashboard)
    path('reportes/', views.reportes_view, name='reportes'),

    # Notificaciones de stock
    path('notificaciones/', views.notificaciones_view, name='notificaciones'),
    path('notificaciones/<int:notif_id>/leida/', views.notificacion_marcar_leida_view, name='notificacion_marcar_leida'),

    # Verificación manual / forzada de PUSH
    path('verificar-push/', views.verificar_push_view, name='verificar_push'),

    # API JSON: alertas PUSH para polling del frontend
    path('api/alertas-push/', views.api_alertas_push_view, name='api_alertas_push'),
]
