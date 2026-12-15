"""Create an isolated synthetic workspace for a local product walkthrough."""
from datetime import timedelta
from hashlib import sha256
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import RequestFactory
from django.utils import timezone

from accounts.models import Member, Organization
from ledger import engine, workflow
from ledger.integrity import sha
from ledger.models import Preview

PASSWORD = "Mizan-local-demo-2026!"


class Command(BaseCommand):
    help = "Create the development-only synthetic MIZAN workspace."

    @transaction.atomic
    def handle(self, **kwargs):
        if settings.PRODUCTION:
            raise CommandError("The synthetic workspace is development-only.")
        if Organization.objects.filter(demo=True).exists():
            self.stdout.write("Synthetic workspace already exists.")
            return
        today = timezone.localdate()
        start, end = today - timedelta(days=95), today - timedelta(days=5)
        org = Organization.objects.create(name="Nakhil Trading | تجارة نخيل", demo=True)
        users = {}
        for role in ("preparer", "reviewer"):
            user = get_user_model().objects.create_user(username=f"demo-{role}", password=PASSWORD)
            Member.objects.create(org=org, user=user, role=role)
            users[role] = user
        factory = RequestFactory()

        def post(role, data):
            req = factory.post("/", data)
            req.role, req.org, req.user = role, org, users[role]
            return req

        for index, (name, mode, spent, credit) in enumerate([
            ("Wadi Food Supply | وادي للمواد الغذائية", "retro", 2_145_000, 25_000),
            ("Sahil Goods | سلع الساحل", "retro", 703_000, 10_000),
            ("Sidr Kitchen | مطبخ سدر", "stepped", 440_000, 2_400),
            ("Rimal Wholesale | رمال للجملة", "retro", 480_000, 24_000),
        ], 1):
            supplier = f"SUP-{index:03}"
            deal = workflow.create(post("preparer", dict(
                supplier=supplier, name=name, ref=f"AGR-{index:03}", clause="Schedule B § 2 / الملحق ب، البند ٢",
                start=str(start), end=str(end), deadline=str(today+timedelta(days=index*6)),
                mode=mode, threshold=["0", "100000"], rate=["1", "5"], qualified="on",
            )))
            if index == 3:
                continue
            rows = []
            for number, (kind, amount) in enumerate(
                [("purchase", spent//4), ("purchase", spent//2), ("purchase", spent-spent//4-spent//2),
                 ("credit", credit)], 2
            ):
                rows.append(dict(supplier=supplier, kind=kind, doc=f"TX-{index}-{number}", line="1",
                                 date=str(end), sku="", amount=100*amount, currency="SAR",
                                 original="", original_line="1", row=number))
            data = dict(rows=rows, count=len(rows), cutoff=str(today), control=100*(spent-credit),
                        source=sha256(f"synthetic-{index}".encode()).hexdigest(), engine=engine.VERSION)
            staged = Preview.objects.create(deal=deal, user=users["preparer"], revision=deal.revision, data=data)
            workflow.confirm(post("preparer", dict(revision=deal.revision, preview=staged.pk, token=sha(data))), deal.pk)
            if index == 2:
                for role, action, extra in [
                    ("reviewer", "approve", {}),
                    ("preparer", "submit", {}),
                    ("reviewer", "settle", dict(method="ap", date=str(today), amount="12500", ref="AP-0002")),
                ]:
                    deal.refresh_from_db()
                    workflow.act(post(role, dict(revision=deal.revision, action=action, attest="on",
                                                 note="Synthetic evidence reference / إثبات تجريبي", **extra)), deal.pk)
        self.stdout.write("Synthetic workspace created. Use demo-preparer or demo-reviewer at local sign-in.")
