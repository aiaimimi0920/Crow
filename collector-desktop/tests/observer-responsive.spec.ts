import { expect, test } from "@playwright/test";

test("collapsed regions cost no request; slow visible filters do not block an unfiltered table", async ({ page }) => {
  let regions = 0;
  let release!: () => void;
  const gate = new Promise<void>((done) => { release = done; });
  await page.route("**/api/collection/regions?*", async (route) => {
    regions += 1;
    await gate;
    await route.fulfill({ json: { regions: [] } });
  });
  let lists = 0;
  await page.route("**/api/collection/items?*", (route) => {
    lists += 1;
    const url = new URL(route.request().url());
    expect(url.searchParams.get("view")).toBe("table");
    const first = url.searchParams.get("offset") === "0";
    return route.fulfill({ json: { items: [{ item_id: `${url.searchParams.get("stage")}-${first ? "a" : "b"}` }], has_more: first } });
  });
  await page.goto("/");
  await expect(page.locator("#items")).toContainText("links-a");
  expect(regions).toBe(0);
  await expect(page.locator("#listStatus")).not.toContainText("共");
  await page.locator("#next").click();
  await expect(page.locator("#items")).toContainText("links-b");
  await expect(page.locator("#next")).toBeDisabled();
  await page.locator("#toggleRegions").click();
  try {
    await expect.poll(() => regions).toBe(1);
    await page.locator('[data-stage="details"]').click();
    await expect(page.locator("#items")).toContainText("details-a");
    await page.locator("#openOperations").click();
    const before = lists;
    const overview = page.waitForResponse("**/api/collection/overview");
    await page.locator("#operationsRefresh").click();
    await overview;
    expect(lists).toBe(before);
  } finally { release(); }
});

test("list failure does not invalidate a healthy operations overview", async ({ page }) => {
  await page.route("**/api/collection/items?*", (route) => route.fulfill({ status: 503, body: "{}" }));
  await page.goto("/");
  await expect(page.locator("#listStatus")).toContainText("列表读取失败");
  await expect(page.locator("#connectionStatus")).toContainText("已连接");
  await expect(page.locator("#overviewNotice")).toBeHidden();
});

test("switching API from settings invalidates old rows before returning to collection", async ({ page, baseURL }) => {
  const old = new URL(baseURL!).origin;
  const alternate = old.replace("127.0.0.1", "localhost");
  await page.context().route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/collection/items") {
      return route.fulfill({ json: { items: [{ item_id: url.origin === old ? "old-address" : "new-address" }], has_more: false } });
    }
    if (url.origin === alternate) return route.fulfill({ json: {} });
    return route.continue();
  });
  await page.goto("/");
  await expect(page.locator("#items")).toContainText("old-address");
  await page.locator("#openSettings").click();
  await page.locator("#apiBase").fill(alternate);
  await page.locator("#applyApiBase").click();
  await expect(page.locator("#items")).not.toContainText("old-address");
  await page.locator("#openCollection").click();
  await expect(page.locator("#items")).toContainText("new-address");
});
