import { test, expect, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@tracevault.local");
  await page.getByLabel("Password").fill(process.env.ADMIN_PASSWORD!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.locator(".stat").first().waitFor();
}
test("image, annotate, verify and validate a signed evidence package offline", async ({
  page,
}, testInfo) => {
  test.setTimeout(120000);
  await login(page);
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const tab = (label: string) =>
    page.locator(".tabs").getByText(label, { exact: true }).click();
  await button("New case").click();
  await page.getByLabel("Case name").fill("Preservation " + Date.now());
  await button("Create case").click();
  await button("Record authorization").click();
  await page
    .getByLabel("Legal authorization")
    .fill("Controlled training materials");
  await button("Save changes").click();
  await page.getByText("Controlled training materials").waitFor();
  await tab("Devices");
  await button("Register device").click();
  await page.getByLabel("Device name").fill("Training card");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Register device" })
    .click();
  await page.getByLabel("Available artifacts").selectOption("training.img");
  await button("Start acquisition").click();
  await page.getByText("Complete", { exact: true }).waitFor({ timeout: 35000 });
  await page.locator(".hash").first().click();
  await page.getByText("training.img", { exact: true }).click();
  await page.getByText(/2,048 sectors/).waitFor();
  await page.getByPlaceholder("Add tag").fill("priority");
  await button("Add tag").click();
  await page.getByRole("button", { name: /priority/ }).waitFor();
  await page.getByPlaceholder("Add note").fill("Seal checked");
  await button("Add note").click();
  await expect(page.getByText("Seal checked")).toBeVisible();
  await button("Hex").click();
  await expect(page.locator("pre").last()).toContainText("00000000");
  await button("Verify integrity").click();
  await expect(page.getByRole("status")).toContainText("Verified");
  await tab("Integrity");
  await button("Verify all evidence").click();
  await expect(page.getByText("1 verified", { exact: true })).toBeVisible();
  const download = async (text: string, file: string) => {
    const waiting = page.waitForEvent("download", { timeout: 40000 });
    await page.getByText(text, { exact: true }).click({ timeout: 40000 });
    const path = testInfo.outputPath(file);
    await (await waiting).saveAs(path);
    return path;
  };
  const pem = await download("Download public key", "key.pem");
  await button("Create signed package").click();
  const zip = await download("Download ZIP", "case.zip");
  const res = execFileSync(process.env.PYTHON || "python3", [
    "../backend/verify_package.py",
    zip,
    "--key",
    pem,
  ]);
  expect(JSON.parse(res.toString()).items).toBe(1);
});
test("dashboard interactions, policy, accounts, access denial and audit export", async ({
  page,
}) => {
  await login(page);
  const btn = (name: string) => page.getByRole("button", { name, exact: true });
  await page.getByLabel("Activity period").selectOption("7");
  await page.getByTitle("Toggle theme").click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByTitle("Toggle theme").click();
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder("Find a page, case or ID").fill("Settings");
  await page.getByRole("dialog").getByText("Settings").click();
  await btn("Recheck").click();
  await page.getByText("Audit chain", { exact: true }).waitFor();
  await btn("Save settings").click();
  await expect(page.getByRole("status")).toContainText("Settings updated");
  await page.goto("/admin/users");
  await btn("New user").click();
  const email = "readonly" + Date.now() + "@fixture.local";
  await page.getByLabel("Name", { exact: true }).fill("Acceptance reader");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/Password/).fill("temporary-fixture-password");
  await btn("Save user").click();
  const row = page.locator(".listrow").filter({ hasText: email });
  await row.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Account enabled").uncheck();
  await btn("Save user").click();
  await expect(row).toContainText("Disabled");
  await page.goto("/admin/audit");
  await page.getByPlaceholder("Actor, case or action").fill(email);
  await expect(page.locator(".listrow").first()).toContainText(email);
  const downloading = page.waitForEvent("download");
  await btn("Download").click();
  expect((await downloading).suggestedFilename()).toBe("audit.csv");
  await page.goto("/profile");
  await btn("Sign out").click();
  await expect(btn("Sign in")).toBeVisible();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("temporary-fixture-password");
  await btn("Sign in").click();
  await expect(page.getByRole("alert")).toContainText("disabled");
});
test("upload a capture, search its flows, review findings and export both data formats", async ({
  page,
}) => {
  test.setTimeout(120000);
  await login(page);
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const tab = (label: string) =>
    page.locator(".tabs").getByText(label, { exact: true }).click();
  const caseName = "Network acceptance " + Date.now();
  await button("New case").click();
  await page.getByLabel("Case name").fill(caseName);
  await page.getByLabel("Legal authorization").fill("Synthetic PCAP");
  await button("Create case").click();
  await tab("Network");
  await button("Import PCAP or capture").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Device name").fill("Test router");
  await dialog.getByLabel("Device type").selectOption("Router");
  await dialog.getByRole("button", { name: "Register device" }).click();
  await page
    .getByLabel("Evidence file")
    .setInputFiles("../sample-data/traffic.pcap");
  await page.getByLabel("Evidence type").selectOption("Network capture");
  await button("Start acquisition").click();
  await page.getByText("Complete", { exact: true }).waitFor({ timeout: 30000 });
  await tab("Network");
  await expect(page.getByText("Traffic on this page")).toBeVisible();
  await page.getByPlaceholder("Keyword or rule").fill("hub.example");
  await button("Apply").click();
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await expect(page.locator("tbody")).toContainText("DNS");
  await button("Reset").click();
  await expect(page.locator("tbody tr")).toHaveCount(8);
  await tab("Alerts");
  await expect(page.locator("tbody")).toContainText("Unencrypted service");
  await tab("Timeline");
  await expect(page.locator("tbody")).toContainText("Acquired traffic.pcap");
  await tab("Reports");
  for (const format of ["CSV", "JSON"]) {
    await button("New report").click();
    await dialog.getByLabel("Format").selectOption(format);
    await dialog.getByLabel("Charts").uncheck();
    await button("Generate report").click();
    const row = page
      .locator(".listrow")
      .filter({ hasText: format + " · Complete" });
    await row.getByText("Preview").waitFor({ timeout: 30000 });
    const download = page.waitForEvent("download");
    await row.getByText("Download").click();
    expect((await download).suggestedFilename()).toContain(
      "." + format.toLowerCase(),
    );
  }
  await tab("Devices");
  await page.getByText("Test router", { exact: true }).click();
  await button("Edit device").click();
  await dialog.getByLabel("Device name").fill("Updated router");
  await button("Save device").click();
  await expect(page.getByText("Updated router", { exact: true })).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await button("Retire device").click();
  await expect(
    page.getByText("Register a device to collect evidence."),
  ).toBeVisible();
  await tab("Evidence");
  await expect(page.getByText("traffic.pcap", { exact: true })).toBeVisible();
});

test("select a sensor channel, zoom, filter by alerts and handle no matches", async ({
  page,
}) => {
  await login(page);
  const cases = await (await page.request.get("/api/v1/cases")).json();
  const sensorCase = cases.find(
    (c: { name: string }) => c.name === "Warehouse Sensor Tampering",
  );
  await page.goto("/cases/" + sensorCase.id + "/sensors");
  const channel = page
    .locator("select")
    .filter({ has: page.locator("option", { hasText: "humidity" }) });
  await channel.selectOption({ index: 1 });
  await expect(channel.locator("option:checked")).toHaveText(
    /temperature|humidity/,
  );
  const handle = page.locator(".recharts-brush-traveller").first();
  await expect(handle).toBeVisible();
  await handle.scrollIntoViewIfNeeded();
  await handle.hover();
  const start = (await handle.boundingBox())!;
  await page.mouse.move(start.x + 2, start.y + 10);
  await page.mouse.down();
  await page.mouse.move(start.x + 100, start.y + 10, { steps: 8 });
  await page.mouse.up();
  await expect
    .poll(async () => (await handle.boundingBox())!.x)
    .toBeGreaterThan(start.x);
  const btn = (name: string) => page.getByRole("button", { name, exact: true });
  await page.getByLabel("Flagged only").check();
  await btn("Apply").click();
  await expect(page.locator("tbody")).toContainText("Missing interval");
  await page.getByPlaceholder("Keyword or rule").fill("absent-fixture-12345");
  await btn("Apply").click();
  await expect(page.getByText("No events match these filters.")).toBeVisible();
  await btn("Reset").click();
  await expect(handle).toBeVisible();
});

test("save case access, reload, revoke membership and remove an empty case", async ({
  page,
}) => {
  await login(page);
  const btn = (name: string) => page.getByRole("button", { name, exact: true });
  await btn("New case").click();
  const name = "Disposable membership " + Date.now();
  await page.getByLabel("Case name").fill(name);
  await btn("Create case").click();
  const investigator = page.getByLabel(/Maya Chen/);
  await investigator.check();
  await btn("Save members").click();
  await expect(page.getByRole("status")).toContainText("Members saved");
  await page.reload();
  await expect(investigator).toBeChecked();
  await investigator.uncheck();
  await btn("Save members").click();
  await expect(page.getByRole("status")).toContainText("Members saved");
  await page.reload();
  await expect(investigator).not.toBeChecked();
  page.once("dialog", (dialog) => dialog.accept());
  await btn("Remove case").click();
  await expect(page).toHaveURL(/\/cases$/);
  const cases = await (await page.request.get("/api/v1/cases")).json();
  expect(cases.some((c: { name: string }) => c.name === name)).toBeFalsy();
});
