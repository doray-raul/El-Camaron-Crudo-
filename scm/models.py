from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.validators import MinValueValidator


class Proveedor(models.Model):
    nombre = models.CharField(max_length=150, verbose_name='Nombre / Razón Social')
    contacto = models.CharField(max_length=100, verbose_name='Nombre del Contacto')
    correo = models.EmailField(verbose_name='Correo Electrónico')
    telefono = models.CharField(max_length=30, verbose_name='Teléfono')
    direccion = models.TextField(blank=True, default='', verbose_name='Dirección')
    activo = models.BooleanField(default=True, verbose_name='Activo')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Proveedor'
        verbose_name_plural = 'Proveedores'

    def __str__(self):
        return self.nombre


class MovimientoInventario(models.Model):
    class TipoMovimiento(models.TextChoices):
        ENTRADA = 'ENTRADA', 'Entrada'
        SALIDA = 'SALIDA', 'Salida'

    MOTIVOS_ENTRADA = [
        ('Compra', 'Compra'),
        ('Reposición', 'Reposición'),
        ('Ajuste', 'Ajuste de inventario (+)'),
        ('Devolución', 'Devolución de cliente'),
    ]

    MOTIVOS_SALIDA = [
        ('Venta', 'Venta'),
        ('Pedido', 'Pedido / Consumo'),
        ('Ajuste', 'Ajuste de inventario (-)'),
        ('Merma', 'Merma / Caducidad'),
        ('Daño', 'Daño / Rotura'),
    ]

    producto = models.ForeignKey(
        'core.Producto',
        on_delete=models.CASCADE,
        related_name='movimientos',
        verbose_name='Producto'
    )
    tipo = models.CharField(
        max_length=10,
        choices=TipoMovimiento.choices,
        default=TipoMovimiento.ENTRADA,
        verbose_name='Tipo de movimiento'
    )
    cantidad = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name='Cantidad'
    )
    motivo = models.CharField(
        max_length=80,
        default='Compra',
        verbose_name='Motivo'
    )
    fecha = models.DateField(
        default=timezone.now,
        verbose_name='Fecha'
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_inventario',
        verbose_name='Usuario responsable'
    )
    notas = models.TextField(
        blank=True,
        default='',
        verbose_name='Notas adicionales'
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-creado_en']
        verbose_name = 'Movimiento de Inventario'
        verbose_name_plural = 'Movimientos de Inventario'

    def __str__(self):
        signo = '+' if self.tipo == self.TipoMovimiento.ENTRADA else '-'
        return f'{self.fecha} - {self.producto.nombre} ({signo}{self.cantidad}) [{self.motivo}]'


class SCMPedido(models.Model):
    class TipoPedido(models.TextChoices):
        REPOSICION = 'REPOSICION', 'Reposición'
        VENTA = 'VENTA', 'Venta'
        SUMINISTRO = 'SUMINISTRO', 'Suministro'

    class EstadoPedido(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        EN_PROCESO = 'EN_PROCESO', 'En proceso'
        SURTIDO = 'SURTIDO', 'Surtido'
        CANCELADO = 'CANCELADO', 'Cancelado'

    folio = models.CharField(
        max_length=20,
        unique=True,
        verbose_name='Folio'
    )
    producto = models.ForeignKey(
        'core.Producto',
        on_delete=models.CASCADE,
        related_name='pedidos_scm',
        verbose_name='Producto'
    )
    proveedor = models.ForeignKey(
        Proveedor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='pedidos_suministro',
        verbose_name='Proveedor'
    )
    cantidad = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        verbose_name='Cantidad'
    )
    tipo = models.CharField(
        max_length=20,
        choices=TipoPedido.choices,
        default=TipoPedido.REPOSICION,
        verbose_name='Tipo'
    )
    estado = models.CharField(
        max_length=20,
        choices=EstadoPedido.choices,
        default=EstadoPedido.PENDIENTE,
        verbose_name='Estado'
    )
    fecha = models.DateField(
        default=timezone.now,
        verbose_name='Fecha'
    )
    notas = models.TextField(
        blank=True,
        default='',
        verbose_name='Notas'
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-creado_en']
        verbose_name = 'Pedido SCM'
        verbose_name_plural = 'Pedidos SCM'

    def __str__(self):
        return f'{self.folio} - {self.producto.nombre} ({self.cantidad}) [{self.get_estado_display()}]'

    @classmethod
    def generar_siguiente_folio(cls):
        import re
        max_num = 0
        for p in cls.objects.all():
            m = re.search(r'\d+', p.folio)
            if m:
                max_num = max(max_num, int(m.group()))
        max_id = cls.objects.order_by('-id').values_list('id', flat=True).first() or 0
        siguiente = max(max_num + 1, max_id + 1)
        while cls.objects.filter(folio=f'PC-{siguiente:03d}').exists():
            siguiente += 1
        return f'PC-{siguiente:03d}'


class NotificacionStock(models.Model):
    class Nivel(models.TextChoices):
        STOCK_BAJO = 'STOCK_BAJO', 'Stock bajo'
        AGOTADO = 'AGOTADO', 'Agotado'
        REPOSICION_AUTO = 'REPOSICION_AUTO', 'Reposición automática PUSH'

    producto = models.ForeignKey(
        'core.Producto',
        on_delete=models.CASCADE,
        related_name='notificaciones_stock',
        verbose_name='Producto'
    )
    titulo = models.CharField(max_length=150, verbose_name='Título')
    mensaje = models.TextField(verbose_name='Mensaje')
    nivel = models.CharField(
        max_length=25,
        choices=Nivel.choices,
        default=Nivel.STOCK_BAJO,
        verbose_name='Nivel de alerta'
    )
    leida = models.BooleanField(default=False, verbose_name='Leída')
    atendida = models.BooleanField(default=False, verbose_name='Atendida / Resuelta')
    pedido_generado = models.ForeignKey(
        SCMPedido,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificaciones_origen',
        verbose_name='Pedido de reposición generado'
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado_en']
        verbose_name = 'Notificación de Stock'
        verbose_name_plural = 'Notificaciones de Stock'

    def __str__(self):
        return f'{self.titulo} - {self.producto.nombre}'
