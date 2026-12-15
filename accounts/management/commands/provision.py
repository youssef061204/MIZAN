import os
import sys
from getpass import getpass
from unicodedata import category

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from accounts.models import Member, Organization


class Command(BaseCommand):
    help = "Create one dedicated account. Pass --create-org only for a new organization."

    def add_arguments(self, parser):
        parser.add_argument("--org", required=True)
        parser.add_argument("--create-org", action="store_true")
        parser.add_argument("--role", choices=dict(Member.ROLES), required=True)
        parser.add_argument("--username", required=True)

    def handle(self, **options):
        name = options["org"].strip()
        if not name or len(name) > 160 or any(category(c) in ("Cc", "Cf") for c in name):
            raise CommandError("Provide an unambiguous organization name of 1–160 characters.")
        password = os.environ.pop("MIZAN_PROVISION_PASSWORD", "")
        if not password:
            if not sys.stdin.isatty():
                raise CommandError("Use an interactive terminal or inject MIZAN_PROVISION_PASSWORD.")
            password = getpass("Password: ")
            if password != getpass("Confirm password: "):
                raise CommandError("Passwords differ.")
        if len(password) > 1024:
            raise CommandError("Password too long.")
        User = get_user_model()
        user = User(username=User.normalize_username(options["username"].strip()))
        try:
            user.full_clean(exclude=["password"])
            validate_password(password, user)
            user.set_password(password)
            with transaction.atomic():
                if options["create_org"]:
                    org = Organization.objects.create(name=name)
                else:
                    org = Organization.objects.get(name=name, demo=False)
                user.save()
                Member.objects.create(org=org, user=user, role=options["role"])
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        except Organization.DoesNotExist as exc:
            raise CommandError("No such live organization. Check the exact name or pass --create-org.") from exc
        except IntegrityError as exc:
            raise CommandError("Organization or username exists. No changes made.") from exc
        self.stdout.write(f"Created account {user.pk} in workspace {org.pk} ({options['role']})")
