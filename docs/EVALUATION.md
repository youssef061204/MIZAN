# Verification and adversarial review | 14 December 2026

## Verified locally

| Check | Result |
|---|---|
| Python 3.13 and Django 5.2 on SQLite | 41 passed, 1 PostgreSQL-only test skipped |
| PostgreSQL 17 | 42 passed, including two concurrent attempts to settle the same remaining balance |
| Financial correctness | Published ZATCA §5.3 example 22 reconciles SAR 6,000 of entitlement against SAR 6,000 already embedded, leaving zero. 300 randomized cases matched an independent decimal oracle. Boundary tests cover marginal bands, exact thresholds, VAT-exclusive integer precision, target-only SKUs, returns, rounding and prior benefits. |
| Engine workload | 19.8 ms median over seven runs of 5,000 purchases, 5,000 returns and 50 tiers on this workstation. Excludes parsing, writes and rendering. |
| Browser | Chromium completed sign-in, new agreement, CSV preview and confirmation, independent approval, printable PDF, manual submission, full settlement, reversal, and export validation. Arabic RTL and mobile width exercised at 360 pixels. |
| Integrity | The operator command verified the synthetic workspace after the browser run and all four agreements after cloning a separate PostgreSQL database. The clone exercised signature preservation. Production backup and restore procedures remain untested. Tests cover changed evidence, stale previews, wrong tenants, false checkbox values, rollback and deleted document reservations. |
| Build checks | Django migration check had no drift. Compose configuration validated and production static collection succeeded. Django's deployment check flagged optional subdomain HSTS and preload flags. The Docker daemon was unavailable for image build and container execution. |
| Dependencies | pip-audit reported no known vulnerabilities in the pinned Python requirements on the test date. |

Rerun the suite with `python manage.py test --noinput`. For PostgreSQL, use the variables documented in OPS.md, set `MIZAN_USE_POSTGRES=1` for development and use a test identity allowed to create its test database. The engine workload runs with `python -m ledger.test_engine`.

For the Chromium test, install Playwright 1.66.0 in an isolated Node environment, install its Chromium, make it available on `NODE_PATH` and run `node tests/browser.cjs` against a seeded disposable local database. Set `MIZAN_TEST_URL` for a nondefault address. The test writes screenshots and a PDF to `.local`. Set `MIZAN_CHROME` only to reuse a compatible Chromium executable. The browser flow creates a synthetic agreement on each run.

## Adversarial evaluation and changes

| Reviewer | Challenge | Change and follow-up |
|---|---|---|
| Saudi business owner | A mistaken claim could damage a supplier relationship. Finance staff also need usable Arabic on a phone. | Require independent controls and a reviewer before producing an approved packet. Leave supplier contact with the buyer. Corrected RTL overflow and made mobile agreement status and balance visible without horizontal scrolling. Validate terminology and onboarding effort with local buyers. |
| Accountant | A rebate can already be embedded in a later invoice. The same source rows could be counted twice, a return might arrive after close, and updated extracts can make an approval stale. | Split target eligibility, reward basis, returns, existing credits and paid settlements. Link offsets and returns to their origin where required. Reserve source identifiers within each supplier, tie to independent totals and invalidate approval on refresh. Use the ZATCA example and independent oracle in regression tests. |
| Investor | Free analysis could turn into expensive data cleaning. Saudi filings describe material incentives but give no estimate of missed rebates in the target segment. | Offer a bounded assessment and price a fixed subscription as a hypothesis. Measure repeat use, benefit net of effort, and support per close. Use the buyer qualification and commercial stop conditions in MARKET.md. |
| Security engineer | A stale decision, altered snapshot, missing reservation or concurrent request could cause duplicate collection. Imports and data exports expand exposure. | Bind approval to the current version, recheck roles during writes, and check reservation, receipt and journal integrity. Automated tests cover rollback, scoped routes and real PostgreSQL concurrency. Guard uploads and preserve normalized data only. Independent production security review and identity integration remain buyer deployment requirements. |
| Competitor | Free calculators and ERP modules already calculate tiers. File preparation can cost more time than a saved workbook. | Focus on tied-out, reproducible evidence and an independent close. Document actual limitations of vendor exports and demand line detail for scoped agreements. Benchmark against the buyer's workbook using an approved pilot. |

## Remaining acceptance boundaries

Contract clauses and settlement proof are referenced and attested by humans. This release does not fetch them from vendors or verify them against a live ledger. Import schemas are documented for manual mapping. Agreements involving services, growth, stacked terms or currencies outside SAR require a separate manual assessment. A submitted case with settlement history preserves the sent amount. Resolve later commercial adjustments in the customer's ledger and record reversals or a disputed/declined balance in MIZAN.

Before onboarding production data, validate two completed periods against a Saudi controller's independently prepared schedule, verify the actual file formats, check access and restore on the target infrastructure, clear the brand and hosting terms, and obtain qualified local professional review. Before calling the business commercially validated, run the paid repeat-use tests in MARKET.md. No income, customer adoption, regulatory sign-off or recovery rate has been verified.
