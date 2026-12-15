from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import LoginWindow
from ledger.models import Preview
from ledger.workflow import TTL


class Command(BaseCommand):
    help = "Remove expired sessions, authentication counters and unconfirmed previews."

    def handle(self, **options):
        now = timezone.now()
        totals = {
            "sessions": Session.objects.filter(expire_date__lte=now).delete()[0],
            "windows": LoginWindow.objects.filter(expires__lte=now).delete()[0],
            "previews": Preview.objects.filter(created__lt=now - TTL).delete()[0],
        }
        self.stdout.write(" ".join(f"{k}={v}" for k, v in totals.items()))
