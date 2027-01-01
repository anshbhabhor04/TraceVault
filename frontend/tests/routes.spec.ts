import { test, expect } from "@playwright/test";
test("seeded page inventory, desktop and phone", async ({ page }) => {
  test.setTimeout(180000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (res) => {
    if (res.status() >= 400) errors.push(res.status() + " " + res.url());
  });
  await page.goto("/login");
  if (process.env.ADMIN_PASSWORD) {
    await page.getByLabel("Email").fill("admin@tracevault.local");
    await page.getByLabel("Password").fill(process.env.ADMIN_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
  } else
    await page.getByRole("button", { name: "Open demo workspace" }).click();
  await page.locator(".stat").first().waitFor();
  const get = async (path: string) =>
    (await page.request.get("/api/v1" + path)).json();
  const cs = await get("/cases");
  const c = cs.find((x) => x.name === "Smart Home Intrusion");
  const base = "/cases/" + c.id;
  const item = (await get(base + "/evidence"))[0],
    device = (await get(base + "/devices"))[0];
  const routes = [
    "/dashboard",
    "/cases",
    "/devices",
    "/acquisitions",
    "/evidence",
    "/reports",
    "/alerts",
    "/admin/users",
    "/admin/audit",
    "/admin/settings",
    "/profile",
    base,
    ...[
      "devices",
      "acquisitions",
      "evidence",
      "logs",
      "sensors",
      "network",
      "timeline",
      "integrity",
      "alerts",
      "reports",
      "devices/" + device.id,
      "evidence/" + item.id,
    ].map((k) => base + "/" + k),
    "/unknown",
  ];
  for (const path of routes) {
    await page.goto(path);
    await page.locator("main h1").waitFor();
    await page.locator(".spin").first().waitFor({ state: "hidden" });
    await expect(page.getByText("Retry", { exact: true })).toHaveCount(0);
    for (const width of [1366, 390]) {
      await page.setViewportSize({ width, height: 822 });
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth,
      );
      if (overflow > 1)
        errors.push(path + " at " + width + " overflow " + overflow);
    }
  }
  expect(errors).toEqual([]);
});
