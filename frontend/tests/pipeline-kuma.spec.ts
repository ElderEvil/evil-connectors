import { expect, test, type Page } from "@playwright/test"

async function open(page: Page, available = true) {
  const job = {
    id: crypto.randomUUID(),
    name: "Hourly orders",
    source_id: "orders",
    destination_id: "warehouse",
    target: "orders",
    interval_minutes: 60,
    status: "succeeded",
    last_rows: 346,
    kuma_enabled: available,
    kuma_failed: available,
  }
  const writes: unknown[] = []
  const connections = [
    { name: "Shop", id: "orders", driver: "sqlite" },
    { name: "Warehouse", id: "warehouse", driver: "duckdb", can_write: true },
  ]
  await page.route("**/api/v1/connectors/?**", (r) =>
    r.fulfill({ json: { data: connections, count: 2 } }),
  )
  await page.route("**/api/v1/pipelines/**", (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname.split("/").pop()
    if (path === "overview")
      return r.fulfill({
        json: {
          kuma_available: available,
          online: true,
          running: 0,
          scheduled: 0,
          failed: 0,
        },
      })
    if (path === "sql") return r.fulfill({ json: "SELECT * FROM orders" })
    if (path === "kuma-test") return r.fulfill({ json: { accepted: false } })
    if (req.method() === "GET") return r.fulfill({ json: [job] })
    writes.push(req.postDataJSON())
    job.kuma_enabled = !!req.postDataJSON().kuma_url
    return r.fulfill({ json: job })
  })
  await page.goto("/pipelines")
  const card = page.getByRole("article").filter({ hasText: job.name })
  await expect(card).toBeVisible()
  await card.getByRole("button", { name: job.name }).click()
  const dialog = page.getByRole("dialog")
  return {
    card,
    dialog,
    writes,
    toggle: dialog.getByLabel("Alert with Uptime Kuma"),
  }
}
test("alerts are hidden without deployment configuration", async ({ page }) => {
  const { card, dialog, toggle } = await open(page, false)
  await card.getByText("Edit", { exact: true }).click()
  await expect(dialog).toBeVisible()
  await expect(toggle).toHaveCount(0)
})
test("test, remove and replace a Push link without copying it", async ({
  page,
}) => {
  await page.addInitScript(() =>
    Object.defineProperty(navigator, "clipboard", { value: undefined }),
  )
  const { card, dialog, writes, toggle } = await open(page)
  await expect(card.getByText(/last alert failed/i)).toBeVisible()
  await card.getByText("Duplicate", { exact: true }).click()
  await expect(toggle).not.toBeChecked()
  await toggle.check()
  await expect(dialog.getByLabel("Push link")).toHaveValue("")
  await dialog.getByLabel("Schedule").selectOption({ label: "Manual only" })
  await expect(dialog.getByText(/idle/i)).toBeVisible()
  await dialog.getByText("Cancel", { exact: true }).click()
  await card.getByText("Edit", { exact: true }).click()
  await expect(toggle).toBeChecked()
  await expect(dialog.getByLabel("Push link")).toHaveValue("")
  await expect(dialog.getByLabel("Kuma heartbeat interval")).toHaveValue("3720")
  await dialog.getByRole("button", { name: "Copy interval" }).click()
  await expect(dialog.getByText("Press Ctrl/Cmd+C to copy.")).toBeVisible()
  await dialog.getByText("Send test", { exact: true }).click()
  await expect(dialog.getByText(/Test failed/)).toBeVisible()
  await toggle.uncheck()
  await dialog.getByText("Save changes", { exact: true }).click()
  await expect(dialog).toBeHidden()
  expect(writes[0]).toMatchObject({ kuma_url: null })
  await card.getByText("Edit", { exact: true }).click()
  await toggle.check()
  const link =
    "https://monitor.example/api/push/" +
    crypto.randomUUID().replaceAll("-", "")
  await dialog.getByLabel("Push link").fill(link)
  await dialog.getByText("Save changes", { exact: true }).click()
  await expect(dialog).toBeHidden()
  expect(writes[1]).toMatchObject({ kuma_url: link })
})
