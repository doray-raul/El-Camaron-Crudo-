from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path

from core import api_views, forms as core_forms, views
from crm import views as crm_views

urlpatterns = [
    # Tienda pública y catálogo (Pantallas 1, 2, 3)
    path('', views.home, name='home'),
    path('productos/', views.productos_view, name='productos'),
    path('productos/<int:producto_id>/', views.producto_detalle_view, name='producto_detalle'),
    re_path(r'^catalogo/?$', views.productos_view, name='catalogo'),
    re_path(r'^catalogo/(?P<producto_id>\d+)/?$', views.producto_detalle_view, name='catalogo_detalle'),
    path('ubicacion/', views.ubicacion_view, name='ubicacion'),
    path('politicas/', views.politicas_privacidad, name='politicas_privacidad'),

    # Carrito y checkout (Pantallas 4, 5, 6, 7)
    path('carrito/', views.carrito_view, name='carrito'),
    path('pago/', views.pago_view, name='pago'),

    # Registro, login y área del cliente (Pantallas 8, 9, 10, 11, 12, 13)
    path('registro/', views.registro, name='registro'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path(
        'recuperar-contrasena/',
        auth_views.PasswordResetView.as_view(
            template_name='auth/password_reset_form.html',
            email_template_name='auth/password_reset_email.html',
            subject_template_name='auth/password_reset_subject.txt',
            form_class=core_forms.RecuperarContrasenaForm,
        ),
        name='password_reset',
    ),
    path(
        'recuperar-contrasena/enviado/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='auth/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'recuperar-contrasena/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='auth/password_reset_confirm.html',
            form_class=core_forms.RestablecerContrasenaForm,
        ),
        name='password_reset_confirm',
    ),
    path(
        'recuperar-contrasena/completado/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='auth/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('mi-perfil/', views.mi_perfil_view, name='mi_perfil'),
    path('mis-pedidos/', views.mis_pedidos_view, name='mis_pedidos'),
    path('mis-pedidos/<int:pedido_id>/', views.mi_pedido_detalle_view, name='mi_pedido_detalle'),
    path('mi-monedero/', views.mi_monedero_view, name='mi_monedero'),
    path('atencion/', views.atencion_clientes_view, name='atencion_clientes'),

    # Panel administrativo y agregados Etapa 4 (Parte C)
    path('panel-admin/', views.admin_panel_view, name='admin_panel'),
    path('panel-admin/promociones/', views.admin_promociones_view, name='admin_promociones'),
    path('panel-admin/impuestos/', views.admin_impuestos_view, name='admin_impuestos'),
    path('panel-admin/monedero/', views.admin_monedero_view, name='admin_monedero'),
    path('panel-admin/tickets/', views.admin_tickets_view, name='admin_tickets'),
    path('admin/pedidos/<int:pedido_id>/estado/', views.pedido_cambiar_estado_view, name='pedido_cambiar_estado'),
    path('admin/', views.admin_panel_view),

    # Endpoints REST Etapa 4 (4.1.1 – 4.3)
    re_path(r'^api/catalogo/?$', api_views.api_catalogo_list, name='api_catalogo'),
    re_path(r'^api/catalogo/(?P<producto_id>\d+)/?$', api_views.api_catalogo_detalle, name='api_catalogo_detalle'),

    re_path(r'^carrito/agregar/?$', api_views.api_carrito_agregar, name='api_carrito_agregar'),
    re_path(r'^carrito/mi-carrito/?$', api_views.api_mi_carrito, name='api_mi_carrito'),
    re_path(r'^carrito/sincronizar/?$', api_views.api_carrito_sincronizar, name='api_carrito_sincronizar'),
    re_path(r'^carrito/cotizar/?$', api_views.api_carrito_cotizar, name='api_carrito_cotizar'),
    re_path(r'^carrito/(?P<cliente_id>\d+)/?$', api_views.api_carrito_cliente, name='api_carrito_cliente'),
    re_path(r'^carrito/item/(?P<item_id>\d+)/?$', api_views.api_carrito_item, name='api_carrito_item'),
    re_path(r'^carrito/vaciar/(?P<cliente_id>\d+)/?$', api_views.api_carrito_vaciar, name='api_carrito_vaciar'),

    re_path(r'^pagos/procesar/?$', api_views.api_pagos_procesar, name='api_pagos_procesar'),
    re_path(r'^pagos/(?P<pago_id>\d+)/?$', api_views.api_pago_detalle, name='api_pago_detalle'),

    re_path(r'^promociones/?$', api_views.api_promociones, name='api_promociones'),
    re_path(r'^promociones/(?P<promo_id>\d+)/?$', api_views.api_promocion_detalle, name='api_promocion_detalle'),

    re_path(r'^impuestos/?$', api_views.api_impuestos, name='api_impuestos'),
    re_path(r'^impuestos/(?P<impuesto_id>\d+)/?$', api_views.api_impuesto_detalle, name='api_impuesto_detalle'),

    re_path(r'^atencion/ticket/?$', api_views.api_ticket_crear, name='api_ticket_crear'),
    re_path(r'^atencion/tickets/?$', api_views.api_tickets_lista, name='api_tickets_lista'),
    re_path(r'^atencion/ticket/(?P<ticket_id>\d+)/?$', api_views.api_ticket_detalle, name='api_ticket_detalle'),
    re_path(r'^atencion/ticket/(?P<ticket_id>\d+)/respuesta/?$', api_views.api_ticket_responder, name='api_ticket_responder'),

    re_path(r'^auth/registro/?$', api_views.api_auth_registro, name='api_auth_registro'),
    re_path(r'^auth/login/?$', api_views.api_auth_login, name='api_auth_login'),
    re_path(r'^auth/logout/?$', api_views.api_auth_logout, name='api_auth_logout'),
    re_path(r'^auth/perfil/?$', api_views.api_auth_perfil, name='api_auth_perfil'),

    # Módulos CRM, SCM, ERP existentes
    path('crm/login/', crm_views.login_view, name='crm_login'),
    path('crm/logout/', crm_views.logout_view, name='crm_logout'),
    path('crm/', include('crm.urls')),
    path('scm/', include('scm.urls')),
    path('erp/', include('erp.urls')),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
