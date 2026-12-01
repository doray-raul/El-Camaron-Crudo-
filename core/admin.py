from django.contrib import admin

from .models import (
    Carrito,
    CarritoDetalle,
    Categoria,
    DetallePedido,
    Impuesto,
    Pago,
    Pedido,
    Producto,
    Promocion,
)


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'activa', 'creado_en')
    list_filter = ('activa',)
    search_fields = ('nombre',)


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'categoria', 'precio', 'stock', 'disponible', 'destacado', 'es_novedad')
    list_filter = ('disponible', 'destacado', 'es_novedad', 'categoria')
    search_fields = ('nombre', 'categoria')


class DetallePedidoInline(admin.TabularInline):
    model = DetallePedido
    extra = 0
    readonly_fields = ('nombre_producto', 'precio_unitario', 'descuento_unitario', 'cantidad', 'subtotal')


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ('id', 'folio', 'nombre_cliente', 'correo', 'total', 'estado', 'creado_en')
    list_filter = ('estado',)
    search_fields = ('folio', 'nombre_cliente', 'correo')
    inlines = (DetallePedidoInline,)


@admin.register(Pago)
class PagoAdmin(admin.ModelAdmin):
    list_display = ('id', 'pedido', 'cliente', 'metodo_pago', 'monto', 'estado', 'fecha')
    list_filter = ('metodo_pago', 'estado')


@admin.register(Impuesto)
class ImpuestoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'porcentaje', 'estado', 'aplica_por_defecto')
    list_filter = ('estado', 'aplica_por_defecto')


@admin.register(Promocion)
class PromocionAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'tipo_descuento', 'valor', 'fecha_inicio', 'fecha_fin', 'estado', 'aplica_todos')
    list_filter = ('estado', 'tipo_descuento')


class CarritoDetalleInline(admin.TabularInline):
    model = CarritoDetalle
    extra = 0


@admin.register(Carrito)
class CarritoAdmin(admin.ModelAdmin):
    list_display = ('id', 'cliente', 'estado', 'actualizado_en')
    list_filter = ('estado',)
    inlines = (CarritoDetalleInline,)
