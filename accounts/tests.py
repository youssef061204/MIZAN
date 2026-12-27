import io
import os
import runpy
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from ledger.models import Deal, Preview

from .models import LoginWindow, Member, Organization

User = get_user_model()


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class WorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Organization.objects.create(name="Finance")
        cls.credentials = {"username": "reader", "password": "temporary test credential 851"}
        cls.user = User.objects.create_user(**cls.credentials)
        cls.member = Member.objects.create(org=cls.org, user=cls.user, role="viewer")

    def test_health_and_access_boundary(self):
        self.assertEqual(self.client.get("/health/").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/").url, "/login/?next=/")
        login = self.client.get("/login/")
        self.assertIn("no-store", login["Cache-Control"])
        self.assertIn("frame-ancestors 'none'", login["Content-Security-Policy"])
        self.assertEqual(login["X-Content-Type-Options"], "nosniff")
        self.assertEqual(login["X-Frame-Options"], "DENY")
        self.assertFalse(login.context["demo_enabled"])

    def test_csrf_and_privilege_changes(self):
        browser = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.post("/login/", self.credentials).status_code, 403)
        browser.get("/login/")
        token = browser.cookies["csrftoken"].value
        result = browser.post("/login/", {**self.credentials, "csrfmiddlewaretoken": token})
        self.assertEqual(result.url, "/")
        self.assertNotEqual(token, browser.cookies["csrftoken"].value)
        self.assertEqual(browser.get("/logout/").status_code, 405)
        self.assertEqual(browser.post("/logout/", {}).status_code, 403)
        self.assertEqual(browser.get("/").wsgi_request.role, "viewer")
        self.assertEqual(browser.post("/", {}).status_code, 403)
        self.member.role = "reviewer"
        self.member.save()
        self.assertEqual(browser.get("/").url, "/login/?next=/")
        self.assertNotIn("_auth_user_id", browser.session)

    def test_reassignment_cannot_transfer_a_session(self):
        self.client.force_login(self.user)
        self.member.org = Organization.objects.create(name="Other")
        self.member.save()
        self.assertEqual(self.client.get("/").url, "/login/?next=/")

    def test_no_implicit_access_for_users_without_workspace(self):
        self.member.delete()
        result = self.client.post("/login/", self.credentials)
        self.assertTrue(result.context["error"])
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_locales_and_redirect_safety(self):
        self.assertTrue(self.client.get("/login/", HTTP_ACCEPT_LANGUAGE="ar-SA").wsgi_request.ar)
        self.assertFalse(self.client.get("/login/", HTTP_ACCEPT_LANGUAGE="en-US").wsgi_request.ar)
        self.assertEqual(self.client.post("/language/", {"lang": "en", "next": "/login/"}).url, "/login/")
        self.assertFalse(self.client.get("/login/", HTTP_ACCEPT_LANGUAGE="ar-SA").wsgi_request.ar)
        self.assertEqual(self.client.post("/language/", {"lang": "xx"}).status_code, 400)
        for url in ("//example.org", "https://example.org", "/\\example.org"):
            self.assertEqual(self.client.post("/language/", {"lang": "ar", "next": url}).url, "/")
        self.assertEqual(self.client.post("/login/", {**self.credentials, "next": "//example.org"}).url, "/")
        self.assertEqual(self.client.post("/logout/").url, "/login/")
        self.assertIsInstance(self.client.get("/login/").wsgi_request.user, AnonymousUser)

    def test_production_disallows_demo(self):
        self.org.demo = True
        self.org.save()
        self.assertTrue(self.client.get("/login/").context["demo_enabled"])
        with self.settings(PRODUCTION=True):
            result = self.client.post("/login/", self.credentials)
            self.assertTrue(result.context["error"])
            self.assertFalse(result.context["demo_enabled"])
            self.client.force_login(self.user)
            self.assertEqual(self.client.get("/").url, "/login/?next=/")

    def test_throttle_shared_across_sessions_and_expires(self):
        for i in range(6):
            result = Client().post("/login/", {"username": "READER", "password": "wrong"},
                                   REMOTE_ADDR=f"192.0.2.{i}")
            self.assertTrue(result.context["error"])
        limited = self.client.post("/login/", self.credentials)
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(limited["Retry-After"], "900")
        LoginWindow.objects.update(expires=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.post("/login/", self.credentials).url, "/")

    def test_ip_limit_ignores_spoofed_forwarding_headers(self):
        for i in range(35):
            self.client.post("/login/", {"username": str(i), "password": "wrong"},
                             HTTP_X_REAL_IP=f"192.0.2.{i}", HTTP_X_FORWARDED_FOR=f"192.0.2.{i}")
        self.assertEqual(self.client.post("/login/", self.credentials).status_code, 429)

    def test_provision_is_atomic_and_revocation_preserves_actor(self):
        def provision(username, password, *args):
            with patch.dict(os.environ, {"MIZAN_PROVISION_PASSWORD": password}):
                call_command("provision", "--org", "Buyer", "--username", username, "--role", "preparer",
                             *args, stdout=io.StringIO())

        with self.assertRaises(CommandError):
            provision("business", "weak", "--create-org")
        self.assertFalse(Organization.objects.filter(name="Buyer").exists())
        password = "fixture unique for provisioning only"
        provision("business", password, "--create-org")
        with self.assertRaises(CommandError):
            provision("wrong", password, "--create-org")
        self.assertFalse(User.objects.filter(username="wrong").exists())
        user = User.objects.get(username="business")
        self.assertEqual(user.member.role, "preparer")
        self.assertTrue(user.check_password(password))
        self.client.force_login(user)
        call_command("revoke_access", "business", stdout=io.StringIO())
        self.assertEqual(self.client.get("/").url, "/login/?next=/")
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.member.org.name, "Buyer")

    def test_purge_only_expired(self):
        now = timezone.now()
        for i, minutes in enumerate([5, 45]):
            deal = Deal.objects.create(org=self.org, maker=self.user, terms={}, ref=str(i))
            preview = Preview.objects.create(user=self.user, deal=deal, data={}, revision=0)
            Preview.objects.filter(pk=preview.pk).update(created=now - timedelta(minutes=minutes))
            LoginWindow.objects.create(key=str(i), expires=now + timedelta(minutes=10 - minutes))
        call_command("purge_expired", stdout=io.StringIO())
        self.assertEqual(Preview.objects.get().deal.ref, "0")
        self.assertEqual(LoginWindow.objects.get().pk, "0")
        self.assertEqual(Deal.objects.count(), 2)


class ConfigurationTests(SimpleTestCase):
    def test_production_fails_closed(self):
        env = dict(
            MIZAN_ENV="production", MIZAN_ALLOWED_HOSTS="app.example.org",
            MIZAN_SECRET_KEY="test settings only abcdefghijklmnopqrstuvwxyz 123456789",
            MIZAN_AUDIT_KEY="test audit only zyxwvutsrqponmlkjihgfedcba 987654321",
            POSTGRES_DB="db", POSTGRES_USER="user", POSTGRES_PASSWORD="test", POSTGRES_HOST="remote",
        )
        path = settings.BASE_DIR / "config" / "settings.py"
        for change in ({"MIZAN_DEBUG": "1"}, {"MIZAN_SECRET_KEY": "x" * 64},
                       {"MIZAN_ALLOWED_HOSTS": "*"}, {"MIZAN_ALLOWED_HOSTS": ""},
                       {"POSTGRES_SSLMODE": "disable"}, {"POSTGRES_PASSWORD": ""},
                       {"MIZAN_AUDIT_KEY": ""}, {"MIZAN_AUDIT_KEY": env["MIZAN_SECRET_KEY"]}):
            with self.subTest(keys=list(change)), patch.dict(os.environ, {**env, **change}, clear=True):
                with self.assertRaises(ImproperlyConfigured):
                    runpy.run_path(str(path))
        with patch.dict(os.environ, env, clear=True):
            prod = runpy.run_path(str(path))
            self.assertTrue(prod["SESSION_COOKIE_SECURE"])
            self.assertTrue(prod["CSRF_COOKIE_SECURE"])
            self.assertTrue(prod["SECURE_SSL_REDIRECT"])


@override_settings(DEMO=True)
class PublicDemoTests(TestCase):
    def test_visitors_get_separate_workspaces_and_can_play_both_roles(self):
        one, two = Client(), Client()
        for visitor in (one, two):
            self.assertRedirects(visitor.post("/demo/"), "/")
        self.assertEqual(Organization.objects.filter(demo=True).count(), 2)
        mine = one.get("/").wsgi_request
        self.assertEqual(mine.role, "preparer")
        self.assertRedirects(one.post("/demo/role/", {"next": "/guide/"}), "/guide/")
        after = one.get("/").wsgi_request
        self.assertEqual((after.org, after.role), (mine.org, "reviewer"))
        theirs = Deal.objects.exclude(org=mine.org).first()
        self.assertEqual(one.get(f"/cases/{theirs.pk}/").status_code, 404)

    def test_passwords_are_off_and_new_workspaces_are_limited(self):
        self.assertEqual(self.client.post("/login/", {"username": "a", "password": "b"}).status_code, 400)
        self.assertNotContains(self.client.get("/login/"), 'name="password"')
        codes = [Client().post("/demo/").status_code for _ in range(13)]
        self.assertEqual(codes, [302] * 12 + [429])
        self.assertFalse(User.objects.first().has_usable_password())


class NoPublicDemoTests(TestCase):
    def test_demo_routes_do_not_exist_elsewhere(self):
        self.assertEqual(self.client.post("/demo/").status_code, 404)
        self.assertFalse(Organization.objects.exists())
        org = Organization.objects.create(name="Real")
        user = User.objects.create_user("real")
        Member.objects.create(org=org, user=user, role="preparer")
        self.client.force_login(user)
        for flag in (False, True):
            with override_settings(DEMO=flag):
                self.assertEqual(self.client.post("/demo/role/").status_code, 404)
        self.assertIn('name="password"', Client().get("/login/").content.decode())
