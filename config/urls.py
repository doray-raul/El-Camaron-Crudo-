from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from core import views
from crm import views as crm_views

urlpatterns = [
    path('', views.home, name='home'),
    path('productos/', views.productos_view, name='productos'),
    path('ubicacion/', views.ubicacion_view, name='ubicacion'),
    path('panel-admin/', views.admin_panel_view, name='admin_panel'),
    path('registro/', views.registro, name='registro'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('politicas/', views.politicas_privacidad, name='politicas_privacidad'),
    path('carrito/', views.carrito_view, name='carrito'),
    path('pago/', views.pago_view, name='pago'),
    path('admin/pedidos/<int:pedido_id>/estado/', views.pedido_cambiar_estado_view, name='pedido_cambiar_estado'),
    path('crm/login/', crm_views.login_view, name='crm_login'),
    path('crm/logout/', crm_views.logout_view, name='crm_logout'),
    path('crm/', include('crm.urls')),
    path('scm/', include('scm.urls')),
    path('erp/', include('erp.urls')),
    # El panel es una pantalla del front; no requiere la app de administración
    # ni una base de datos.
    path('admin/', views.admin_panel_view),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
