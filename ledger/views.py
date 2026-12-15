from datetime import date
from hashlib import sha256

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from . import engine, importer, workflow as wf
from .integrity import sha, verify
from .models import Deal, Event, Preview

ERRORS = (wf.Issue, engine.Problem, importer.ImportProblem)


def choose(req, en, ar):
    return ar if req.ar else en


def tenant_deals(req):
    return Deal.objects.filter(org=req.org).select_related("active", "maker", "active__author")


def fetch(req, pk):
    if pk >= 2**63:
        raise Http404
    d = get_object_or_404(tenant_deals(req), pk=pk)
    if d.active_id and d.active.deal_id != pk:
        raise Http404
    return d


def annotate(d, today):
    d.days = (date.fromisoformat(d.terms["deadline"]) - today).days
    d.pending = d.state in {"new", "check", "approved"}
    v = d.active
    d.holds = wf.holds(d.terms, v.cutoff, v.summary, v.control, v.count, today) if v else []
    d.ready = bool(v and not d.holds and d.balance > 0)
    if d.pending and d.days < 0:
        d.status = "expired"
    elif d.state == "check":
        d.status = "hold" if d.holds else "check" if d.balance else "matched"
    elif d.state == "sent" and d.received:
        d.status = "partial"
    else:
        d.status = d.state
    d.requested = d.state in ("sent", "disputed")
    return d


@require_GET
def overview(req):
    today = timezone.localdate()
    deals = [annotate(d, today) for d in tenant_deals(req).defer("active__lines").order_by("-updated")]
    upcoming = sorted([d for d in deals if d.pending and d.days >= 0 and d.status != "matched"], key=lambda x:x.days)
    priority = {state:i for i,state in enumerate(["approved","check","disputed","hold","new","partial","sent","expired"])}
    deals.sort(key=lambda d:(priority.get(d.status, 10), d.days if d.pending else 0))
    pending = [d for d in deals if d.pending and d.status != "matched"]
    requests = [d for d in deals if d.requested]
    buckets = {"all":[d for d in deals if d.state != "void"], "pending":pending,
               "tracking":requests, "done":[d for d in deals if d.status in ("settled","closed","matched")],
               "void":[d for d in deals if d.state == "void"]}
    tab = req.GET.get("tab", "all")
    if tab not in buckets:
        tab = "all"
    q = req.GET.get("q", "").strip()[:100]
    selected = [d for d in buckets[tab] if q.casefold() in f"{d.ref} {d.supplier} {d.name}".casefold()]
    return render(req, "overview.html", dict(page="home", today=today, total=len(deals), q=q, tab=tab,
        tabs={k:len(v) for k,v in buckets.items() if k != "void" or v or tab == k},
        cases=Paginator(selected, 20).get_page(req.GET.get("page")), upcoming=upcoming[:3],
        review=sum(d.balance for d in pending if d.ready), waiting=sum(d.balance for d in requests),
        recovered=sum(d.received for d in deals),
        disputed=sum(d.balance for d in requests if d.state == "disputed"),
        approved=sum(d.balance for d in pending if d.ready and d.state == "approved")))


@require_GET
def activity(req):
    events = Event.objects.filter(deal__org=req.org).select_related("deal","actor").order_by("-when")
    return render(req, "activity.html", {"page":"activity", "events":Paginator(events, 40).get_page(req.GET.get("page"))})


@require_GET
def guide(req):
    return render(req, "guide.html", {"page":"guide"})


@require_GET
def template(req):
    return HttpResponse(importer.template(req.ar), content_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition":'attachment; filename="MIZAN.csv"'})


@require_http_methods(["GET","POST"])
def create(req):
    if req.role != "preparer":
        raise PermissionDenied
    error = ""
    if req.method == "POST":
        try:
            d = wf.create(req)
            return redirect("upload", pk=d.pk)
        except ERRORS as e:
            error = choose(req, e.en, e.ar)
    tiers = list(zip(req.POST.getlist("threshold"), req.POST.getlist("rate"))) or [("0",""),("","")]
    return render(req, "create.html", {"input":req.POST, "tiers":tiers,"error":error})


@require_GET
def detail(req, pk):
    d = annotate(fetch(req, pk), timezone.localdate())
    v = d.active
    if req.GET.get("v"):
        v = next((a for a in d.versions.all() if str(a.number) == req.GET["v"]), None)
        if not v:
            raise Http404
    q = req.GET.get("q", "").strip()[:64]
    rows = [] if not v else [l for l in v.lines if q.casefold() in
                            (" ".join(l[k] for k in ("doc","sku","original","kind"))).casefold()]
    can_review = req.role == "reviewer" and v and req.user.pk not in (d.maker_id, v.author_id)
    receipts = list(d.receipts.order_by("-pk"))
    actions = [
        name for name, (role, states) in wf.ACTIONS.items()
        if req.role == role and d.state in states
        and (role != "reviewer" or can_review)
        and (name not in ("approve", "submit") or wf.eligible(d))
        and (name != "reverse" or any(not r.reversed for r in receipts))
        and (name != "recall" or not receipts)
    ]
    return render(req, "detail.html", dict(d=d, v=v, s=v.summary if v else None, archived=v != d.active,
        versions=d.versions.defer("lines").order_by("-number"), verified=verify(d),
        events=d.events.select_related("actor").order_by("-revision"),today=timezone.localdate(),
        rows=Paginator(rows, 40).get_page(req.GET.get("page")), q=q,
        receipts=receipts, actions=actions,
        can_import=req.role == "preparer" and d.state in ("new", "check", "approved"),
        can_packet=d.state in ("sent", "disputed", "settled", "closed")
        or (d.state == "approved" and wf.eligible(d))))


def stage(req, d):
    p = req.POST
    if p.get("revision") != str(d.revision):
        raise wf.Issue(*wf.STALE)
    file = req.FILES.get("file")
    if not file or file.size > importer.MAX_SIZE:
        raise wf.Issue("Select a CSV or XLSX file up to 5 MiB.", "اختر ملف CSV أو XLSX بحجم لا يتجاوز ٥ ميبيبايت.")
    content = file.read()
    control = p.get("control","").strip()
    raw_count = p.get("count","")
    if not raw_count.isdecimal() or len(raw_count)>5 or not 1 <= int(raw_count) <= importer.MAX_ROWS:
        raise wf.Issue("Check the control row count.", "راجع عدد الصفوف الرقابي.")
    data = dict(cutoff=str(wf.day(p.get("cutoff"))), count=int(raw_count), source=sha256(content).hexdigest(),
                engine=engine.VERSION, control=(-1 if control.startswith("-") else 1)*importer.money(control.removeprefix("-")),
                rows=importer.parse(content, file.name))
    s, lines = wf.assess(d, data)
    codes = wf.check_docs(d, lines)
    old_rows = d.active.lines if d.active_id else []
    old = {r["doc"] for r in old_rows}
    prior = {(r["doc"], r["line"]): {k: v for k, v in r.items() if k != "row"} for r in old_rows}
    changed = sum(prior[key] != {k: v for k, v in r.items() if k != "row"}
                  for r in lines if (key := (r["doc"], r["line"])) in prior)
    if d.active and str(d.active.cutoff) > data["cutoff"]:
        raise wf.Issue("Cutoff must include the previous period.", "يجب أن يشمل تاريخ القطع الفترة السابقة.")
    with transaction.atomic():
        wf.lock_org(req, "preparer")
        if not Deal.objects.select_for_update().filter(
                pk=d.pk, org=req.org, revision=d.revision, state__in=("new", "check", "approved")).exists():
            raise wf.Issue(*wf.STALE)
        Preview.objects.filter(deal=d,user=req.user).delete()
        preview = Preview.objects.create(deal=d, user=req.user, data=data, revision=d.revision)
    return dict(s=s, preview=preview, token=sha(data), lines=lines[:12],
                removed=len(old-codes), added=len(codes-old), changed=changed)


@require_http_methods(["GET","POST"])
def upload(req, pk):
    d = fetch(req, pk)
    if req.role != "preparer" or d.state not in ("new","check","approved"):
        raise PermissionDenied
    today = timezone.localdate()
    context = dict(d=d, input=req.POST, today=today, cutoff=req.POST.get("cutoff", today.isoformat()))
    if req.method == "POST":
        try:
            context.update(stage(req, d))
        except ERRORS as e:
            context["error"] = choose(req,e.en,e.ar)
        except IntegrityError:
            context["error"] = choose(req,*wf.STALE)
    return render(req, "upload.html", context)


def mutate(req, pk, command):
    if pk >= 2**63:
        raise Http404
    try:
        command(req, pk)
        messages.success(req, choose(req, "Recorded in the activity log.", "تم الحفظ في سجل النشاط."))
    except ERRORS as e:
        messages.error(req, choose(req,e.en,e.ar))
    except IntegrityError:
        messages.error(req, choose(req,*wf.STALE))
    return redirect("detail", pk=pk)


@require_POST
def confirm(req, pk):
    return mutate(req, pk, wf.confirm)


@require_POST
def action(req, pk):
    return mutate(req, pk, wf.act)


def checked(req, pk):
    # Serialize against workflow changes during capture of multi-table evidence.
    if pk >= 2**63:
        raise Http404
    get_object_or_404(Deal.objects.select_for_update(), org=req.org, pk=pk)
    d = fetch(req, pk)
    if not verify(d):
        raise PermissionDenied
    return d


@require_GET
@transaction.atomic
def evidence(req, pk):
    d = checked(req, pk)
    data = {"schema":"mizan.internal.1", "entity":req.org.name, "agreement":d.contract(),
            "unit":"SAR halalas excluding VAT; rates in basis points", "state":d.state,
            "versions":[{**v.payload(),"id":v.pk,"digest":v.digest} for v in d.versions.order_by("number")],
            "journal":[{**e.payload(),"digest":e.digest} for e in d.events.all()]}
    return JsonResponse(data, json_dumps_params={"ensure_ascii":False, "indent":2},
                        headers={"Content-Disposition":f'attachment; filename="MIZAN-{pk}.json"'})


@require_GET
@transaction.atomic
def packet(req, pk):
    d = checked(req, pk)
    if d.state not in ("approved","sent","disputed","settled","closed") or (
            d.state == "approved" and not wf.eligible(d)):
        raise PermissionDenied
    return render(req, "packet.html", dict(d=d,v=d.active,s=d.active.summary,today=timezone.localdate()))
