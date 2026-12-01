from django.contrib import admin

from .models import Cliente, DireccionCliente, Interaccion, MovimientoMonedero, TicketAtencion


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'correo', 'telefono', 'etapa_crm', 'estado', 'saldo_monedero')
    list_filter = ('etapa_crm', 'estado')
    search_fields = ('nombre', 'correo', 'telefono')


@admin.register(Interaccion)
class InteraccionAdmin(admin.ModelAdmin):
    list_display = ('cliente', 'tipo', 'usuario', 'fecha')
    list_filter = ('tipo',)


@admin.register(DireccionCliente)
class DireccionClienteAdmin(admin.ModelAdmin):
    list_display = ('cliente', 'alias', 'es_principal', 'creado_en')


@admin.register(MovimientoMonedero)
class MovimientoMonederoAdmin(admin.ModelAdmin):
    list_display = ('cliente', 'tipo', 'metodo_pago', 'monto', 'saldo_posterior', 'fecha')
    list_filter = ('tipo', 'metodo_pago')


@admin.register(TicketAtencion)
class TicketAtencionAdmin(admin.ModelAdmin):
    list_display = ('folio', 'cliente', 'asunto', 'estado', 'fecha')
    list_filter = ('estado',)
    search_fields = ('folio', 'asunto', 'cliente__nombre')
