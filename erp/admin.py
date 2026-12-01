from django.contrib import admin
from .models import OrdenCliente, DetalleOrdenCliente


class DetalleOrdenClienteInline(admin.TabularInline):
    model   = DetalleOrdenCliente
    extra   = 0
    readonly_fields = ('subtotal',)
    fields  = ('producto', 'cantidad', 'precio_unitario', 'subtotal')


@admin.register(OrdenCliente)
class OrdenClienteAdmin(admin.ModelAdmin):
    list_display   = ('folio', 'cliente', 'fecha', 'estado', 'total', 'creado_en')
    list_filter    = ('estado', 'fecha')
    search_fields  = ('folio', 'cliente__nombre')
    readonly_fields = ('folio', 'creado_en')
    inlines        = [DetalleOrdenClienteInline]
    ordering       = ['-creado_en']


@admin.register(DetalleOrdenCliente)
class DetalleOrdenClienteAdmin(admin.ModelAdmin):
    list_display  = ('orden', 'producto', 'cantidad', 'precio_unitario')
    list_filter   = ('orden__estado',)
    search_fields = ('orden__folio', 'producto__nombre')
