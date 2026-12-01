from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0003_producto_proveedor_producto_stock_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='producto',
            name='imagen',
            field=models.ImageField(blank=True, default='', help_text='Archivo JPG, PNG o WEBP de hasta 2 MB para el catálogo.', null=True, upload_to='productos/'),
        ),
    ]
