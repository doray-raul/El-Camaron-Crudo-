"""
ERP Models – Órdenes de clientes integradas con CRM y SCM.
"""
from django.db import models
from django.utils import timezone


class OrdenCliente(models.Model):
    """Orden de venta generada desde el módulo ERP."""

    ESTADOS = [
        ('PENDIENTE',   'Pendiente'),
        ('PROCESANDO',  'Procesando'),
        ('COMPLETADA',  'Completada'),
        ('CANCELADA',   'Cancelada'),
    ]

    folio       = models.CharField(max_length=20, unique=True, editable=False, verbose_name='Folio')
    cliente     = models.ForeignKey(
        'crm.Cliente',
        on_delete=models.PROTECT,
        related_name='ordenes_erp',
        verbose_name='Cliente',
    )
    fecha       = models.DateField(default=timezone.now, verbose_name='Fecha')
    estado      = models.CharField(max_length=20, choices=ESTADOS, default='PENDIENTE', verbose_name='Estado')
    total       = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total')
    notas       = models.TextField(blank=True, verbose_name='Notas')
    creado_en   = models.DateTimeField(auto_now_add=True, verbose_name='Creado en')

    class Meta:
        verbose_name        = 'Orden de Cliente'
        verbose_name_plural = 'Órdenes de Clientes'
        ordering            = ['-creado_en']

    def __str__(self):
        return f'{self.folio} – {self.cliente}'

    def save(self, *args, **kwargs):
        """Auto-generate folio on first save."""
        if not self.folio:
            # Calculate next sequential number
            last = OrdenCliente.objects.order_by('-id').first()
            if last and last.folio:
                try:
                    num = int(last.folio.split('-')[1]) + 1
                except (IndexError, ValueError):
                    num = 1
            else:
                num = 1
            self.folio = f'OR-{num:03d}'
        super().save(*args, **kwargs)

    def calcular_total(self):
        """Recalculate and save total from detalles."""
        total = sum(d.subtotal for d in self.detalles.all())
        self.total = total
        self.save(update_fields=['total'])
        return total

    def procesar_orden(self, usuario=None):
        """
        Procesa la orden:
        1. Crea MovimientoInventario (SALIDA) por cada detalle con el usuario responsable (SCM).
        2. Decrementa stock en core.Producto.
        3. Registra la venta como interacción en el CRM para el seguimiento y 'Mi actividad'.
        4. Marca la orden como COMPLETADA.
        """
        from scm.models import MovimientoInventario  # late import to avoid circular deps

        for detalle in self.detalles.select_related('producto').all():
            producto = detalle.producto

            # Create outgoing inventory movement in SCM
            MovimientoInventario.objects.create(
                producto=producto,
                tipo='SALIDA',
                cantidad=detalle.cantidad,
                motivo=f'Venta – {self.folio}',
                usuario=usuario,
            )

            # Decrement stock
            producto.stock = max(0, producto.stock - detalle.cantidad)
            producto.save(update_fields=['stock'])

        # Reflejar actividad y venta en el CRM
        try:
            from crm.models import Interaccion
            Interaccion.objects.create(
                cliente=self.cliente,
                usuario=usuario,
                tipo='REUNION',
                descripcion=f'Venta concretada en ERP: Orden {self.folio} por ${self.total:.2f}.'
            )
        except Exception:
            pass

        self.estado = 'COMPLETADA'
        self.save(update_fields=['estado'])


class DetalleOrdenCliente(models.Model):
    """Línea de producto dentro de una OrdenCliente."""

    orden           = models.ForeignKey(
        OrdenCliente,
        on_delete=models.CASCADE,
        related_name='detalles',
        verbose_name='Orden',
    )
    producto        = models.ForeignKey(
        'core.Producto',
        on_delete=models.PROTECT,
        related_name='detalles_erp',
        verbose_name='Producto',
    )
    cantidad        = models.PositiveIntegerField(default=1, verbose_name='Cantidad')
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, verbose_name='Precio unitario')

    class Meta:
        verbose_name        = 'Detalle de Orden'
        verbose_name_plural = 'Detalles de Orden'

    def __str__(self):
        return f'{self.orden.folio} – {self.producto} x{self.cantidad}'

    @property
    def subtotal(self):
        """Subtotal = cantidad × precio_unitario."""
        return self.cantidad * self.precio_unitario
