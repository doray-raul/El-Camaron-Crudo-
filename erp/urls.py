from django.urls import path
from . import views

app_name = 'erp'

urlpatterns = [
    # Dashboard
    path('',                            views.dashboard_view,           name='dashboard'),

    # Productos (SCM) embebidos en ERP
    path('productos/',                  views.productos_view,           name='productos'),

    # Mi Actividad (CRM) embebida en ERP
    path('mi-actividad/',               views.mi_actividad_erp_view,    name='mi_actividad'),

    # Usuarios integrados en ERP
    path('usuarios/',                   views.usuarios_erp_view,        name='usuarios'),

    # Clientes integrados en ERP
    path('clientes/',                   views.clientes_view,            name='clientes'),
    path('clientes/<int:pk>/',          views.cliente_detalle_view,     name='cliente_detalle'),

    # Inventario integrado en ERP
    path('inventario/',                 views.inventario_view,          name='inventario'),

    # Órdenes
    path('ordenes/',                    views.ordenes_view,             name='ordenes'),
    path('ordenes/<int:pk>/',           views.orden_detalle_view,       name='orden_detalle'),
    path('ordenes/nueva/paso1/',        views.nueva_orden_paso1_view,   name='nueva_orden_paso1'),
    path('ordenes/nueva/paso2/',        views.nueva_orden_paso2_view,   name='nueva_orden_paso2'),
    path('ordenes/nueva/paso3/',        views.nueva_orden_paso3_view,   name='nueva_orden_paso3'),
    path('ordenes/exito/<int:pk>/',     views.orden_exito_view,         name='orden_exito'),

    # Módulos informativos
    path('nivel-erp/',                  views.nivel_erp_view,           name='nivel_erp'),
    path('reportes/',                   views.reportes_erp_view,        name='reportes'),
    path('panel-roles/',                views.panel_roles_view,         name='panel_roles'),

    # JSON APIs
    path('api/clientes/',               views.api_buscar_clientes_view, name='api_clientes'),
    path('api/clientes/<int:pk>/',      views.api_cliente_detalle_view, name='api_cliente_detalle'),
    path('api/productos/',              views.api_buscar_productos_view, name='api_productos'),
    path('api/productos/<int:pk>/movimientos/', views.api_producto_movimientos_view, name='api_producto_movimientos'),
]
