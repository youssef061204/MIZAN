import os

from django.conf import settings
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import connection

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("MIZAN_ENV", "production")
application = get_wsgi_application()

if settings.DEMO:
    from accounts.demo_store import VisitorDatabases

    call_command("migrate", interactive=False, verbosity=0)
    try:
        from vercel.cache import get_cache
        cache = get_cache(namespace="mizan-demo") if settings.ON_VERCEL else None
    except ImportError:
        cache = None
    connection.close()
    application = VisitorDatabases(
        application, connection, settings.DATABASES["default"]["NAME"], cache, secure=settings.ON_VERCEL,
    )
