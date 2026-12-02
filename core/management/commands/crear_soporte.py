from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Crea o actualiza el usuario de soporte con acceso exclusivo al panel de tickets.'

    def handle(self, *args, **options):
        grupo_soporte, _ = Group.objects.get_or_create(name='Soporte')
        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            username='soporte',
            defaults={
                'email': 'soporte@elcamaroncrudo.local',
                'first_name': 'Soporte',
                'last_name': 'Técnico',
                'is_staff': True,
                'is_superuser': False,
                'is_active': True,
            },
        )
        user.email = 'soporte@elcamaroncrudo.local'
        user.first_name = 'Soporte'
        user.last_name = 'Técnico'
        user.is_staff = True
        user.is_superuser = False
        user.is_active = True
        user.set_password('soporte123')
        user.save()
        user.groups.set([grupo_soporte])

        action = 'creado' if created else 'actualizado'
        self.stdout.write(self.style.SUCCESS(f'Usuario de soporte {action}: soporte (grupo: Soporte)'))
