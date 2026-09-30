import datetime
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from core.models import Producto
from scm.models import Proveedor, MovimientoInventario, SCMPedido, NotificacionStock
from scm.services import verificar_stock


class Command(BaseCommand):
    help = 'Puebla la base de datos con proveedores, productos, movimientos y pedidos SCM idénticos al flujo de la imagen.'

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE('Iniciando poblamiento de datos SCM...'))

        # 1. Asegurar un usuario administrador
        admin_user = User.objects.filter(is_staff=True).first()
        if not admin_user:
            admin_user = User.objects.create_superuser('admin', 'admin@ejemplo.com', 'admin123')
            self.stdout.write(self.style.SUCCESS("Superusuario 'admin' creado."))

        # 2. Proveedores (Pantalla 4 de la imagen)
        proveedores_data = [
            {
                'nombre': 'Artesanías del Sur',
                'contacto': 'Juan Pérez',
                'correo': 'juan@sur.com',
                'telefono': '55 1234 5678',
                'direccion': 'Carretera Costera Km 12, Oaxaca',
            },
            {
                'nombre': 'Textiles Oaxaqueños',
                'contacto': 'María López',
                'correo': 'maria@oax.com',
                'telefono': '55 8765 4321',
                'direccion': 'Centro Histórico #45, Oaxaca',
            },
            {
                'nombre': 'Barro y Tradición',
                'contacto': 'Carlos Ruiz',
                'correo': 'carlos@barro.com',
                'telefono': '55 2222 3333',
                'direccion': 'Av. Juárez #102, Puebla',
            },
            {
                'nombre': 'Alebrijes García',
                'contacto': 'Ana Torres',
                'correo': 'ana@alebrijes.com',
                'telefono': '55 4444 5555',
                'direccion': 'Calle Artesanos #89, Jalisco',
            },
            {
                'nombre': 'Mariscos y Congelados del Pacífico',
                'contacto': 'Roberto Morales',
                'correo': 'roberto@pacifico.com',
                'telefono': '494 945 1234',
                'direccion': 'Av. de los Mariscos #50, Jerez, Zacatecas',
            },
        ]

        prov_objs = {}
        for pdata in proveedores_data:
            prov, _ = Proveedor.objects.get_or_create(
                nombre=pdata['nombre'],
                defaults=pdata
            )
            prov_objs[prov.nombre] = prov
        self.stdout.write(self.style.SUCCESS(f"{len(prov_objs)} proveedores registrados."))

        # 3. Productos (Pantalla 2 y 10 de la imagen)
        productos_data = [
            {
                'nombre': 'Vasija de barro',
                'descripcion': 'Vasija artesanal de barro bruñido hecha a mano.',
                'categoria': 'Cerámica',
                'proveedor': prov_objs['Barro y Tradición'],
                'stock': 25,
                'stock_minimo': 10,
                'estrategia': 'PUSH',
                'costo_unitario': Decimal('35.00'),
                'precio': Decimal('90.00'),
                'imagen': 'img/Logo.jpeg',
            },
            {
                'nombre': 'Textil bordado',
                'descripcion': 'Textil tradicional con bordado a mano de alta calidad.',
                'categoria': 'Textil',
                'proveedor': prov_objs['Textiles Oaxaqueños'],
                'stock': 12,
                'stock_minimo': 10,
                'estrategia': 'PULL',
                'costo_unitario': Decimal('50.00'),
                'precio': Decimal('140.00'),
                'imagen': 'img/Producto1.jpeg',
            },
            {
                'nombre': 'Alebrije',
                'descripcion': 'Figura de madera tallada y pintada a mano con tintes naturales.',
                'categoria': 'Decoración',
                'proveedor': prov_objs['Alebrijes García'],
                'stock': 8,
                'stock_minimo': 5,
                'estrategia': 'PUSH',
                'costo_unitario': Decimal('65.00'),
                'precio': Decimal('180.00'),
                'imagen': 'img/Producto2.jpeg',
            },
            {
                'nombre': 'Collar artesanal',
                'descripcion': 'Collar de cuentas y piedras semi-preciosas engarzadas.',
                'categoria': 'Joyería',
                'proveedor': prov_objs['Artesanías del Sur'],
                'stock': 30,
                'stock_minimo': 15,
                'estrategia': 'PULL',
                'costo_unitario': Decimal('20.00'),
                'precio': Decimal('75.00'),
                'imagen': 'img/Logo.jpeg',
            },
            {
                'nombre': 'Figura de barro',
                'descripcion': 'Escultura pequeña en barro negro pulido tradicional.',
                'categoria': 'Cerámica',
                'proveedor': prov_objs['Barro y Tradición'],
                'stock': 6,          # ¡NIVEL CRÍTICO: 6 <= 10!
                'stock_minimo': 10,
                'estrategia': 'PUSH',
                'costo_unitario': Decimal('25.00'),
                'precio': Decimal('80.00'),
                'imagen': 'img/Producto1.jpeg',
            },
            {
                'nombre': 'Ceviche de Camarón',
                'descripcion': 'Fresco y picante, con nuestro toque especial de la casa.',
                'categoria': 'Mariscos',
                'proveedor': prov_objs['Mariscos y Congelados del Pacífico'],
                'stock': 4,          # ¡NIVEL CRÍTICO: 4 <= 10!
                'stock_minimo': 10,
                'estrategia': 'PUSH',
                'costo_unitario': Decimal('45.00'),
                'precio': Decimal('120.00'),
                'imagen': 'img/Logo.jpeg',
            },
            {
                'nombre': 'Camarones al Ajillo',
                'descripcion': 'Salteados con ajo y mantequilla, una delicia tradicional.',
                'categoria': 'Platillos',
                'proveedor': prov_objs['Mariscos y Congelados del Pacífico'],
                'stock': 18,
                'stock_minimo': 8,
                'estrategia': 'PUSH',
                'costo_unitario': Decimal('55.00'),
                'precio': Decimal('150.00'),
                'imagen': 'img/Producto1.jpeg',
            },
            {
                'nombre': 'Producto Fresco',
                'descripcion': 'Selección de mariscos frescos del día para cocina.',
                'categoria': 'Insumos',
                'proveedor': prov_objs['Mariscos y Congelados del Pacífico'],
                'stock': 20,
                'stock_minimo': 10,
                'estrategia': 'PULL',
                'costo_unitario': Decimal('70.00'),
                'precio': Decimal('180.00'),
                'imagen': 'img/Producto2.jpeg',
            },
        ]

        prod_objs = {}
        for pdata in productos_data:
            nombre = pdata['nombre']
            prod, created = Producto.objects.update_or_create(
                nombre=nombre,
                defaults=pdata
            )
            prod_objs[nombre] = prod
        self.stdout.write(self.style.SUCCESS(f"{len(prod_objs)} productos actualizados/creados."))

        # 4. Movimientos de inventario (Pantalla 7 de la imagen)
        hoy = timezone.now().date()
        movimientos_data = [
            {
                'producto': prod_objs['Vasija de barro'],
                'tipo': MovimientoInventario.TipoMovimiento.ENTRADA,
                'cantidad': 50,
                'motivo': 'Compra',
                'fecha': hoy - datetime.timedelta(days=11),
                'usuario': admin_user,
            },
            {
                'producto': prod_objs['Textil bordado'],
                'tipo': MovimientoInventario.TipoMovimiento.SALIDA,
                'cantidad': 5,
                'motivo': 'Pedido',
                'fecha': hoy - datetime.timedelta(days=10),
                'usuario': admin_user,
            },
            {
                'producto': prod_objs['Alebrije'],
                'tipo': MovimientoInventario.TipoMovimiento.ENTRADA,
                'cantidad': 20,
                'motivo': 'Ajuste',
                'fecha': hoy - datetime.timedelta(days=9),
                'usuario': admin_user,
            },
            {
                'producto': prod_objs['Collar artesanal'],
                'tipo': MovimientoInventario.TipoMovimiento.SALIDA,
                'cantidad': 10,
                'motivo': 'Venta',
                'fecha': hoy - datetime.timedelta(days=8),
                'usuario': admin_user,
            },
            {
                'producto': prod_objs['Figura de barro'],
                'tipo': MovimientoInventario.TipoMovimiento.ENTRADA,
                'cantidad': 30,
                'motivo': 'Compra',
                'fecha': hoy - datetime.timedelta(days=7),
                'usuario': admin_user,
            },
            {
                'producto': prod_objs['Ceviche de Camarón'],
                'tipo': MovimientoInventario.TipoMovimiento.SALIDA,
                'cantidad': 25,
                'motivo': 'Venta',
                'fecha': hoy - datetime.timedelta(days=5),
                'usuario': admin_user,
            },
            {
                'producto': prod_objs['Camarones al Ajillo'],
                'tipo': MovimientoInventario.TipoMovimiento.SALIDA,
                'cantidad': 15,
                'motivo': 'Venta',
                'fecha': hoy - datetime.timedelta(days=3),
                'usuario': admin_user,
            },
        ]

        MovimientoInventario.objects.all().delete()
        for mdata in movimientos_data:
            MovimientoInventario.objects.create(**mdata)
        self.stdout.write(self.style.SUCCESS(f"{len(movimientos_data)} movimientos registrados."))

        # 5. Pedidos SCM (Pantalla 11 de la imagen)
        pedidos_data = [
            {
                'folio': 'PC-001',
                'fecha': hoy - datetime.timedelta(days=9),
                'producto': prod_objs['Vasija de barro'],
                'proveedor': prod_objs['Vasija de barro'].proveedor,
                'cantidad': 50,
                'tipo': SCMPedido.TipoPedido.REPOSICION,
                'estado': SCMPedido.EstadoPedido.PENDIENTE,
                'notas': 'Reposición ordinaria para temporada alta.',
            },
            {
                'folio': 'PC-002',
                'fecha': hoy - datetime.timedelta(days=7),
                'producto': prod_objs['Textil bordado'],
                'proveedor': prod_objs['Textil bordado'].proveedor,
                'cantidad': 30,
                'tipo': SCMPedido.TipoPedido.REPOSICION,
                'estado': SCMPedido.EstadoPedido.EN_PROCESO,
                'notas': 'En preparación por taller artesanal.',
            },
            {
                'folio': 'PC-003',
                'fecha': hoy - datetime.timedelta(days=5),
                'producto': prod_objs['Alebrije'],
                'proveedor': prod_objs['Alebrije'].proveedor,
                'cantidad': 20,
                'tipo': SCMPedido.TipoPedido.VENTA,
                'estado': SCMPedido.EstadoPedido.SURTIDO,
                'notas': 'Entregado a conformidad en sucursal.',
            },
            {
                'folio': 'PC-004',
                'fecha': hoy - datetime.timedelta(days=3),
                'producto': prod_objs['Figura de barro'],
                'proveedor': prod_objs['Figura de barro'].proveedor,
                'cantidad': 40,
                'tipo': SCMPedido.TipoPedido.REPOSICION,
                'estado': SCMPedido.EstadoPedido.CANCELADO,
                'notas': 'Cancelado por retraso de alfarero.',
            },
        ]

        SCMPedido.objects.all().delete()
        for pdata in pedidos_data:
            SCMPedido.objects.create(**pdata)
        self.stdout.write(self.style.SUCCESS(f"{len(pedidos_data)} pedidos SCM registrados."))

        # 6. Ejecutar verificación de stock en todos los productos
        # Esto generará alertas de stock y órdenes PUSH para Figura de barro y Ceviche de Camarón!
        NotificacionStock.objects.all().delete()
        for prod in Producto.objects.all():
            verificar_stock(prod)

        notifs = NotificacionStock.objects.count()
        self.stdout.write(self.style.SUCCESS(f"Sistema de alerta evaluado: {notifs} notificaciones activas generadas."))
        self.stdout.write(self.style.SUCCESS('¡Poblamiento de datos SCM completado exitosamente!'))
