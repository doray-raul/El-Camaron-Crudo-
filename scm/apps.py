from django.apps import AppConfig


class ScmConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'scm'
    verbose_name = 'Cadena de Suministros (SCM)'

    def ready(self):
        import scm.signals  # noqa

