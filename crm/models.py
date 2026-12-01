from decimal import Decimal
from django.core.validators import MinValueValidator
from django.db import models
from django.contrib.auth.models import User


class Cliente(models.Model):
    # Un cliente representa una cuenta registrada. Mantener la relación en el
    # perfil CRM evita que el directorio y el selector de interacciones usen
    # listas distintas.
    usuario = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='perfil_cliente',
        null=True,
        blank=True,
    )
    ETAPAS = [
        ('PROSPECTO', 'Prospecto'),
        ('ACTIVO', 'Activo'),
        ('FRECUENTE', 'Frecuente'),
        ('INACTIVO', 'Inactivo'),
    ]

    ESTADOS = [
        ('ACTIVO', 'Activo'),
        ('INACTIVO', 'Inactivo'),
    ]

    nombre = models.CharField(max_length=100)
    correo = models.EmailField(blank=True)
    telefono = models.CharField(max_length=20, blank=True)
    direccion = models.TextField(blank=True, default='')
    saldo_monedero = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(0)],
    )
    foto = models.CharField(
        max_length=255,
        default='img/Logo.jpeg',
        blank=True,
        help_text='Ruta de foto o avatar del cliente.'
    )
    etapa_crm = models.CharField(
        max_length=20,
        choices=ETAPAS,
        default='PROSPECTO'
    )
    estado = models.CharField(
        max_length=20,
        choices=ESTADOS,
        default='ACTIVO'
    )
    fecha_registro = models.DateTimeField(auto_now_add=True)

    @property
    def foto_url(self):
        if self.foto:
            f_str = str(self.foto).strip()
            if f_str.startswith('http') or f_str.startswith('/static/'):
                return f_str
            return f'/static/{f_str}'
        return '/static/img/Logo.jpeg'

    def __str__(self):
        return self.nombre


def sincronizar_clientes_registrados():
    """Garantiza un perfil CRM para cada cuenta de cliente ya existente."""
    for usuario in User.objects.filter(is_staff=False):
        Cliente.objects.get_or_create(
            usuario=usuario,
            defaults={
                'nombre': usuario.get_full_name() or usuario.username,
                'correo': usuario.email,
                'estado': 'ACTIVO' if usuario.is_active else 'INACTIVO',
            },
        )


class Interaccion(models.Model):
    TIPOS = [
        ('LLAMADA', 'Llamada'),
        ('CORREO', 'Correo'),
        ('REUNION', 'Reunión'),
    ]

    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.CASCADE,
        related_name='interacciones'
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='interacciones'
    )
    tipo = models.CharField(
        max_length=20,
        choices=TIPOS
    )
    fecha = models.DateTimeField(auto_now_add=True)
    descripcion = models.TextField()

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.cliente.nombre}'


class DireccionCliente(models.Model):
    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.CASCADE,
        related_name='direcciones',
    )
    alias = models.CharField(max_length=60, default='Casa')
    direccion = models.TextField()
    referencia = models.CharField(max_length=150, blank=True, default='')
    es_principal = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-es_principal', '-creado_en']
        verbose_name = 'Dirección de Cliente'
        verbose_name_plural = 'Direcciones de Clientes'

    def __str__(self):
        return f'{self.alias} - {self.cliente.nombre}'


class MovimientoMonedero(models.Model):
    TIPOS = [
        ('RECARGA', 'Recarga'),
        ('COMPRA', 'Compra'),
        ('AJUSTE_POS', 'Ajuste (+)'),
        ('AJUSTE_NEG', 'Ajuste (-)'),
    ]

    METODOS = [
        ('TARJETA', 'Tarjeta de crédito / débito'),
        ('PAYPAL', 'PayPal'),
        ('TRANSFERENCIA', 'Transferencia bancaria'),
        ('MONEDERO', 'Monedero'),
        ('ADMIN', 'Ajuste / Recarga manual'),
    ]

    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.CASCADE,
        related_name='movimientos_monedero',
    )
    tipo = models.CharField(max_length=20, choices=TIPOS)
    metodo_pago = models.CharField(max_length=20, choices=METODOS, default='TARJETA')
    concepto = models.CharField(max_length=180)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    saldo_anterior = models.DecimalField(max_digits=12, decimal_places=2)
    saldo_posterior = models.DecimalField(max_digits=12, decimal_places=2)
    pedido = models.ForeignKey(
        'core.Pedido',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='movimientos_monedero',
    )
    usuario_admin = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='ajustes_monedero',
    )
    notas = models.TextField(blank=True, default='')
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Movimiento de Monedero'
        verbose_name_plural = 'Movimientos de Monedero'

    def __str__(self):
        return f'{self.cliente.nombre} | {self.concepto} ({self.monto})'


class TicketAtencion(models.Model):
    ESTADOS = [
        ('ABIERTO', 'Abierto'),
        ('EN_PROCESO', 'En proceso'),
        ('RESPONDIDO', 'Respondido'),
        ('CERRADO', 'Cerrado'),
    ]

    folio = models.CharField(max_length=20, unique=True, editable=False)
    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.CASCADE,
        related_name='tickets',
    )
    pedido = models.ForeignKey(
        'core.Pedido',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='tickets',
    )
    asunto = models.CharField(max_length=150)
    mensaje = models.TextField()
    estado = models.CharField(max_length=20, choices=ESTADOS, default='ABIERTO')
    respuesta = models.TextField(blank=True, default='')
    respondido_por = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='tickets_respondidos',
    )
    fecha = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Ticket de Atención'
        verbose_name_plural = 'Tickets de Atención'

    def save(self, *args, **kwargs):
        if not self.folio:
            last = TicketAtencion.objects.order_by('-id').first()
            num = 101
            if last and last.folio:
                try:
                    num = int(last.folio.split('-')[1]) + 1
                except (IndexError, ValueError):
                    num = (last.id or 0) + 101
            while TicketAtencion.objects.filter(folio=f'T-{num}').exists():
                num += 1
            self.folio = f'T-{num}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.folio} - {self.asunto} ({self.get_estado_display()})'
