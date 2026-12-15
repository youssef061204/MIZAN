const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const baseURL = process.env.MIZAN_TEST_URL || "http://127.0.0.1:8786";
const executablePath = process.env.MIZAN_CHROME || undefined;

(async () => {
  const browser = await chromium.launch({ executablePath });
  try {
    const page = await browser.newPage({ baseURL, locale: "en-US", viewport: { width: 1440, height: 960 } });
    const failed = [];
    page.on("pageerror", error => failed.push(error.message));
    page.on("response", response => { if (response.status() >= 500) failed.push(response.url()); });
    async function login(role) {
      await page.goto("/login/");
      await page.getByLabel("Username").fill("demo-" + role);
      await page.getByLabel("Password").fill("Mizan-local-demo-2026!");
      await page.getByRole("button", { name: "Sign in", exact: true }).click();
      await page.waitForURL(baseURL + "/");
    }
    const fill = (name, value) => page.locator(`[name="${name}"]`).fill(value);
    async function doAction(action, note, fields = {}) {
      const form = page.locator(`form.action:has(input[name="action"][value="${action}"])`);
      await form.locator("..").locator("summary").evaluate(summary => { summary.parentElement.open = true; });
      await form.locator('[name="note"]').fill(note);
      if (await form.locator('[name="attest"]').count()) await form.locator('[name="attest"]').check();
      for (const [key, value] of Object.entries(fields)) await form.locator(`[name="${key}"]`).fill(value);
      await form.locator("button").click();
      await page.getByRole("status").getByText("Recorded in the activity log.").waitFor();
    }
    const day = delta => new Date(Date.now() + 3 * 3600000 + delta * 86400000).toISOString().slice(0, 10);
    await login("preparer");
    await page.getByRole("heading", { name: "Rebate workspace" }).waitFor();
    await page.screenshot({ path: ".local/overview.png", fullPage: true });
    await page.getByRole("link", { name: "New agreement" }).click();
    const ref = "E2E-" + Date.now();
    await fill("name", "Fictional test trading");
    await fill("supplier", ref);
    await fill("ref", ref);
    await fill("clause", "Synthetic § 5");
    await fill("start", day(-10));
    await fill("end", day(-2));
    await fill("deadline", day(10));
    await page.locator('[name="rate"]').first().fill("10");
    await page.locator('[name="qualified"]').check();
    await page.getByRole("button", { name: "Save and import" }).click();
    await page.waitForURL("**/import/");
    const caseURL = page.url().replace("import/", "");
    await fill("cutoff", day(0));
    await fill("count", "2");
    await fill("control", "9800");
    const csv = "supplier,kind,doc,date,amount,currency\n" +
      `${ref},purchase,INV-001,${day(-3)},10000,SAR\n${ref},credit,CN-001,${day(-1)},200,SAR\n`;
    await page.locator('[name="file"]').setInputFiles({ name: "test.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
    await page.getByRole("button", { name: "Preview import" }).click();
    await page.getByRole("heading", { name: "Preview", exact: true }).waitFor();
    await page.getByText("800.00", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Save assessment" }).click();
    await page.waitForURL(caseURL);
    assert.equal((await page.request.get(caseURL + "request/")).status(), 403);
    await page.getByRole("button", { name: "Sign out" }).click();
    await login("reviewer");
    await page.goto(caseURL);
    await doAction("approve", "Controller independently checked contract, figures and AP");
    await page.getByRole("link", { name: "Supplier packet" }).click();
    await page.getByRole("heading", { name: "Supplier reconciliation request" }).waitFor();
    assert.equal(await page.getByText("Controller independently checked", { exact: false }).count(), 0);
    await page.pdf({ path: ".local/request.pdf", format: "A4" });
    await page.goto(caseURL);
    await page.getByRole("button", { name: "Sign out" }).click();
    await login("preparer");
    await page.goto(caseURL);
    await doAction("submit", "Supplier email ref 1");
    await page.getByRole("button", { name: "Sign out" }).click();
    await login("reviewer");
    await page.goto(caseURL);
    await doAction("settle", "Applied AP offset ref 123", { ref: "AP-001", amount: "800", date: day(0) });
    await page.getByText("Settled", { exact: true }).waitFor();
    await doAction("reverse", "Offset reversed in AP");
    await page.getByText("Disputed", { exact: true }).waitFor();
    const exportResponse = await page.request.get(caseURL + "evidence/");
    const evidence = await exportResponse.json();
    assert.equal(evidence.versions[0].summary.gap, 80000);
    assert.equal(evidence.journal.at(-1).action, "reverse");

    await page.setViewportSize({ width: 360, height: 800 });
    await page.getByRole("button", { name: "العربية" }).click();
    await page.locator('html[dir="rtl"]').waitFor();
    await page.getByRole("heading", { name: "Fictional test trading" }).waitFor();
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: ".local/detail-ar.png", fullPage: true });
    await page.goto("/");
    await page.getByRole("heading", { name: "متابعة خصومات الموردين" }).waitFor();
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: ".local/overview-ar.png", fullPage: true });
    assert.deepEqual(failed, []);
    console.log("Browser workflow passed in English and Arabic, including printable packet and verified reversal.");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
