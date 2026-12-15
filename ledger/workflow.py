"""All ledger writes pass through a short, tenant-serialized transaction."""
from datetime import date, timedelta
import re
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from accounts.models import Organization, Member
from . import engine, importer
from .integrity import record, sha, verify
from .models import Assessment, Deal, Document, Preview, Receipt


class Issue(ValueError):
    def __init__(self, en, ar):
        self.en, self.ar = en, ar
        super().__init__(en)


STALE = ("The record changed. Review the latest version.", "تغير السجل. راجع آخر إصدار.")
BAD = ("Check required fields, dates and lengths.", "راجع الحقول المطلوبة والتواريخ وأطوال النصوص.")
DUPLICATE = ("This document is already in use for this supplier.", "المستند مستخدم بالفعل لهذا المورد.")
INTEGRITY = ("Evidence verification failed. Contact your administrator.", "تعذر التحقق من الأدلة. تواصل مع المسؤول.")
HOLD = ("Resolve all review holds first.", "عالج جميع موانع الاعتماد أولاً.")
TTL = timedelta(minutes=30)


def field(data, name, limit=300, optional=False):
    s = data.get(name, "").strip()
    if (not s and not optional) or len(s) > limit or re.search(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", s):
        raise Issue(*BAD)
    return s


def day(value):
    try:
        dt = date.fromisoformat(value)
        if value == str(dt) and dt <= timezone.localdate():
            return dt
    except (TypeError, ValueError):
        pass
    raise Issue("Use a valid date through today.", "أدخل تاريخاً صحيحاً لا يتجاوز اليوم.")


def lock_org(request, role):
    if request.role != role:
        raise PermissionDenied
    org = Organization.objects.select_for_update().get(pk=request.org.pk)
    if not Member.objects.select_for_update().filter(user=request.user, org=org, role=role, user__is_active=True).exists():
        raise PermissionDenied
    return org


def locked(request, pk, role):
    org = lock_org(request, role)
    try:
        deal = Deal.objects.select_for_update().get(pk=pk, org=org)
    except Deal.DoesNotExist:
        raise Http404
    if str(deal.revision) != request.POST.get("revision"):
        raise Issue(*STALE)
    if not verify(deal):
        raise Issue(*INTEGRITY)
    return deal


@transaction.atomic
def create(request):
    org = lock_org(request, "preparer")
    p = request.POST
    supplier, ref = importer.code(p.get("supplier", "")), importer.code(p.get("ref", ""))
    if p.get("qualified") != "on":
        raise Issue("Confirm the agreement type.", "أكّد نوع الاتفاقية.")
    def skus(name):
        return [importer.code(x) for x in re.split(r"[,،\r\n]", p.get(name, "")) if x.strip()]
    thresholds, rates = p.getlist("threshold"), p.getlist("rate")
    if len(thresholds) != len(rates):
        raise Issue(*BAD)
    tiers = [dict(threshold=importer.money(t), rate=importer.money(r))
             for t, r in zip(thresholds, rates) if t or r]
    terms = dict(supplier=supplier, mode=p.get("mode"), start=p.get("start"), end=p.get("end"),
                 deadline=p.get("deadline"), tiers=tiers, excluded=skus("excluded"), target_only=skus("target_only"))
    engine.validate_terms(terms)
    if Deal.objects.filter(org=org, ref=ref).exists():
        raise Issue("Choose a unique agreement reference.", "اختر مرجعاً فريداً للاتفاقية.")
    for existing in Deal.objects.filter(org=org, supplier=supplier).exclude(state="void"):
        if existing.terms["start"] <= terms["end"] and existing.terms["end"] >= terms["start"]:
            raise Issue("A supplier period overlaps. Stacked terms need manual review.",
                        "تتداخل الفترة مع اتفاقية للمورد. راجع الحوافز المتعددة يدوياً.")
    deal = Deal.objects.create(org=org, maker=request.user, ref=ref, supplier=supplier,
                               name=field(p, "name", 100), clause=field(p, "clause"),
                               conditions=field(p, "conditions", optional=True), terms=terms)
    record(deal, request.user, "create")
    return deal


def holds(terms, cutoff, s, control, count, today=None):
    today = str(today or timezone.localdate())
    checks = [
        (str(cutoff) < terms["end"] or today <= terms["end"], "open"),
        (today > terms["deadline"], "expired"),
        (s["unknown"], "unknown"),
        (control != s["net"], "control"),
        (count != s["rows"], "count"),
        (s["excess"], "excess"),
    ]
    return [name for flag, name in checks if flag]


def assess(deal, data):
    result = engine.calculate(deal.terms, data["rows"], data["cutoff"])
    lines = result.pop("lines")
    result["rows"] = len(lines)
    if result["next_threshold"] is not None:
        result["next_distance"] = result["next_threshold"] - result["qualifying"]
    result["holds"] = holds(deal.terms, data["cutoff"], result, data["control"], data["count"])
    return result, lines


def eligible(deal):
    v = deal.active
    return v and v.summary["gap"] > 0 and not holds(deal.terms, v.cutoff, v.summary, v.control, v.count)


def check_docs(deal, rows):
    other = Document.objects.filter(org=deal.org, supplier=deal.supplier).exclude(deal=deal)
    codes = {r["doc"] for r in rows}
    ordered = sorted(codes)
    for start in range(0, len(ordered), 500):
        if other.filter(code__in=ordered[start:start+500]).exists():
            raise Issue(*DUPLICATE)
    return codes


@transaction.atomic
def confirm(request, pk):
    deal = locked(request, pk, "preparer")
    if deal.state not in ("new", "check", "approved"):
        raise Issue(*STALE)
    preview = Preview.objects.filter(deal=deal, user=request.user, revision=deal.revision,
                                     created__gt=timezone.now()-TTL).first()
    if not preview or str(preview.pk) != request.POST.get("preview") or sha(preview.data) != request.POST.get("token"):
        raise Issue("Preview expired or replaced. Import again.", "انتهت صلاحية المعاينة أو استُبدلت. أعد الاستيراد.")
    data = preview.data
    result, lines = assess(deal, data)
    if data["engine"] != engine.VERSION:
        raise Issue(*STALE)
    if deal.active_id and data["cutoff"] < str(deal.active.cutoff):
        raise Issue("Do not move the cutoff backwards.", "لا يمكن تقديم تاريخ القطع إلى تاريخ أسبق.")
    note = field(request.POST, "note", optional=not deal.active_id)
    docs = check_docs(deal, lines)
    version = Assessment(deal=deal, author=request.user, number=deal.versions.count()+1,
                         cutoff=day(data["cutoff"]), control=data["control"], count=data["count"],
                         source_hash=data["source"], engine=engine.VERSION, summary=result, lines=lines)
    version.digest = sha(version.payload())
    version.save()
    Document.objects.filter(deal=deal).delete()
    Document.objects.bulk_create([Document(org=deal.org, deal=deal, supplier=deal.supplier, code=c) for c in docs])
    deal.active, deal.state = version, "check"
    record(deal, request.user, "import", digest=version.digest, note=note, number=version.number)
    Preview.objects.filter(deal=deal).delete()


def settle(deal, p, note):
    ref = importer.code(p.get("ref", ""))
    amount, method, dt = importer.money(p.get("amount", "")), p.get("method"), day(p.get("date"))
    if method not in ("ap", "cash") or dt < deal.sent_on or dt < deal.active.cutoff:
        raise Issue("Check settlement type and date against submission.", "راجع نوع التسوية وتاريخها مقارنة بالإرسال.")
    if not 0 < amount <= deal.balance:
        raise Issue("Amount must be positive and within the balance.", "يجب أن يكون المبلغ موجباً وضمن الرصيد.")
    if Document.objects.filter(org=deal.org, supplier=deal.supplier, code=ref).exists():
        raise Issue(*DUPLICATE)
    Document.objects.create(org=deal.org, supplier=deal.supplier, deal=deal, code=ref)
    receipt = dict(ref=ref, amount=amount, method=method, date=str(dt), proof=note, assessment_id=deal.active_id)
    receipt["id"] = Receipt.objects.create(deal=deal, **receipt).pk
    deal.received += amount
    if not deal.balance:
        deal.state = "settled"
    return receipt


ACTIONS = {
    "void": ("preparer", {"new", "check", "approved"}),
    "approve": ("reviewer", {"check"}),
    "submit": ("preparer", {"approved"}),
    "dispute": ("reviewer", {"sent"}),
    "resolve": ("reviewer", {"disputed"}),
    "decline": ("reviewer", {"sent", "disputed"}),
    "reopen": ("reviewer", {"closed"}),
    "recall": ("reviewer", {"sent", "disputed"}),
    "settle": ("reviewer", {"sent", "disputed"}),
    "reverse": ("reviewer", {"sent", "disputed", "closed", "settled"}),
}


@transaction.atomic
def act(request, pk):
    p = request.POST
    action = p.get("action")
    if action not in ACTIONS:
        raise Issue(*BAD)
    role, states = ACTIONS[action]
    deal = locked(request, pk, role)
    if deal.state not in states:
        raise Issue(*STALE)
    if role == "reviewer" and request.user.pk in (deal.maker_id, deal.active.author_id):
        raise PermissionDenied
    note = field(p, "note")
    data = {"note": note}
    if action in ("approve", "submit"):
        if not eligible(deal) or p.get("attest") != "on":
            raise Issue(*HOLD)
        if deal.active.engine != engine.VERSION:
            raise Issue("Refresh with the current calculation version.", "حدّث باستخدام إصدار الحساب الحالي.")
        data["attested"] = True
        if action == "approve":
            deal.state = "approved"
        else:
            deal.state, deal.sent_on = "sent", timezone.localdate()
    elif action == "void":
        deal.state = "void"
        Document.objects.filter(deal=deal).delete()
        Preview.objects.filter(deal=deal).delete()
    elif action == "recall":
        if deal.received or deal.receipts.exists():
            raise Issue("Keep the submitted case with settlement history.", "احتفظ بالحالة المرسلة ذات سجل التسويات.")
        deal.sent_on, deal.state = None, "check"
    elif action == "settle":
        if p.get("attest") != "on":
            raise Issue(*HOLD)
        data = {"receipt": settle(deal, p, note)}
    elif action == "reverse":
        item = next((r for r in deal.receipts.filter(reversed=False) if str(r.pk) == p.get("receipt")), None)
        if not item:
            raise Issue(*STALE)
        item.reversed = True
        item.save(update_fields=["reversed"])
        deal.received -= item.amount
        data["id"] = item.pk
        deal.state = "disputed"
    else:
        deal.state = {"dispute":"disputed", "resolve":"sent", "decline":"closed", "reopen":"disputed"}[action]
    record(deal, request.user, action, **data)
