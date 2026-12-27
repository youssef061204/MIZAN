# MIZAN | ميزان

**[Online demo](https://mizan-demo-umber.vercel.app)**: made-up companies and documents, with a private workspace for each visitor that resets.

MIZAN helps Saudi finance teams reproduce supplier purchase rebates from their own accounting extracts. It traces the calculation back to documents, accounts for returns and previously posted benefits, and records independent approval and settlement evidence.

The application supports retroactive and marginal SAR purchase rebates, Arabic and English CSV/XLSX, Arabic RTL, deadline monitoring, printable supplier reconciliation requests, private JSON evidence and a tamper-evident journal. It uses files exported from the buyer’s accounting system. The signed agreement and the accounting system remain the sources of record.

## Run the synthetic demo

Use Python 3.13. From PowerShell in the repository:

```powershell
py -3.13 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe manage.py migrate
.venv/Scripts/python.exe manage.py seed_demo
.venv/Scripts/python.exe manage.py runserver 127.0.0.1:8786
```

Open [the local workspace](http://127.0.0.1:8786/). Sign in with `demo-preparer` or `demo-reviewer` using `Mizan-local-demo-2026!`. The local demo has fictional data. For a fresh buyer workspace, provision separate staff with the commands in [operations](docs/OPS.md).

## Walkthrough

1. Create an agreement with a signed clause reference and explicit tiers. It supports one supplier, one period and one purchase incentive.
2. Download the localized CSV header. Normalize the purchase and AP extract, then enter an independent net control and row count. Review the preview before saving.
3. Sign in as a different reviewer. Check controls, existing discounts, signed terms and prerequisites. Approve the positive balance only when those checks pass.
4. Print the approved reconciliation request. Share it using the buyer’s own supplier channel and record the external submission. Record applied AP offsets or cash only against verified proof.
5. Open internal evidence or drill into the held amount, settlement history, source rows and versions. Use the reversal action for reversed cash or AP postings.

## Project files

- [Master implementation prompt](MASTER_PROMPT.md)
- [Market and sales experiments](docs/MARKET.md), [competition](docs/COMPETITION.md), [regulatory research](docs/COMPLIANCE.md) and [product decisions](docs/DECISIONS.md)
- [Import and source mapping](docs/IMPORT.md)
- [Deployment and maintenance](docs/OPS.md)
- [Test results, adversarial review and pilot gates](docs/EVALUATION.md)

The initial commercial offer is a bounded buyer-operated diagnostic followed by a fixed monitoring subscription. The pricing and buyer demand are hypotheses. The working brand, Saudi contracting and data processing arrangements require review before launch.
