import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('core', '__first__'),
        ('crm', '__first__'),
    ]

    operations = [
        migrations.CreateModel(
            name='OrdenCliente',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('folio', models.CharField(editable=False, max_length=20, unique=True, verbose_name='Folio')),
                ('cliente', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name='ordenes_erp',
                    to='crm.cliente',
                    verbose_name='Cliente',
                )),
                ('fecha', models.DateField(default=django.utils.timezone.now, verbose_name='Fecha')),
                ('estado', models.CharField(
                    choices=[
                        ('PENDIENTE',  'Pendiente'),
                        ('PROCESANDO', 'Procesando'),
                        ('COMPLETADA', 'Completada'),
                        ('CANCELADA',  'Cancelada'),
                    ],
                    default='PENDIENTE',
                    max_length=20,
                    verbose_name='Estado',
                )),
                ('total', models.DecimalField(decimal_places=2, default=0, max_digits=12, verbose_name='Total')),
                ('notas', models.TextField(blank=True, verbose_name='Notas')),
                ('creado_en', models.DateTimeField(auto_now_add=True, verbose_name='Creado en')),
            ],
            options={
                'verbose_name': 'Orden de Cliente',
                'verbose_name_plural': 'Órdenes de Clientes',
                'ordering': ['-creado_en'],
            },
        ),
        migrations.CreateModel(
            name='DetalleOrdenCliente',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('orden', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='detalles',
                    to='erp.ordencliente',
                    verbose_name='Orden',
                )),
                ('producto', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name='detalles_erp',
                    to='core.producto',
                    verbose_name='Producto',
                )),
                ('cantidad', models.PositiveIntegerField(default=1, verbose_name='Cantidad')),
                ('precio_unitario', models.DecimalField(decimal_places=2, max_digits=10, verbose_name='Precio unitario')),
            ],
            options={
                'verbose_name': 'Detalle de Orden',
                'verbose_name_plural': 'Detalles de Orden',
            },
        ),
    ]
