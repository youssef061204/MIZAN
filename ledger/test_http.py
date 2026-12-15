from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from accounts.models import Organization

from .models import Assessment, Deal, Preview
from .test_workflow import Workspace


class LedgerHTTPTests(Workspace, TestCase):
    def test_private_case_routes_and_exports_are_tenant_scoped(self):
        other = self.staff("outside", "preparer", org=Organization.objects.create(name="Other tenant"))
        self.client.force_login(other.user)
        for route in ("detail", "upload", "evidence", "packet"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route, args=[self.deal.pk])).status_code, 404)
        for route in ("confirm", "action"):
            with self.subTest(route=route):
                self.assertEqual(self.client.post(reverse(route, args=[self.deal.pk]), {
                    "action": "void", "revision": self.deal.revision, "note": "Invalid attempt",
                }).status_code, 404)
        self.assertEqual(Deal.objects.get(pk=self.deal.pk).state, "new")

    def test_import_requires_csrf_and_invalid_file_cannot_change_ledger(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.preparer.user)
        url = reverse("upload", args=[self.deal.pk])
        self.assertEqual(client.post(url, {}).status_code, 403)
        self.assertEqual(client.get(url).status_code, 200)
        response = client.post(url, {
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
            "revision": self.deal.revision, "cutoff": str(self.TODAY),
            "count": "1", "control": "200.00",
            "file": SimpleUploadedFile("invalid.csv", b"invalid"),
        }, HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(response, 'role="alert"')
        self.assertFalse(Assessment.objects.exists())
        self.assertFalse(Preview.objects.exists())
