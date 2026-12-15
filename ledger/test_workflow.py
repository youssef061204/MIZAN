"""Financial mutation and journal tests independent of views and templates."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connection, transaction
from django.http import Http404
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import Member, Organization
from . import engine, workflow as flow
from .integrity import sha, verify
from .models import Assessment, Deal, Document, Event, Preview, Receipt


class Workspace:
    TODAY = date(2026, 3, 2)

    def setUp(self):
        super().setUp()
        self.clock = self.enterContext(patch("ledger.workflow.timezone.localdate", return_value=self.TODAY))
        self.org = Organization.objects.create(name="Fixture A")
        self.preparer = self.staff("maker", "preparer")
        self.reviewer = self.staff("checker", "reviewer")
        self.viewer = self.staff("read", "viewer")
        self.deal = self.create()

    def staff(self, username, role, org=None):
        user = get_user_model().objects.create_user(username)
        return Member.objects.create(user=user, org=org or self.org, role=role)

    @staticmethod
    def post(member, **data):
        request = RequestFactory().post("/", data)
        request.user, request.org, request.role = member.user, member.org, member.role
        return request

    def create(self, member=None, **changes):
        data = dict(supplier="SUP", ref="A1", name="Fixture Supplier", clause="Section 12",
                    start="2026-01-01", end="2026-01-31", deadline="2026-03-31",
                    qualified="on", mode="retro", threshold=["0"], rate=["10"])
        return flow.create(self.post(member or self.preparer, **(data | changes)))

    def preview(self, deal=None, member=None, **changes):
        deal, member = deal or self.deal, member or self.preparer
        line = dict(row=2, supplier=deal.supplier, doc="INV1", kind="purchase",
                    date=deal.terms["start"], currency="SAR", amount=100_000)
        rows = changes.pop("rows", [line])
        data = dict(engine=engine.VERSION, source=sha(rows), cutoff="2026-02-28",
                    control=100_000, count=len(rows), rows=rows) | changes
        preview, _ = Preview.objects.update_or_create(
            deal=deal, user=member.user, defaults={"revision": deal.revision, "data": data})
        return self.post(member, revision=deal.revision, preview=preview.pk, token=sha(data), note="AP tie-out")

    def confirm(self, deal=None, **changes):
        deal = deal or self.deal
        flow.confirm(self.preview(deal, **changes), deal.pk)
        deal.refresh_from_db()
        self.assertTrue(verify(deal))
        return deal.active

    def request(self, action, member=None, **changes):
        member = member or (self.preparer if action in {"submit", "void"} else self.reviewer)
        data = dict(action=action, revision=self.deal.revision, note="Proof 82", attest="on")
        if action == "settle":
            data.update(method="ap", amount="100", date=str(self.TODAY), ref="AP1")
        return self.post(member, **(data | changes))

    def act(self, action, **changes):
        flow.act(self.request(action, **changes), self.deal.pk)
        self.deal.refresh_from_db()
        self.assertTrue(verify(self.deal))

    def send(self):
        self.confirm()
        self.act("approve")
        self.act("submit")
        self.assertEqual((self.deal.state, self.deal.balance), ("sent", 10_000))


class WorkflowTests(Workspace, TestCase):
    def test_tenant_scope_and_role_revalidation_under_lock(self):
        elsewhere = Organization.objects.create(name="Fixture B")
        other = self.staff("outsider", "preparer", elsewhere)
        other_reviewer = self.staff("other-checker", "reviewer", elsewhere)
        # Identical supplier, deal and invoice identifiers in separate tenants.
        second = self.create(other)
        self.confirm(second, member=other)
        self.confirm()
        with self.assertRaises(Http404):
            self.act("approve", member=other_reviewer)
        with self.assertRaises(Http404):
            self.act("void", member=other)
        with self.assertRaises(PermissionDenied):
            self.act("approve", member=self.viewer)
        forged = self.request("approve", self.viewer)
        forged.role = "reviewer"
        with self.assertRaises(PermissionDenied):
            flow.act(forged, self.deal.pk)
        forged = self.request("approve", other_reviewer)
        forged.org = self.org
        with self.assertRaises(PermissionDenied):
            flow.act(forged, self.deal.pk)
        revoked = self.request("approve")
        Member.objects.filter(pk=self.reviewer.pk).update(role="viewer")
        with self.assertRaises(PermissionDenied):
            flow.act(revoked, self.deal.pk)
        Member.objects.filter(pk=self.reviewer.pk).update(role="reviewer")
        get_user_model().objects.filter(pk=self.reviewer.user_id).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            flow.act(revoked, self.deal.pk)
        self.assertEqual(Document.objects.filter(code="INV1").count(), 2)
        self.assertFalse(Event.objects.filter(action="approve").exists())

    def test_maker_and_uploader_cannot_review_after_role_change(self):
        uploader = self.staff("uploader", "preparer")
        self.confirm(member=uploader)
        for member in (uploader, self.preparer):
            member.role = "reviewer"
            member.save()
            with self.assertRaises(PermissionDenied):
                self.act("approve", member=member)
        self.act("approve")
        self.assertEqual(self.deal.state, "approved")

    def test_overlap_inclusive_and_document_reservations(self):
        for changes in ({"ref": "A2", "start": "2026-01-31", "end": "2026-02-02"},
                        {"ref": "a1", "supplier": "ALT"}, {"qualified": ""}):
            with self.subTest(changes=changes), self.assertRaises(flow.Issue):
                self.create(**changes)
        feb = self.create(ref="A2", start="2026-02-01", end="2026-02-28")
        self.confirm()
        with self.assertRaisesRegex(flow.Issue, flow.DUPLICATE[0]):
            self.confirm(feb)
        self.assertFalse(feb.versions.exists())
        self.act("void", note="January export assigned to wrong agreement")
        self.confirm(feb)
        self.assertEqual(Document.objects.get(code="INV1").deal_id, feb.pk)
        self.assertEqual(self.create(ref="A1-REVISED").state, "new")
        self.assertEqual(self.deal.versions.count(), 1)

    def test_preview_binds_user_hash_age_version_and_cutoff(self):
        peer = self.staff("peer", "preparer")
        request = self.preview()
        request.user = peer.user
        with self.assertRaises(flow.Issue):
            flow.confirm(request, self.deal.pk)
        request = self.preview()
        self.preview(count=99)
        with self.assertRaises(flow.Issue):
            flow.confirm(request, self.deal.pk)
        with self.assertRaises(flow.Issue):
            self.confirm(engine="obsolete")
        with self.assertRaises(flow.Issue):
            self.confirm(cutoff="2026-03-03")
        request = self.preview()
        Preview.objects.update(created=timezone.now() - timedelta(hours=1))
        with self.assertRaises(flow.Issue):
            flow.confirm(request, self.deal.pk)
        self.assertFalse(Assessment.objects.exists())
        self.assertFalse(Document.objects.exists())
        self.assertEqual(self.deal.events.count(), 1)

    def test_refresh_preserves_history_and_invalidates_approval(self):
        first = self.confirm()
        self.act("approve")
        submit = self.request("submit")
        with self.assertRaises(flow.Issue):
            self.confirm(cutoff="2026-02-27")
        no_reason = self.preview()
        no_reason.POST = no_reason.POST.copy()
        no_reason.POST["note"] = ""
        with self.assertRaises(flow.Issue):
            flow.confirm(no_reason, self.deal.pk)
        corrected = dict(first.lines[0], amount=120_000)
        second = self.confirm(rows=[corrected], control=120_000)
        self.assertEqual((second.number, self.deal.state, self.deal.balance), (2, "check", 12_000))
        first.refresh_from_db()
        self.assertEqual(first.summary["gap"], 10_000)
        self.assertNotEqual(first.digest, second.digest)
        with self.assertRaises(flow.Issue):
            flow.act(submit, self.deal.pk)
        with self.assertRaises(flow.Issue):
            self.act("submit")
        with patch.object(engine, "VERSION", "next"), self.assertRaises(flow.Issue):
            self.act("approve")
        self.act("approve")
        self.act("submit")
        with self.assertRaises(flow.Issue):
            self.confirm()
        self.assertEqual(self.deal.versions.count(), 2)
        self.act("recall")
        self.assertIsNone(self.deal.sent_on)
        self.assertEqual(self.deal.state, "check")

    def test_recompute_holds_at_approval_and_submission(self):
        version = self.confirm(cutoff="2026-01-15", control=99_999, count=2)
        self.assertEqual(set(version.summary["holds"]), {"control", "count", "open"})
        with self.assertRaises(flow.Issue):
            self.act("approve")
        purchase = version.lines[0]
        for kind, amount, control, holds in [
            ("unknown", 1, 100_000, ["unknown"]), ("credit", 10_001, 89_999, ["excess"]),
            ("credit", 10_000, 90_000, []),
        ]:
            offset = dict(purchase, row=3, doc="ADJ", kind=kind, amount=amount)
            version = self.confirm(rows=[purchase, offset], control=control)
            self.assertEqual(version.summary["holds"], holds)
            with self.assertRaises(flow.Issue):
                self.act("approve")
        self.confirm()
        for changes in ({"attest": ""}, {"note": ""}, {"note": "hide\u202eamount"}):
            with self.subTest(changes=changes), self.assertRaises(flow.Issue):
                self.act("approve", **changes)
        self.clock.return_value = date(2026, 4, 1)
        with self.assertRaises(flow.Issue):
            self.act("approve")
        self.clock.return_value = date(2026, 3, 31)
        self.act("approve")
        self.clock.return_value += timedelta(days=1)
        with self.assertRaises(flow.Issue):
            self.act("submit")
        self.assertEqual(self.deal.events.last().action, "approve")

    def test_settlement_limits_and_reversal_history(self):
        self.send()
        with self.assertRaises(PermissionDenied):
            self.act("settle", member=self.preparer)
        for changes in ({"amount": "100.01"}, {"amount": "0"}, {"method": "promised"},
                        {"date": "2026-03-03"}, {"date": "2026-03-01"},
                        {"ref": "inv1"}, {"attest": ""}, {"note": ""}):
            with self.subTest(changes=changes), self.assertRaises(flow.Issue):
                self.act("settle", **changes)
        self.assertFalse(Receipt.objects.exists())
        self.act("settle", amount="40.01")
        self.assertEqual((self.deal.received, self.deal.balance), (4_001, 5_999))
        with self.assertRaises(flow.Issue):
            self.act("settle", amount="1", ref="ap1")
        with self.assertRaises(flow.Issue):
            self.act("recall")
        self.act("dispute")
        self.act("decline")
        with self.assertRaises(flow.Issue):
            self.act("settle", amount="1", ref="AP2")
        self.act("reopen")
        self.act("resolve")
        self.act("settle", amount="59.99", method="cash", ref="BANK2")
        self.assertEqual((self.deal.state, self.deal.balance), ("settled", 0))
        receipt = self.deal.receipts.get(ref="AP1")
        with self.assertRaises(flow.Issue):
            self.act("reverse", receipt=receipt.pk, note="")
        self.act("reverse", receipt=receipt.pk, note="AP posting cancelled")
        self.assertEqual((self.deal.state, self.deal.balance), ("disputed", 4_001))
        with self.assertRaises(flow.Issue):
            self.act("reverse", receipt=receipt.pk)
        with self.assertRaises(flow.Issue):
            self.act("settle", ref="AP1", amount="40.01")
        self.act("settle", ref="NEW", amount="40.01")
        self.assertEqual(self.deal.received, 10_000)
        self.assertEqual(self.deal.receipts.filter(reversed=True).count(), 1)

    def test_writes_rollback_if_journal_insert_fails(self):
        request = self.preview()
        with patch.object(Event, "save", side_effect=IntegrityError), self.assertRaises(IntegrityError):
            flow.confirm(request, self.deal.pk)
        self.deal.refresh_from_db()
        self.assertEqual((self.deal.state, self.deal.revision), ("new", 1))
        self.assertTrue(Preview.objects.exists())
        self.assertFalse(Document.objects.exists())
        self.assertFalse(Assessment.objects.exists())
        self.send()
        with patch.object(Event, "save", side_effect=IntegrityError), self.assertRaises(IntegrityError):
            self.act("settle")
        self.deal.refresh_from_db()
        self.assertTrue(verify(self.deal))
        self.assertEqual(self.deal.received, 0)
        self.assertFalse(Receipt.objects.exists())
        self.assertFalse(Document.objects.filter(code="AP1").exists())

    def test_changed_evidence_stops_further_mutations(self):
        original = self.confirm()
        self.send()
        self.act("settle", amount="40")
        attacks = [
            lambda: Assessment.objects.filter(pk=original.pk).update(control=1),
            lambda: Assessment.objects.filter(pk=self.deal.active_id).update(lines=[]),
            lambda: Deal.objects.update(clause="Unilateral change"),
            lambda: Deal.objects.update(received=0),
            lambda: Event.objects.filter(action="approve").update(actor=self.viewer.user),
            lambda: Event.objects.filter(action="create").delete(),
            lambda: Receipt.objects.update(proof="Changed"),
            lambda: Receipt.objects.update(reversed=True),
        ]
        for attack in attacks:
            with self.subTest(attack=attack), transaction.atomic():
                attack()
                changed = Deal.objects.get(pk=self.deal.pk)
                self.assertFalse(verify(changed))
                with self.assertRaisesRegex(flow.Issue, flow.INTEGRITY[0]):
                    self.act("dispute")
                transaction.set_rollback(True)
        self.assertTrue(verify(Deal.objects.get(pk=self.deal.pk)))


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking")
class SettlementRace(Workspace, TransactionTestCase):
    def test_two_reviewers_cannot_both_apply_the_last_balance(self):
        self.send()
        peer = self.staff("peer", "reviewer")
        barrier = Barrier(2, timeout=15)
        requests = [self.request("settle", self.reviewer, ref="A"), self.request("settle", peer, ref="B")]

        def compete(request):
            try:
                # Django opens a separate connection per thread. Both reviewers
                # read the same balance before either starts the locked mutation.
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL lock_timeout = '10s'")
                    self.assertEqual(Deal.objects.get(pk=self.deal.pk).balance, 10_000)
                    barrier.wait()
                    flow.act(request, self.deal.pk)
                return "applied"
            except flow.Issue as error:
                return error.en
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(compete, requests))
        self.assertCountEqual(outcomes, ["applied", flow.STALE[0]])
        self.deal.refresh_from_db()
        self.assertEqual((self.deal.state, self.deal.received), ("settled", 10_000))
        self.assertEqual(self.deal.receipts.count(), 1)
        self.assertEqual(self.deal.events.filter(action="settle").count(), 1)
        self.assertEqual(Document.objects.filter(code__in=["A", "B"]).count(), 1)
        self.assertTrue(verify(self.deal))
