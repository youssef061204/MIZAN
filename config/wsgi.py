import os

from django.conf import settings
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("MIZAN_ENV", "production")
application = get_wsgi_application()

if settings.DEMO:
    call_command("migrate", interactive=False, verbosity=0)
