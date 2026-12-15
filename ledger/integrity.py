"""Canonical SHA-256 snapshots with a per-agreement, HMAC-linked event journal."""
import hashlib
import hmac
import json
from django.conf import settings
from django.utils import timezone
from .models import Event


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def sign(event):
    key = hmac.digest(settings.MIZAN_AUDIT_KEY.encode(), b"mizan-ledger-v1", "sha256")
    return hmac.digest(key, canonical(event.payload()), "sha256").hex()


def current(deal):
    return dict(state=deal.state, received=deal.received, version=deal.active_id,
                terms=sha(deal.contract()), sent=str(deal.sent_on))


def record(deal, user, action, **payload):
    prev = deal.events.order_by("-revision").first()
    deal.revision += 1
    deal.save()
    event = Event(deal=deal, actor=user, revision=deal.revision, when=timezone.now(),
                  previous=prev.digest if prev else "", action=action,
                  data={**payload, **current(deal)})
    event.digest = sign(event)
    event.save()


def verify(deal):
    prev = ""
    events = list(deal.events.all())
    versions, receipts = {}, {}
    for i, e in enumerate(events, 1):
        e.deal = deal
        if e.revision != i or e.previous != prev or not hmac.compare_digest(e.digest.encode(), sign(e).encode()):
            return False
        prev = e.digest
        if e.action == "import":
            versions[e.data["version"]] = e.data["digest"]
        elif e.action == "settle":
            receipts[e.data["receipt"]["id"]] = {**e.data["receipt"], "reversed": False}
        elif e.action == "reverse":
            receipts[e.data["id"]]["reversed"] = True
    if not events or len(events) != deal.revision:
        return False
    if any(events[-1].data.get(k) != v for k, v in current(deal).items()):
        return False
    for version in deal.versions.all():
        if versions.pop(version.pk, None) != version.digest or sha(version.payload()) != version.digest:
            return False
    actual = {r["id"]: {**r, "date": str(r["date"])} for r in deal.receipts.values(
        "id", "ref", "date", "amount", "method", "proof", "assessment_id", "reversed")}
    expected = {r["ref"] for r in receipts.values()}
    if deal.active_id and deal.state != "void":
        expected.update(line["doc"] for line in deal.active.lines)
    reserved = set(deal.document_set.values_list("org_id", "supplier", "code"))
    if reserved != {(deal.org_id, deal.supplier, code) for code in expected}:
        return False
    return not versions and receipts == actual and (
        deal.received == sum(r["amount"] for r in actual.values() if not r["reversed"]))
