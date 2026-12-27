from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden
from django.utils import translation
from django.utils.cache import add_never_cache_headers

from .models import Member


class SecurityHeaders:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        add_never_cache_headers(response)
        response["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self'; img-src 'self' data:"
        )
        response["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response["X-Frame-Options"] = "DENY"
        return response


class Workspace:
    public = {"/login/", "/health/", "/language/", "/demo/"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        lang = translation.get_language_from_request(request)
        request.ar = lang == "ar"
        request.LANGUAGE_CODE = lang
        with translation.override(lang):
            if request.path_info in self.public or request.path_info.startswith("/static/"):
                response = self.get_response(request)
            else:
                response = self.protected(request)
            response.setdefault("Content-Language", lang)
            return response

    def protected(self, request):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        # The financial workflow rechecks authorization inside its write transaction.
        member = Member.objects.select_related("org").filter(user=request.user, user__is_active=True).first()
        if (not member or member.binding != request.session.get("workspace")
                or (settings.PRODUCTION and member.org.demo)):
            logout(request)
            return redirect_to_login(request.get_full_path())
        request.org = member.org
        request.role = member.role
        if (request.method not in ("GET", "HEAD", "OPTIONS") and member.role == Member.VIEWER
                and request.path_info != "/logout/"):
            return HttpResponseForbidden("للقراءة فقط" if request.ar else "Read-only access")
        return self.get_response(request)
