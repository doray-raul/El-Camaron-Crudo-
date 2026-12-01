import datetime
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from core.models import Producto
from crm.models import Cliente
from erp.models import OrdenCliente, DetalleOrdenCliente


class Command(BaseCommand):
    help = 'Puebla clientes CRM y órdenes ERP con los datos del flujo de la imagen.'

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE('Iniciando poblamiento de datos ERP...'))

        # 1. Clientes CRM (con cuentas de usuario para integración total)
        clientes_data = [
            {
                'username': 'juanperez',
                'nombre': 'Juan Pérez',
                'correo': 'juan@ejemplo.com',
                'telefono': '55 1234 5678',
                'etapa_crm': 'FRECUENTE',
                'estado': 'ACTIVO',
            },
            {
                'username': 'marialopez',
                'nombre': 'María López',
                'correo': 'maria@ejemplo.com',
                'telefono': '55 8765 4321',
                'etapa_crm': 'ACTIVO',
                'estado': 'ACTIVO',
            },
            {
                'username': 'carlosruiz',
                'nombre': 'Carlos Ruiz',
                'correo': 'carlos@ejemplo.com',
                'telefono': '55 2222 3333',
                'etapa_crm': 'ACTIVO',
                'estado': 'ACTIVO',
            },
            {
                'username': 'anatorres',
                'nombre': 'Ana Torres',
                'correo': 'ana@ejemplo.com',
                'telefono': '55 4444 5555',
                'etapa_crm': 'FRECUENTE',
                'estado': 'ACTIVO',
            },
            {
                'username': 'robertomorales',
                'nombre': 'Roberto Morales',
                'correo': 'roberto@ejemplo.com',
                'telefono': '494 945 1234',
                'etapa_crm': 'PROSPECTO',
                'estado': 'ACTIVO',
            },
            {
                'username': 'sofiahernandez',
                'nombre': 'Sofía Hernández',
                'correo': 'sofia@ejemplo.com',
                'telefono': '55 9988 7766',
                'etapa_crm': 'ACTIVO',
                'estado': 'ACTIVO',
            },
        ]

        clientes_creados = {}
        for cdata in clientes_data:
            user, _ = User.objects.get_or_create(
                username=cdata['username'],
                defaults={
                    'email': cdata['correo'],
                    'first_name': cdata['nombre'].split()[0],
                    'last_name': ' '.join(cdata['nombre'].split()[1:]),
                    'is_staff': False,
                }
            )
            cliente, _ = Cliente.objects.get_or_create(
                correo=cdata['correo'],
                defaults={
                    'usuario': user,
                    'nombre': cdata['nombre'],
                    'telefono': cdata['telefono'],
                    'etapa_crm': cdata['etapa_crm'],
                    'estado': cdata['estado'],
                }
            )
            if not cliente.usuario:
                cliente.usuario = user
                cliente.save()
            clientes_creados[cdata['nombre']] = cliente

        self.stdout.write(self.style.SUCCESS(f'Clientes listos: {len(clientes_creados)}'))

        # 2. Productos de referencia
        prod_vasija = Producto.objects.filter(nombre__icontains='Vasija').first()
        prod_textil = Producto.objects.filter(nombre__icontains='Textil').first()
        prod_alebrije = Producto.objects.filter(nombre__icontains='Alebrije').first()
        prod_collar = Producto.objects.filter(nombre__icontains='Collar').first()

        productos_ref = [p for p in [prod_vasija, prod_textil, prod_alebrije, prod_collar] if p]

        # 3. Órdenes iniciales de la imagen
        ordenes_data = [
            {
                'folio': 'OR-001',
                'cliente': clientes_creados.get('Juan Pérez'),
                'fecha': datetime.date(2025, 4, 10),
                'estado': 'COMPLETADA',
                'total': Decimal('1250.00'),
                'items': [
                    {'producto': prod_vasija, 'cantidad': 5, 'precio': Decimal('150.00')},
                    {'producto': prod_textil, 'cantidad': 1, 'precio': Decimal('500.00')},
                ]
            },
            {
                'folio': 'OR-002',
                'cliente': clientes_creados.get('María López'),
                'fecha': datetime.date(2025, 4, 9),
                'estado': 'COMPLETADA',
                'total': Decimal('850.00'),
                'items': [
                    {'producto': prod_textil, 'cantidad': 2, 'precio': Decimal('300.00')},
                    {'producto': prod_collar, 'cantidad': 2, 'precio': Decimal('125.00')},
                ]
            },
            {
                'folio': 'OR-003',
                'cliente': clientes_creados.get('Carlos Ruiz'),
                'fecha': datetime.date(2025, 4, 8),
                'estado': 'PROCESANDO',
                'total': Decimal('2300.00'),
                'items': [
                    {'producto': prod_alebrije, 'cantidad': 4, 'precio': Decimal('450.00')},
                    {'producto': prod_vasija, 'cantidad': 5, 'precio': Decimal('100.00')},
                ]
            },
            {
                'folio': 'OR-004',
                'cliente': clientes_creados.get('Ana Torres'),
                'fecha': datetime.date(2025, 4, 5),
                'estado': 'COMPLETADA',
                'total': Decimal('640.00'),
                'items': [
                    {'producto': prod_collar, 'cantidad': 4, 'precio': Decimal('160.00')},
                ]
            },
        ]

        for odata in ordenes_data:
            if not odata['cliente']:
                continue
            orden, creada = OrdenCliente.objects.get_or_create(
                folio=odata['folio'],
                defaults={
                    'cliente': odata['cliente'],
                    'fecha': odata['fecha'],
                    'estado': odata['estado'],
                    'total': odata['total'],
                }
            )
            if creada:
                for it in odata['items']:
                    if it['producto']:
                        DetalleOrdenCliente.objects.create(
                            orden=orden,
                            producto=it['producto'],
                            cantidad=it['cantidad'],
                            precio_unitario=it['precio'],
                        )
                self.stdout.write(self.style.SUCCESS(f"Orden {odata['folio']} creada."))

        self.stdout.write(self.style.SUCCESS('¡Poblamiento de datos ERP completado exitosamente!'))
