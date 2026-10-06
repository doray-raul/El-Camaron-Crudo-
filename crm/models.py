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
