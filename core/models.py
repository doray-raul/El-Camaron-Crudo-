from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Categoria(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(blank=True, default='')
    activa = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'categoría'
        verbose_name_plural = 'categorías'

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    ESTRATEGIAS = [
        ('PUSH', 'PUSH (Anticipada)'),
        ('PULL', 'PULL (Bajo demanda)'),
    ]

    nombre = models.CharField(max_length=120)
    descripcion = models.TextField()
    precio = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    imagen = models.CharField(
        max_length=255,
        default='img/Logo.jpeg',
        blank=True,
        help_text='Ruta dentro de core/static, por ejemplo img/Producto1.jpeg'
    )
    categoria = models.CharField(max_length=100, default='General')
    categoria_rel = models.ForeignKey(
        Categoria,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='productos',
        verbose_name='Categoría',
    )
    proveedor = models.ForeignKey(
        'scm.Proveedor',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='productos',
        verbose_name='Proveedor asignado'
    )
    stock = models.IntegerField(default=15, validators=[MinValueValidator(0)])
    stock_minimo = models.IntegerField(default=5, validators=[MinValueValidator(0)])
    estrategia = models.CharField(
        max_length=10,
        choices=ESTRATEGIAS,
        default='PUSH'
    )
    costo_unitario = models.DecimalField(
        max_digits=10, decimal_places=2, default=0.00, validators=[MinValueValidator(0)]
    )
    disponible = models.BooleanField(default=True)
    destacado = models.BooleanField(default=False)
    es_novedad = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'producto'
        verbose_name_plural = 'productos'

    def save(self, *args, **kwargs):
        nombre_cat = (self.categoria or '').strip() or 'General'
        if self.categoria_rel_id and not self.categoria:
            self.categoria = self.categoria_rel.nombre
        elif not self.categoria_rel_id:
            cat_obj, _ = Categoria.objects.get_or_create(nombre=nombre_cat)
            self.categoria_rel = cat_obj
            self.categoria = cat_obj.nombre
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre

    @property
    def stock_actual(self):
        return self.stock

    @property
    def estado(self):
        return 'ACTIVO' if self.disponible else 'INACTIVO'

    def obtener_promocion_activa(self):
        hoy = timezone.localdate()
        promos = (
            Promocion.objects.filter(
                estado='ACTIVA',
                fecha_inicio__lte=hoy,
                fecha_fin__gte=hoy,
            )
            .filter(models.Q(aplica_todos=True) | models.Q(productos=self))
            .distinct()
        )
        mejor_promo = None
        mejor_descuento = Decimal('0.00')
        for promo in promos:
            desc = promo.calcular_descuento(self.precio)
            if desc > mejor_descuento:
                mejor_descuento = desc
                mejor_promo = promo
        return mejor_promo, mejor_descuento

    @property
    def precio_con_promocion(self):
        _, desc = self.obtener_promocion_activa()
        return max(Decimal('0.00'), (self.precio - desc).quantize(Decimal('0.01')))

    @property
    def descuento_activo(self):
        _, desc = self.obtener_promocion_activa()
        return desc

    @property
    def imagen_url(self):
        if self.imagen:
            img_str = str(self.imagen).strip()
            if img_str.startswith('http') or img_str.startswith('/static/'):
                return img_str
            return f'/static/{img_str}'
        return '/static/img/Logo.jpeg'

    @property
    def estrategia_logistica(self):
        return self.estrategia

    @estrategia_logistica.setter
    def estrategia_logistica(self, value):
        self.estrategia = value

    @property
    def stock_bajo(self):
        return self.stock <= self.stock_minimo

    @property
    def estado_stock(self):
        if self.stock <= 0:
            return 'Agotado'
        if self.stock <= self.stock_minimo:
            return 'Stock bajo'
        return 'Normal'


class Pedido(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        PAGADO = 'PAGADO', 'Pagado'
        EN_PREPARACION = 'EN_PREPARACION', 'En preparación'
        ENTREGADO = 'ENTREGADO', 'Entregado'
        CANCELADO = 'CANCELADO', 'Cancelado'

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='pedidos')
    cliente = models.ForeignKey('crm.Cliente', null=True, blank=True, on_delete=models.SET_NULL, related_name='pedidos_tienda')
    orden_erp = models.OneToOneField('erp.OrdenCliente', null=True, blank=True, on_delete=models.SET_NULL, related_name='pedido_tienda')
    folio = models.CharField(max_length=25, blank=True, default='')
    nombre_cliente = models.CharField(max_length=150)
    correo = models.EmailField()
    telefono = models.CharField(max_length=25, blank=True)
    direccion = models.TextField(blank=True)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    descuento = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    impuesto_nombre = models.CharField(max_length=60, blank=True, default='IVA')
    impuesto_porcentaje = models.DecimalField(max_digits=5, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    impuesto_monto = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    costo_envio = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    total = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado_en']

    @property
    def codigo_orden(self):
        return self.folio or f'OR-{self.pk:05d}'

    def __str__(self):
        return f'Pedido {self.codigo_orden} - {self.nombre_cliente}'


class DetallePedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='detalles')
    producto = models.ForeignKey(Producto, null=True, blank=True, on_delete=models.SET_NULL, related_name='detalles_pedido')
    nombre_producto = models.CharField(max_length=120)
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    descuento_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = 'detalle de pedido'
        verbose_name_plural = 'detalles de pedido'

    @property
    def subtotal(self):
        return self.precio_unitario * self.cantidad

    def __str__(self):
        return f'{self.cantidad} × {self.nombre_producto}'


class Promocion(models.Model):
    TIPOS_DESCUENTO = [
        ('PORCENTAJE', 'Porcentaje (%)'),
        ('MONTO', 'Monto fijo ($)'),
    ]
    ESTADOS = [
        ('ACTIVA', 'Activa'),
        ('INACTIVA', 'Inactiva'),
    ]

    nombre = models.CharField(max_length=120)
    descripcion = models.TextField(blank=True, default='')
    tipo_descuento = models.CharField(max_length=20, choices=TIPOS_DESCUENTO, default='PORCENTAJE')
    valor = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    fecha_inicio = models.DateField(default=timezone.localdate)
    fecha_fin = models.DateField(default=timezone.localdate)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='ACTIVA')
    aplica_todos = models.BooleanField(default=False)
    productos = models.ManyToManyField(Producto, blank=True, related_name='promociones')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado_en']
        verbose_name = 'promoción'
        verbose_name_plural = 'promociones'

    def esta_vigente(self, fecha=None):
        fecha = fecha or timezone.localdate()
        return self.estado == 'ACTIVA' and self.fecha_inicio <= fecha <= self.fecha_fin

    def calcular_descuento(self, precio_base):
        if not self.esta_vigente():
            return Decimal('0.00')
        precio_base = Decimal(precio_base)
        if self.tipo_descuento == 'PORCENTAJE':
            desc = (precio_base * Decimal(self.valor)) / Decimal('100')
        else:
            desc = Decimal(self.valor)
        return min(precio_base, max(Decimal('0.00'), desc)).quantize(Decimal('0.01'))

    def __str__(self):
        return f'{self.nombre} ({self.valor}{"%" if self.tipo_descuento == "PORCENTAJE" else "$"})'


class Impuesto(models.Model):
    ESTADOS = [
        ('ACTIVO', 'Activo'),
        ('INACTIVO', 'Inactivo'),
    ]

    nombre = models.CharField(max_length=80)
    porcentaje = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    estado = models.CharField(max_length=20, choices=ESTADOS, default='ACTIVO')
    aplica_por_defecto = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-aplica_por_defecto', 'nombre']
        verbose_name = 'impuesto'
        verbose_name_plural = 'impuestos'

    @classmethod
    def obtener_activo(cls):
        imp = cls.objects.filter(estado='ACTIVO', aplica_por_defecto=True).first()
        if imp:
            return imp
        return cls.objects.filter(estado='ACTIVO').first()

    def __str__(self):
        return f'{self.nombre} ({self.porcentaje}%)'


class Carrito(models.Model):
    ESTADOS = [
        ('ACTIVO', 'Activo'),
        ('CONVERTIDO', 'Convertido'),
        ('VACIADO', 'Vaciado'),
    ]

    cliente = models.ForeignKey('crm.Cliente', on_delete=models.CASCADE, related_name='carritos')
    estado = models.CharField(max_length=20, choices=ESTADOS, default='ACTIVO')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-actualizado_en']
        verbose_name = 'carrito'
        verbose_name_plural = 'carritos'

    @property
    def total_articulos(self):
        return sum(d.cantidad for d in self.detalles.all())

    @property
    def subtotal(self):
        return sum((d.subtotal for d in self.detalles.all()), Decimal('0.00'))

    def __str__(self):
        return f'Carrito #{self.pk} - {self.cliente.nombre} ({self.estado})'


class CarritoDetalle(models.Model):
    carrito = models.ForeignKey(Carrito, on_delete=models.CASCADE, related_name='detalles')
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name='en_carritos')
    cantidad = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        unique_together = ('carrito', 'producto')
        verbose_name = 'detalle de carrito'
        verbose_name_plural = 'detalles de carrito'

    @property
    def subtotal(self):
        return self.precio_unitario * self.cantidad

    def __str__(self):
        return f'{self.cantidad} × {self.producto.nombre}'


class Pago(models.Model):
    METODOS = [
        ('TARJETA', 'Tarjeta de crédito / débito'),
        ('PAYPAL', 'PayPal'),
        ('TRANSFERENCIA', 'Transferencia bancaria'),
        ('MONEDERO', 'Monedero'),
    ]
    ESTADOS = [
        ('PENDIENTE', 'Pendiente'),
        ('PAGADO', 'Pagado'),
        ('RECHAZADO', 'Rechazado'),
        ('REEMBOLSADO', 'Reembolsado'),
    ]

    pedido = models.OneToOneField(Pedido, on_delete=models.CASCADE, related_name='pago')
    cliente = models.ForeignKey('crm.Cliente', null=True, blank=True, on_delete=models.SET_NULL, related_name='pagos')
    monto = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    metodo_pago = models.CharField(max_length=20, choices=METODOS, default='TARJETA')
    estado = models.CharField(max_length=20, choices=ESTADOS, default='PAGADO')
    referencia = models.CharField(max_length=100, blank=True, default='')
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'pago'
        verbose_name_plural = 'pagos'

    def __str__(self):
        return f'Pago #{self.pk} - {self.get_metodo_pago_display()} (${self.monto})'
