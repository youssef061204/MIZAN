from django.conf import settings
from django.db import models


class Organization(models.Model):
    name = models.CharField(max_length=160, unique=True)
    demo = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class Member(models.Model):
    PREPARER = "preparer"
    REVIEWER = "reviewer"
    VIEWER = "viewer"
    ROLES = [(PREPARER, "Preparer"), (REVIEWER, "Reviewer"), (VIEWER, "Viewer")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    org = models.ForeignKey(Organization, on_delete=models.PROTECT)
    role = models.CharField(max_length=10, choices=ROLES)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(role__in=["preparer", "reviewer", "viewer"]),
                                   name="valid_workspace_role"),
        ]

    @property
    def binding(self):
        return [self.pk, self.org_id, self.role]


class LoginWindow(models.Model):
    """Shared by all workers. Store only keyed hashes of addresses and usernames."""
    key = models.CharField(primary_key=True, max_length=64)
    attempts = models.PositiveIntegerField(default=0)
    expires = models.DateTimeField(db_index=True)
