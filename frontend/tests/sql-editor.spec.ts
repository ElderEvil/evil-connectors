import { expect, test, type Page } from "@playwright/test"
import { expectSql, sqlEditor } from "./utils/sqlEditor"

async function workspace(
  page: Page,
  width: number,
  columns?: () => Promise<boolean>,
) {
  await page.setViewportSize({ width, height: 900 })
  const id = "00000000-0000-4000-8000-000000000045"
  const connection = {
    id,
    name: "Warehouse",
    driver: "sqlite",
    can_write: true,
  }
  const requests: string[] = []
  const lookups: string[] = []
  let release!: () => void
  const pending = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route("**/api/v1/dashboard", (r) =>
    r.fulfill({ json: { connections: [connection], saved: [] } }),
  )
  await page.route("**/dashboard/connections/" + id + "/visit", (r) =>
    r.fulfill({ status: 204 }),
  )
  await page.route("**/connectors/" + id + "**", async (r) => {
    const path = new URL(r.request().url()).pathname.split(id)[1]!
    if (!path) return r.fulfill({ json: connection })
    if (path === "/catalog/schemas")
      return r.fulfill({ json: { schemas: ["main"] } })
    if (path === "/catalog/tables")
      return r.fulfill({
        json: {
          tables: ["orders", "customers"].map((name) => ({
            name,
            schema_name: "main",
            kind: "table",
          })),
        },
      })
    if (path.endsWith("/columns")) {
      lookups.push(path)
      if (columns && !(await columns())) return r.fulfill({ status: 503 })
      return r.fulfill({
        json: {
          columns: [{ name: "customer_city" }],
          table_name: "orders",
          schema_name: "main",
        },
      })
    }
    if (path === "/query" || path === "/execute") {
      const { sql } = r.request().postDataJSON()
      requests.push(sql)
      if (sql === "SELECT 10") await pending
      return r.fulfill({
        json: {
          columns: ["answer"],
          rows: [[sql.slice(7)]],
          row_count: 1,
          truncated: false,
          duration_ms: 5,
        },
      })
    }
    return r.abort()
  })
  await page.goto("/connections/" + id + "?tab=sql")
  const editor = sqlEditor(page)
  await expect(editor).toBeVisible()
  return { editor, requests, lookups, release }
}

for (const width of [1280, 1440]) {
  test("keyboard SQL and catalog suggestions at " + width, async ({ page }) => {
    const { editor, requests, lookups } = await workspace(page, width)
    await expect(
      page.getByRole("button", { name: "orders", exact: true }),
    ).toBeVisible()
    for (
      let i = 0;
      i < 50 && !(await editor.evaluate((e) => document.activeElement === e));
      i++
    )
      await page.keyboard.press("Tab")
    await expect(editor).toBeFocused()
    const box = page.locator(".sql-input")
    const height = await box.evaluate((el) => el.clientHeight)
    await page.keyboard.press("Alt+ArrowDown")
    await expect
      .poll(() => box.evaluate((el) => el.clientHeight))
      .toBeGreaterThan(height)
    await page.keyboard.press("Alt+ArrowUp")
    await page.keyboard.type("SELECT * FROM ord")
    await expect(editor.locator(".tok-keyword").first()).toHaveText("SELECT")
    const option = page.locator(
      '.cm-tooltip-autocomplete [aria-selected="true"]',
    )
    await expect(option).toContainText("orders")
    await page.keyboard.press("Enter")
    await expectSql(page, "SELECT * FROM orders")
    await expect.poll(() => lookups.length).toBe(1)
    expect(lookups[0]).toContain("/orders/")
    await page.keyboard.type(" WHERE customer_c")
    await expect(option).toContainText("customer_city")
    await page.keyboard.press("Enter")
    await expectSql(page, "SELECT * FROM orders WHERE customer_city")
    await page.keyboard.press("Control+/")
    await expectSql(page, "-- SELECT * FROM orders WHERE customer_city")
    await page.keyboard.press("Control+z")
    await expectSql(page, "SELECT * FROM orders WHERE customer_city")
    await page.keyboard.press("Control+f")
    await expect(page.locator(".cm-search input").first()).toBeFocused()
    await page.keyboard.press("Escape")
    await page.keyboard.press("Control+k")
    await expect(
      page.getByRole("combobox", { name: "Search workspace" }),
    ).toBeFocused()
    await page.keyboard.press("Escape")
    await expect(editor).toBeFocused()
    await page.keyboard.press("Control+a")
    await page.keyboard.insertText("SELECT 20;\nSELECT 30")
    await page.keyboard.press("Control+Home")
    await expect(page.getByText("Statement at line 1")).toBeVisible()
    await page.keyboard.press("Control+Enter")
    await expect(page.getByRole("cell", { name: "20" })).toBeVisible()
    await page.keyboard.press("Control+End")
    await page.keyboard.press("Shift+Home")
    await expect(page.getByText("Selection", { exact: true })).toBeVisible()
    await page.keyboard.press("Control+Enter")
    await expect(page.getByRole("cell", { name: "30" })).toBeVisible()
    expect(requests).toEqual(["SELECT 20", "SELECT 30"])
    await page.keyboard.press("Tab")
    await expect(page.getByRole("button", { name: "Run query" })).toBeFocused()
  })

  test("tabs own results and protect writes at " + width, async ({ page }) => {
    const { editor, requests, release } = await workspace(page, width)
    const button = (name: string | RegExp) => page.getByRole("button", { name })
    await editor.fill("SELECT 10")
    await editor.press("Control+Enter")
    await expect.poll(() => requests.length).toBe(1)
    await button("New query tab").click()
    await expectSql(page, "")
    await expect(button("Read-only")).toHaveAttribute("aria-pressed", "true")
    const dialog = page.waitForEvent("dialog")
    page.once("dialog", (d) => d.dismiss())
    await page.getByRole("link", { name: "Dashboard" }).click()
    expect((await dialog).message()).toContain("still running")
    await editor.fill("SELECT 40")
    await button("Run query").click()
    await expect(page.getByRole("cell", { name: "40" })).toBeVisible()
    release()
    await expect(button(/^Query 1/).locator("svg")).toHaveCount(0)
    await expect(page.getByRole("cell", { name: "40" })).toBeVisible()
    await button(/^Query 1/).click()
    await expectSql(page, "SELECT 10")
    await expect(page.getByRole("cell", { name: "10" })).toBeVisible()
    await button("Read / Write").click()
    for (const sql of [
      "DO $$ BEGIN DELETE FROM orders; END $$;",
      "SELECT 'a;b'; DELETE FROM orders",
      "/* ; */ DELETE FROM orders",
      "BEGIN; UPDATE orders SET id=1; END",
    ]) {
      await editor.fill(sql)
      await editor.press("Control+Enter")
      await expect(button("Execute statement")).toBeDisabled()
      await expect(page.getByText("Select one statement to run")).toBeVisible()
    }
    await button(/^Query 2/).click()
    await expect(button("Read-only")).toHaveAttribute("aria-pressed", "true")
    await expectSql(page, "SELECT 40")
    await expect(page.getByRole("cell", { name: "40" })).toBeVisible()
    page.once("dialog", (d) => d.accept("Revenue"))
    await button("Rename query tab").click()
    await expect(button(/^Revenue/)).toBeVisible()
    page.once("dialog", (d) => d.dismiss())
    await button("Close query tab").click()
    await expectSql(page, "SELECT 40")
    page.once("dialog", (d) => d.accept())
    await button("Close query tab").click()
    await expect(button(/^Revenue/)).toHaveCount(0)
    await expect(button("Read / Write")).toHaveAttribute("aria-pressed", "true")
    expect(requests).toEqual(["SELECT 10", "SELECT 40"])
  })
}

test("slow then failed metadata never blocks a 1000-line document", async ({
  page,
}) => {
  let resume!: () => void
  const wait = new Promise<boolean>((r) => {
    resume = () => r(false)
  })
  const { editor, lookups, requests } = await workspace(page, 1280, () => wait)
  await editor.focus()
  await page.keyboard.insertText(
    "-- Звіт\n".repeat(999) + "SELECT * FROM orders",
  )
  await expect.poll(() => lookups.length).toBe(1)
  await page.keyboard.insertText(" WHERE city = 'Київ'")
  await expect(editor).toContainText("Київ")
  const failed = page.waitForResponse(
    (r) => r.url().endsWith("/columns") && r.status() === 503,
  )
  resume()
  await failed
  await editor.press("Control+Enter")
  await expect.poll(() => requests.length).toBe(1)
  expect(requests[0]).toBe(
    "-- Звіт\n".repeat(999) + "SELECT * FROM orders WHERE city = 'Київ'",
  )
  expect(lookups).toHaveLength(1)
})
test("a long line stays inside the editor on a phone", async ({ page }) => {
  const { editor } = await workspace(page, 390)
  await editor.fill("SELECT '" + "Київ".repeat(300) + "'")
  await expect(editor).toContainText("Київ")
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
    .toBe(390)
})
