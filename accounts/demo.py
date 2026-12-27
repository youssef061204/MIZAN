"""The public walkthrough. Every route here is a 404 unless MIZAN_ENV=demo."""
from secrets import token_hex

from django.conf import settings
from django.contrib import auth
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ledger.management.commands.seed_demo import seed

from .models import Member, Organization
from .views import destination, reserve_attempt

MAX_WORKSPACES = 2000


def context(request):
    return {"public_demo": settings.DEMO}


def enter(request, user):
    auth.login(request, user, backend="django.contrib.auth.backends.ModelBackend")


@require_POST
def start(request):
    if not settings.DEMO:
        raise Http404
    suffix = token_hex(4)
    # A fresh name each time, so only the per-address limit applies.
    if (reserve_attempt(request, suffix, by_address=12) is None
            or Organization.objects.count() >= MAX_WORKSPACES):
        response = render(request, "login.html", {"error": True, "limited": True}, status=429)
        response["Retry-After"] = "900"
        return response
    enter(request, seed(suffix=f" {suffix}")["preparer"])
    return redirect("home")


@require_POST
def switch(request):
    """Approval needs a second person, so one visitor plays both."""
    if not settings.DEMO or not request.org.demo:
        raise Http404
    other = Member.REVIEWER if request.role == Member.PREPARER else Member.PREPARER
    dest = destination(request.POST.get("next", ""))
    enter(request, Member.objects.select_related("user").get(org=request.org, role=other).user)
    return redirect(dest)
