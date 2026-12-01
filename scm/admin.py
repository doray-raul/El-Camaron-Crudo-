from django.contrib import admin
from .models import Proveedor, MovimientoInventario, SCMPedido, NotificacionStock


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'contacto', 'correo', 'telefono', 'activo', 'creado_en')
    search_fields = ('nombre', 'contacto', 'correo', 'telefono')
    list_filter = ('activo', 'creado_en')


@admin.register(MovimientoInventario)
class MovimientoInventarioAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'producto', 'tipo', 'cantidad', 'motivo', 'usuario')
    list_filter = ('tipo', 'motivo', 'fecha')
    search_fields = ('producto__nombre', 'motivo', 'usuario__username', 'notas')


@admin.register(SCMPedido)
class SCMPedidoAdmin(admin.ModelAdmin):
    list_display = ('folio', 'fecha', 'producto', 'proveedor', 'cantidad', 'tipo', 'estado')
    list_filter = ('estado', 'tipo', 'fecha')
    search_fields = ('folio', 'producto__nombre', 'proveedor__nombre')


@admin.register(NotificacionStock)
class NotificacionStockAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'producto', 'nivel', 'leida', 'atendida', 'creado_en')
    list_filter = ('nivel', 'leida', 'atendida')
    search_fields = ('titulo', 'producto__nombre', 'mensaje')
