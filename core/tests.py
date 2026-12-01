import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from crm.models import Cliente, Interaccion, MovimientoMonedero, TicketAtencion
from erp.models import OrdenCliente
from scm.models import MovimientoInventario

from .models import Carrito, CarritoDetalle, Impuesto, Pago, Pedido, Producto, Promocion
from .services import recargar_o_ajustar_monedero


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class Etapa4FlujoCompletoTests(TestCase):
    def setUp(self):
        self.impuesto = Impuesto.objects.create(
            nombre='IVA',
            porcentaje=Decimal('16.00'),
            estado='ACTIVO',
            aplica_por_defecto=True,
        )
        self.prod1 = Producto.objects.create(
            nombre='Ceviche Especial',
            descripcion='Ceviche fresco de camarón.',
            precio=Decimal('100.00'),
            categoria='Mariscos',
            stock=10,
            stock_minimo=2,
            estrategia='PULL',
            disponible=True,
            destacado=True,
        )
        self.prod2 = Producto.objects.create(
            nombre='Tostada Mixta',
            descripcion='Tostada crujiente.',
            precio=Decimal('50.00'),
            categoria='Platillos',
            stock=5,
            stock_minimo=1,
            estrategia='PULL',
            disponible=True,
            es_novedad=True,
        )
        self.staff = User.objects.create_user(
            username='admin_test',
            email='admin@test.com',
            password='Password123!',
            is_staff=True,
        )

    def test_auth_registro_login_perfil_y_correo_unico(self):
        resp = self.client.post(
            '/auth/registro',
            data=json.dumps({
                'nombre': 'Juan Pérez',
                'correo': 'juan@ejemplo.com',
                'contraseña': 'Password123!',
                'telefono': '4491112233',
            }),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertTrue(data['success'])

        dup = self.client.post(
            '/auth/registro',
            data=json.dumps({
                'nombre': 'Otro',
                'correo': 'juan@ejemplo.com',
                'contraseña': 'Password123!',
            }),
            content_type='application/json',
        )
        self.assertEqual(dup.status_code, 400)

        perfil_resp = self.client.get('/auth/perfil')
        self.assertEqual(perfil_resp.status_code, 200)
        self.assertEqual(perfil_resp.json()['correo'], 'juan@ejemplo.com')

        upd_resp = self.client.put(
            '/auth/perfil',
            data=json.dumps({'telefono': '4499998877', 'direccion': 'Av. Tecnológico #123'}),
            content_type='application/json',
        )
        self.assertEqual(upd_resp.status_code, 200)
        self.assertEqual(Cliente.objects.get(correo='juan@ejemplo.com').direccion, 'Av. Tecnológico #123')

    def test_catalogo_busqueda_y_filtro_json_y_html(self):
        res_json = self.client.get('/catalogo?categoria=Mariscos&buscar=Ceviche&format=json')
        self.assertEqual(res_json.status_code, 200)
        prods = res_json.json()['productos']
        self.assertEqual(len(prods), 1)
        self.assertEqual(prods[0]['nombre'], 'Ceviche Especial')

        res_html = self.client.get(f'/productos/{self.prod1.id}/')
        self.assertEqual(res_html.status_code, 200)
        self.assertContains(res_html, 'Ceviche Especial')

    def test_carrito_persistente_crud(self):
        self.client.post(
            '/auth/registro',
            data=json.dumps({
                'nombre': 'Ana López',
                'correo': 'ana@ejemplo.com',
                'contraseña': 'Password123!',
            }),
            content_type='application/json',
        )
        cliente = Cliente.objects.get(correo='ana@ejemplo.com')

        add_resp = self.client.post(
            '/carrito/agregar',
            data=json.dumps({'cliente_id': cliente.id, 'producto_id': self.prod1.id, 'cantidad': 2}),
            content_type='application/json',
        )
        self.assertEqual(add_resp.status_code, 201)
        item_id = add_resp.json()['carrito']['items'][0]['item_id']

        put_resp = self.client.put(
            f'/carrito/item/{item_id}',
            data=json.dumps({'cantidad': 3}),
            content_type='application/json',
        )
        self.assertEqual(put_resp.status_code, 200)
        self.assertEqual(put_resp.json()['carrito']['total_articulos'], 3)

        del_resp = self.client.delete(f'/carrito/vaciar/{cliente.id}')
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(del_resp.json()['carrito']['total_articulos'], 0)

    def test_checkout_con_promocion_iva_monedero_e_integracion_crm_scm_erp(self):
        hoy = timezone.localdate()
        promo = Promocion.objects.create(
            nombre='Promo 20%',
            tipo_descuento='PORCENTAJE',
            valor=Decimal('20.00'),
            fecha_inicio=hoy - timedelta(days=1),
            fecha_fin=hoy + timedelta(days=5),
            estado='ACTIVA',
        )
        promo.productos.add(self.prod1)

        self.client.post(
            '/auth/registro',
            data=json.dumps({
                'nombre': 'Carlos Ruiz',
                'correo': 'carlos@ejemplo.com',
                'contraseña': 'Password123!',
            }),
            content_type='application/json',
        )
        cliente = Cliente.objects.get(correo='carlos@ejemplo.com')

        # 1) Intento de pago con monedero sin saldo -> error 400
        fail_resp = self.client.post(
            '/pagos/procesar',
            data=json.dumps({
                'nombre': 'Carlos Ruiz',
                'email': 'carlos@ejemplo.com',
                'metodo_pago': 'MONEDERO',
                'items': [{'id': self.prod1.id, 'cantidad': 2}],
            }),
            content_type='application/json',
        )
        self.assertEqual(fail_resp.status_code, 400)

        # 2) Recargar monedero $500 y volver a pagar:
        # 2 x $100 = $200 bruto, -20% ($40) = $160 neto, +16% IVA ($25.60) = $185.60 total
        recargar_o_ajustar_monedero(cliente, Decimal('500.00'), tipo='RECARGA', metodo_pago='TARJETA')
        ok_resp = self.client.post(
            '/pagos/procesar',
            data=json.dumps({
                'nombre': 'Carlos Ruiz',
                'email': 'carlos@ejemplo.com',
                'telefono': '4490001122',
                'direccion': 'Calle Centro #10',
                'metodo_pago': 'MONEDERO',
                'items': [{'id': self.prod1.id, 'cantidad': 2}],
            }),
            content_type='application/json',
        )
        self.assertEqual(ok_resp.status_code, 201)
        payload = ok_resp.json()
        self.assertEqual(payload['total'], 185.60)
        self.assertEqual(payload['impuesto_monto'], 25.60)
        self.assertEqual(payload['saldo_monedero'], 314.40)

        self.prod1.refresh_from_db()
        self.assertEqual(self.prod1.stock, 8)
        self.assertEqual(OrdenCliente.objects.count(), 1)
        self.assertEqual(Pago.objects.count(), 1)
        self.assertEqual(MovimientoInventario.objects.filter(producto=self.prod1, tipo='SALIDA').count(), 1)
        self.assertEqual(MovimientoMonedero.objects.filter(cliente=cliente, tipo='COMPRA').count(), 1)
        self.assertTrue(Interaccion.objects.filter(cliente=cliente).exists())

        pago_get = self.client.get(f"/pagos/{payload['pago_id']}")
        self.assertEqual(pago_get.status_code, 200)

    def test_tickets_atencion_y_respuesta_admin(self):
        self.client.post(
            '/auth/registro',
            data=json.dumps({
                'nombre': 'Sofía Méndez',
                'correo': 'sofia@ejemplo.com',
                'contraseña': 'Password123!',
            }),
            content_type='application/json',
        )
        create_resp = self.client.post(
            '/atencion/ticket',
            data=json.dumps({'asunto': 'Duda sobre pedido', 'mensaje': '¿Cuánto tarda el envío?'}),
            content_type='application/json',
        )
        self.assertEqual(create_resp.status_code, 201)
        ticket_id = create_resp.json()['id']

        self.client.force_login(self.staff)
        ans_resp = self.client.put(
            f'/atencion/ticket/{ticket_id}/respuesta',
            data=json.dumps({'respuesta': 'Tarda 30 minutos aproximadamente.', 'estado': 'RESPONDIDO'}),
            content_type='application/json',
        )
        self.assertEqual(ans_resp.status_code, 200)
        ticket = TicketAtencion.objects.get(id=ticket_id)
        self.assertEqual(ticket.estado, 'RESPONDIDO')
        self.assertEqual(ticket.respuesta, 'Tarda 30 minutos aproximadamente.')

        for url in [
            '/',
            '/productos/',
            '/carrito/',
            '/pago/',
            '/panel-admin/promociones/',
            '/panel-admin/impuestos/',
            '/panel-admin/monedero/',
            '/panel-admin/tickets/',
        ]:
            self.assertEqual(self.client.get(url).status_code, 200)
