from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0004_cliente_usuario'),
    ]

    operations = [
        migrations.AddField(
            model_name='cliente',
            name='foto',
            field=models.ImageField(blank=True, help_text='Foto del cliente en JPG, PNG o WEBP.', null=True, upload_to='clientes/'),
        ),
    ]
