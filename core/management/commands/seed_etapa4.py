from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Categoria, Impuesto, Producto, Promocion


class Command(BaseCommand):
    help = 'Inicializa categorías, IVA 16%, destacados/novedades y promoción de ejemplo para Etapa 4.'

    def handle(self, *args, **options):
        for prod in Producto.objects.all():
            nombre_cat = (prod.categoria or '').strip() or 'General'
            cat, _ = Categoria.objects.get_or_create(nombre=nombre_cat)
            if prod.categoria_rel_id != cat.id:
                prod.categoria_rel = cat
                prod.save(update_fields=['categoria_rel'])

        if not Impuesto.objects.exists():
            Impuesto.objects.create(
                nombre='IVA',
                porcentaje='16.00',
                estado='ACTIVO',
                aplica_por_defecto=True,
            )

        if not Producto.objects.filter(destacado=True).exists():
            for prod in Producto.objects.order_by('-id')[:3]:
                prod.destacado = True
                prod.save(update_fields=['destacado'])

        if not Producto.objects.filter(es_novedad=True).exists():
            for prod in Producto.objects.order_by('-id')[:3]:
                prod.es_novedad = True
                prod.save(update_fields=['es_novedad'])

        if not Promocion.objects.exists():
            hoy = timezone.localdate()
            promo = Promocion.objects.create(
                nombre='Semana del Camarón',
                descripcion='10% de descuento en especialidades seleccionadas.',
                tipo_descuento='PORCENTAJE',
                valor='10.00',
                fecha_inicio=hoy,
                fecha_fin=hoy + timedelta(days=30),
                estado='ACTIVA',
                aplica_todos=False,
            )
            promo.productos.set(Producto.objects.order_by('id')[:2])

        self.stdout.write(self.style.SUCCESS('Datos iniciales de Etapa 4 configurados correctamente.'))
