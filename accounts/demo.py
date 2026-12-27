"""The public walkthrough. Every route here is a 404 unless MIZAN_ENV=demo."""
from secrets import token_hex

from django.conf import settings
from django.contrib import auth
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from ledger.management.commands.seed_demo import seed

from .models import Member
from .views import destination


def context(request):
    return {"public_demo": settings.DEMO}


def enter(request, user):
    auth.login(request, user, backend="django.contrib.auth.backends.ModelBackend")


@require_POST
def start(request):
    if not settings.DEMO:
        raise Http404
    enter(request, seed(suffix=f" {token_hex(3)}")["preparer"])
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
