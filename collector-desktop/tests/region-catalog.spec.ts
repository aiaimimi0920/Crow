import { test, expect } from "@playwright/test";

test("district can filter results before the nationwide progress query finishes", async ({ page }) => {
  const district = { location_code: "440115", province: "广东省", city: "广州市", district: "南沙区" };
  let release!: () => void;
  const hold = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/collection/regions?*", async route => {
    if (new URL(route.request().url()).searchParams.get("view") === "catalog") {
      await route.fulfill({ json: { view: "catalog", regions: [district] } });
    } else {
      await hold;
      await route.fulfill({ json: { regions: [{ ...district, completed: true, status_label: "本轮完成" }] } });
    }
  });
  try {
    await page.goto("/");
    await page.getByRole("button", { name: "筛选地区", exact: true }).click();
    const province = page.locator('.province-tab[data-province="广东省"]');
    await expect(province).toContainText("进度待更新");
    await province.click();
    await page.locator('.city-tab[data-city="广州市"]').click();
    const requested = page.waitForRequest(req => new URL(req.url()).searchParams.get("location_code") === "440115");
    await page.locator('.district-tab[data-location-code="440115"]').click();
    await requested;
    release();
    await expect(province).toContainText("本轮完成");
  } finally { release(); }
});
