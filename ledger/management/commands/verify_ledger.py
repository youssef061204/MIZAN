from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ledger.integrity import verify
from ledger.models import Deal


class Command(BaseCommand):
    help = "Verify stored rebate snapshots, reservations, receipts and audit events."

    def add_arguments(self, parser):
        parser.add_argument("--org", type=int, help="Restrict to this organization ID")

    def handle(self, org, **options):
        queryset = Deal.objects.all()
        if org is not None:
            queryset = queryset.filter(org_id=org)
        ids = list(queryset.values_list("pk", flat=True))
        failed = []
        for deal_id in ids:
            with transaction.atomic():
                deal = queryset.select_for_update().get(pk=deal_id)
                if not verify(deal):
                    failed.append(deal_id)
        if failed:
            raise CommandError("Verification failed for agreement IDs " + ", ".join(map(str, failed)))
        self.stdout.write(f"Verified {len(ids)} agreement(s).")
