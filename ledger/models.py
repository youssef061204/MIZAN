"""Contract editions are immutable. A case points to its currently effective assessment."""
from django.conf import settings
from django.db import models

USER = settings.AUTH_USER_MODEL
ORG = "accounts.Organization"
PROTECT = models.PROTECT


class Deal(models.Model):
    org = models.ForeignKey(ORG, on_delete=PROTECT)
    maker = models.ForeignKey(USER, on_delete=PROTECT)
    supplier = models.CharField(max_length=64)
    name = models.CharField(max_length=100)
    ref = models.CharField(max_length=64)
    clause = models.CharField(max_length=300)
    conditions = models.CharField(max_length=300, blank=True)
    terms = models.JSONField()
    state = models.CharField(max_length=16, default="new")
    revision = models.PositiveIntegerField(default=0)
    active = models.OneToOneField("Assessment", null=True, on_delete=PROTECT, related_name="+")
    received = models.BigIntegerField(default=0)
    sent_on = models.DateField(null=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["org", "ref"], name="unique_agreement"),
            models.CheckConstraint(condition=models.Q(received__gte=0), name="positive_receipts"),
        ]
        indexes = [models.Index(fields=["org", "supplier"])]

    @property
    def balance(self):
        return self.active.summary["gap"] - self.received if self.active_id else 0

    def contract(self):
        return dict(terms=self.terms, supplier=self.supplier, name=self.name, ref=self.ref,
                    clause=self.clause, conditions=self.conditions, maker=self.maker_id)


class Assessment(models.Model):
    deal = models.ForeignKey(Deal, on_delete=PROTECT, related_name="versions")
    author = models.ForeignKey(USER, on_delete=PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    number = models.PositiveIntegerField()
    source_hash = models.CharField(max_length=64)
    cutoff = models.DateField()
    control = models.BigIntegerField()
    count = models.PositiveIntegerField()
    summary = models.JSONField()
    lines = models.JSONField()
    engine = models.CharField(max_length=32)
    digest = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["deal", "number"], name="unique_version")]

    def payload(self):
        return dict(agreement=self.deal.contract(), number=self.number, author=self.author_id,
                    sha256=self.source_hash, cutoff=str(self.cutoff), control=self.control,
                    count=self.count, summary=self.summary, lines=self.lines, engine=self.engine)


class Preview(models.Model):
    """Private, temporary staging. Only a successful confirmation affects the ledger."""
    deal = models.ForeignKey(Deal, on_delete=models.CASCADE)
    user = models.ForeignKey(USER, on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    data = models.JSONField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["deal", "user"], name="unique_preview")]


class Document(models.Model):
    """Reserve every live source document or settlement reference at vendor scope."""
    org = models.ForeignKey(ORG, on_delete=PROTECT)
    deal = models.ForeignKey(Deal, on_delete=PROTECT)
    supplier = models.CharField(max_length=64)
    code = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["org", "supplier", "code"], name="unique_vendor_doc")]


class Receipt(models.Model):
    deal = models.ForeignKey(Deal, related_name="receipts", on_delete=PROTECT)
    assessment = models.ForeignKey(Assessment, on_delete=PROTECT)
    ref = models.CharField(max_length=64)
    method = models.CharField(max_length=12)
    amount = models.BigIntegerField()
    date = models.DateField()
    proof = models.CharField(max_length=300)
    reversed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="positive_amount")]


class Event(models.Model):
    deal = models.ForeignKey(Deal, related_name="events", on_delete=PROTECT)
    actor = models.ForeignKey(USER, on_delete=PROTECT)
    when = models.DateTimeField()
    revision = models.PositiveIntegerField()
    action = models.CharField(max_length=24)
    data = models.JSONField()
    previous = models.CharField(max_length=64)
    digest = models.CharField(max_length=64)

    class Meta:
        ordering = ["revision"]
        constraints = [models.UniqueConstraint(fields=["deal", "revision"], name="unique_event")]

    def payload(self):
        return dict(tenant=self.deal.org_id, deal=self.deal_id, revision=self.revision,
                    action=self.action, data=self.data, previous=self.previous,
                    user=self.actor_id, when=self.when.isoformat())
