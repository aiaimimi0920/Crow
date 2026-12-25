import { expect, test } from "@playwright/test";

test("collection browse keeps ten rows readable and reveals only applicable region levels", async ({ page, baseURL }, info) => {
  const writes: string[] = [];
  await page.context().route("**/*", (route) => {
    const request = route.request();
    if (request.method() !== "GET") writes.push(request.method());
    return request.url().startsWith(`${baseURL}/`) ? route.continue() : route.abort();
  });
  await page.setViewportSize({ width: 1120, height: 760 });
  await page.goto("/");
  await expect(page.locator(".metric-card")).toHaveCount(3);
  const rows = page.locator("#items tr.item-row");
  await expect(rows).toHaveCount(10);
  await expect(rows.last()).toBeInViewport({ ratio: 1 });
  await expect(rows.first()).not.toHaveAttribute("tabindex");
  await expect(rows.first().locator("a")).toHaveAttribute("rel", "noopener noreferrer");
  await expect(page.locator("#windowRefresh")).toHaveCount(0);
  await page.screenshot({ path: info.outputPath("browse.png") });
  await page.locator("#toggleRegions").click();
  await expect(page.locator(".province-tab").first()).toBeVisible();
  await expect(page.locator(".region-level:visible")).toHaveCount(1);
  await expect(rows.nth(7)).toBeInViewport({ ratio: 1 });
  await page.screenshot({ path: info.outputPath("province.png") });
  await page.locator('[data-province="浙江省"]').click();
  await expect(page.locator(".region-level:visible")).toHaveCount(2);
  await page.locator('[data-city="杭州市"]').click();
  await expect(page.locator(".region-level:visible")).toHaveCount(3);
  await expect(page.locator("#regionSelection")).toContainText("选定区县后筛选商品");
  const district = page.waitForRequest("**/api/collection/items?*location_code=330106");
  await page.locator('[data-location-code="330106"]').click();
  await district;
  await expect(page.locator("#regionSelection")).toHaveText("浙江省 / 杭州市 / 西湖区");
  await expect(page.locator("#listStatus")).not.toContainText("加载中");
  await expect(page.locator("#resetRegionLinks")).toBeVisible();
  await page.screenshot({ path: info.outputPath("district.png") });
  await page.locator("#toggleRegions").click();
  await expect(page.locator("#resetRegionLinks")).toBeHidden();
  await expect(page.locator("#regionSelection")).toContainText("西湖区");
  expect(writes).toEqual([]);
});

test("keyboard detail reading, paging and narrow layouts preserve context", async ({ page }, info) => {
  await page.setViewportSize({ width: 1120, height: 760 });
  await page.goto("/");
  await page.locator('[data-stage="details"]').click();
  const first = page.locator("tr.item-row[tabindex]").first();
  await first.press("Enter");
  await expect(page.locator("#detailHtmlText")).toContainText("离线采集原文");
  await expect(page.locator("#detailTitle")).toBeFocused();
  await page.screenshot({ path: info.outputPath("detail.png") });
  await page.keyboard.press("Escape");
  await expect(first).toBeFocused();
  await first.press("Space");
  await expect(page.locator("#detailPanel")).toBeVisible();
  await page.locator("#next").click();
  await expect(page.locator("#detailPanel")).toBeHidden();
  await page.locator('[data-stage="analysis"]').click();
  await expect(first).toContainText("AI 已分析");
  await first.press("Enter");
  await expect(page.locator("#standardizedRows")).toContainText("完整地址");
  for (const width of [1120, 980, 720, 480, 360]) {
    await page.setViewportSize({ width, height: 760 });
    await expect(page.locator(".table-wrap")).toBeVisible({ visible: width >= 980 });
    await expect(page.locator("#closeDetail")).toBeInViewport();
    expect(await page.locator("main, .table-wrap, #detailPanel").evaluateAll((nodes) => nodes.every((node) => node.scrollWidth <= node.clientWidth))).toBe(true);
    if ([980, 480].includes(width)) await page.screenshot({ path: info.outputPath(`analysis-${width}.png`) });
  }
  await page.locator("#editButton").click();
  await page.keyboard.press("Escape");
  await expect(page.locator(".editable-field").first()).toBeVisible();
  await page.locator("#editButton").click();
  await page.locator("#closeDetail").click();
  await expect(first).toBeFocused();
  expect(await first.evaluate((row) => row.getBoundingClientRect().height)).toBeLessThan(80);
  expect(await page.locator(".table-wrap").evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("narrow-list.png") });
});

test("unusable URLs are not links, long URLs keep the original target without stretching the list", async ({ page }) => {
  const source = `https://example.invalid/item?name=${"x".repeat(500)}`;
  await page.route("**/api/collection/items?*", (route) => route.fulfill({ json: { items: [
    { item_id: "broken", source_url: "javascript:alert(1)" },
    { item_id: "valid", source_url: source },
  ] } }));
  await page.goto("/");
  await expect(page.locator("#items a")).toHaveCount(1);
  await expect(page.locator("#items a")).toHaveAttribute("href", source);
  await expect(page.locator("#items a")).toHaveAttribute("title", source);
  expect(await page.locator(".table-wrap").evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true);
});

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
