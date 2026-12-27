from datetime import timedelta
from ipaddress import ip_address
from unicodedata import normalize

from django.conf import settings
from django.contrib import auth
from django.db import DatabaseError, transaction
from django.db.models import F
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .models import LoginWindow, Member, Organization


def destination(value):
    if value.startswith("/") and url_has_allowed_host_and_scheme(value, allowed_hosts=set()):
        return value
    return "/"


def client_address(request):
    source = "HTTP_X_REAL_IP" if settings.TRUST_PROXY else "REMOTE_ADDR"
    try:
        return str(ip_address(request.META.get(source, "")))
    except ValueError:
        return "unknown"


@transaction.atomic
def reserve_attempt(request, username, by_address=35):
    """Reserve before hashing a password so concurrent attempts count across workers."""
    now = timezone.now()
    LoginWindow.objects.filter(expires__lte=now).delete()
    windows = []
    for field, value, limit in (
        ("ip", client_address(request), by_address), ("username", username.casefold(), 6),
    ):
        key = salted_hmac("mizan.login." + field, value, algorithm="sha256").hexdigest()
        window, _ = LoginWindow.objects.select_for_update().get_or_create(
            key=key, defaults={"expires": now + timedelta(minutes=15)},
        )
        if window.attempts >= limit:
            return None
        window.attempts += 1
        window.save(update_fields=["attempts"])
        windows.append(window)
    return windows


@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def login(request):
    dest = destination(request.POST.get("next", request.GET.get("next", "")))
    error = request.method == "POST"
    limited = False
    if settings.DEMO and error:
        return HttpResponseBadRequest()
    if error:
        username = normalize("NFKC", request.POST.get("username", "").strip()[:151])
        password = request.POST.get("password", "")
        windows = reserve_attempt(request, username)
        limited = windows is None
        if windows and len(username) <= 150 and 0 < len(password) <= 1024:
            user = auth.authenticate(request, username=username, password=password)
            member = Member.objects.select_related("org").filter(user=user).first() if user else None
            if member and not (settings.PRODUCTION and member.org.demo):
                auth.login(request, user)
                for window in windows:
                    LoginWindow.objects.filter(
                        pk=window.pk, expires=window.expires, attempts__gt=0,
                    ).update(attempts=F("attempts") - 1)
                return redirect(dest)
    response = render(request, "login.html", {
        "error": error, "limited": limited, "next": dest,
        "demo_enabled": not settings.PRODUCTION and Organization.objects.filter(demo=True).exists(),
    }, status=429 if limited else 200)
    if limited:
        response["Retry-After"] = "900"
    return response


@require_POST
def logout(request):
    auth.logout(request)
    return redirect("login")


@require_POST
def language(request):
    lang = request.POST.get("lang")
    if lang not in {"ar", "en"}:
        return HttpResponseBadRequest()
    response = redirect(destination(request.POST.get("next", "")))
    response.set_cookie(settings.LANGUAGE_COOKIE_NAME, lang, max_age=31536000,
                        httponly=True, secure=settings.PRODUCTION, samesite="Lax")
    return response


@require_safe
def health(request):
    try:
        Organization.objects.exists()
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})
