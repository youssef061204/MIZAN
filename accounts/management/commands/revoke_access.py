from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Deactivate a login and invalidate its password and sessions, preserving the audit actor."

    def add_arguments(self, parser):
        parser.add_argument("username")

    @transaction.atomic
    def handle(self, username, **options):
        User = get_user_model()
        try:
            user = User.objects.select_for_update().get(username=username)
        except User.DoesNotExist as exc:
            raise CommandError("Unknown username.") from exc
        user.is_active = False
        user.set_unusable_password()
        user.save(update_fields=["password", "is_active"])
        self.stdout.write(f"Deactivated account {user.pk}")
