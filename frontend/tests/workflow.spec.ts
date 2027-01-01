import { test, expect } from "@playwright/test";
test("sign in, authorize, acquire, analyze and export", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const click = async (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@tracevault.local");
  await page.getByLabel("Password").fill(process.env.ADMIN_PASSWORD!);
  await click("Sign in");
  await click("New case");
  await page.getByLabel("Case name").fill("Test investigation " + Date.now());
  await page.getByLabel("Legal authorization").fill("Simulated lab data only");
  await click("Create case");
  await page.getByText("View devices").click();
  await click("Register device");
  await page.getByLabel("Device name").fill("Lab camera");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Register device" })
    .click();
  await click("Test connection");
  await expect(page.getByText("Connection successful")).toBeVisible();
  await click("Start acquisition");
  await expect(page.getByText("Complete", { exact: true })).toBeVisible({
    timeout: 30000,
  });
  await page.locator(".tabs").getByText("Logs").click();
  await expect(page.getByText("Repeated failed logins")).toBeVisible();
  await page.getByText("Record 5", { exact: true }).click();
  await expect(page.getByText("Chain of custody")).toBeVisible();
  await page.locator(".tabs").getByText("Reports").click();
  await click("New report");
  await click("Generate report");
  const downloading = page.waitForEvent("download", { timeout: 35000 });
  await page
    .getByRole("button", { name: "Download" })
    .click({ timeout: 35000 });
  const file = await downloading;
  expect(file.suggestedFilename()).toContain(".pdf");
  expect(await file.failure()).toBeNull();
  expect(errors).toEqual([]);
});
