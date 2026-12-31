import { sqlEditor } from "./utils/sqlEditor"
import { readFile } from "node:fs/promises"
import { expect, test, type Page } from "@playwright/test"

const columns = ["id", "id", "customer", "date", "amount", "details"]
const note = 'Київ, "центр"\nвул. Хрещатик'
const payload = {
  notes: note,
  lines: [{ sku: "A-10", price: 42 }],
  message: "Привіт ".repeat(90),
}
const rows = [
  [
    10,
    "9007199254740993",
    note,
    "2026-01-01T02:00:00+03:00",
    "1.00000000000000001",
    payload,
  ],
  [
    null,
    "NULL",
    "=SUM(1,2)",
    "2025-12-31T23:30:00Z",
    "1.00000000000000002",
    null,
  ],
  [-7, "", " +123", null, "-10.5", "@bad"],
  [2, 9007199254740992, "Одеса", "2026-01-02", "0.07", "-cmd"],
]

// Compose serves the app over HTTP at backend:8000, where Chromium omits
// the Clipboard API. Capture writes there and use the real clipboard on localhost.
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (window.isSecureContext || navigator.clipboard) return
    let contents = ""
    Object.defineProperty(navigator, "clipboard", {
      value: {
        async writeText(value: string) {
          contents = value
        },
        async readText() {
          return contents
        },
      },
    })
  })
})

async function show(page: Page, names = columns, values: unknown[][] = rows) {
  const id = "00000000-0000-4000-8000-000000000030"
  await page.route("**/api/v1/dashboard", (r) =>
    r.fulfill({
      json: {
        connections: [{ id, name: "Warehouse", driver: "sqlite" }],
        saved: [],
      },
    }),
  )
  await page.route("**/dashboard/connections/" + id + "/visit", (r) =>
    r.fulfill({ status: 204 }),
  )
  await page.route("**/connectors/" + id + "**", (route) => {
    const path = new URL(route.request().url()).pathname.split(id)[1]
    if (!path)
      return route.fulfill({
        json: { id, name: "Warehouse", driver: "sqlite", can_write: false },
      })
    if (path === "/catalog/schemas")
      return route.fulfill({ json: { schemas: ["main"] } })
    if (path === "/catalog/tables")
      return route.fulfill({
        json: {
          tables: ["orders", "summary"].map((name) => ({
            name,
            schema_name: "main",
            kind: "table",
          })),
        },
      })
    if (path.endsWith("/columns"))
      return route.fulfill({ json: { columns: [] } })
    if (path.endsWith("/rows")) {
      const offset = Number(
        new URL(route.request().url()).searchParams.get("offset"),
      )
      const truncated = path.includes("/orders/") && offset === 0
      const rows = Array.from({ length: truncated ? 100 : 1 }, (_, i) => [
        offset + i + 1,
      ])
      return route.fulfill({
        json: {
          columns: ["id"],
          rows,
          row_count: rows.length,
          duration_ms: 1,
          truncated,
        },
      })
    }
    if (path === "/query")
      return route.fulfill({
        json: {
          columns: names,
          rows: values,
          row_count: values.length,
          duration_ms: 8,
          truncated: true,
        },
      })
    return route.abort()
  })
  await page.goto("/connections/" + id)
  await page.getByRole("tab", { name: "SQL console" }).click()
  await sqlEditor(page).fill("SELECT * FROM orders")
  await page.getByRole("button", { name: "Run query" }).click()
  const grid = page.getByRole("region", { name: "Results", exact: true })
  await expect(grid).toBeVisible()
  return grid
}

async function action(page: Page, name: string) {
  await page.getByRole("button", { name: "Actions", exact: true }).click()
  await page.getByRole("menuitem", { name, exact: true }).click()
}
async function download(page: Page, format: string, scope = "loaded") {
  const waiting = page.waitForEvent("download")
  await action(page, "Export " + format)
  const file = await waiting
  expect(file.suggestedFilename()).toContain(scope)
  return readFile(await file.path(), "utf8")
}
for (const width of [1280, 1440]) {
  test(
    "inspect, sort, resize, copy and export loaded results at " + width,
    async ({ page, context }) => {
      await context.grantPermissions(["clipboard-read", "clipboard-write"])
      await page.setViewportSize({ width, height: 900 })
      const grid = await show(page)
      const headers = grid.getByRole("columnheader")
      const ids = grid.locator("td[data-col='0']")
      await expect(grid.getByText(/loaded rows only/)).toBeVisible()
      await expect(grid.getByText(/already be rounded/)).toBeVisible()
      await expect(headers).toHaveCount(6)
      await expect(grid.locator("td[data-col='1']")).toHaveText([
        "9007199254740993",
        '"NULL"',
        '""',
        "9007199254740992",
      ])
      const sort = headers.first().getByRole("button")
      await sort.click()
      await expect(ids).toHaveText(["-7", "2", "10", "NULL"])
      await sort.click()
      await expect(ids).toHaveText(["10", "2", "-7", "NULL"])
      await sort.click()
      await expect(ids).toHaveText(["10", "NULL", "-7", "2"])
      await headers.nth(3).getByRole("button").click()
      await expect(ids).toHaveText(["10", "NULL", "2", "-7"])
      await headers.nth(4).getByRole("button").click()
      await expect(ids).toHaveText(["-7", "2", "10", "NULL"])
      const grip = headers.first().getByRole("separator")
      await grip.scrollIntoViewIfNeeded()
      const box = (await grip.boundingBox())!
      const old = await headers.first().evaluate((el) => el.clientWidth)
      await page.mouse.move(box.x + 3, box.y + 10)
      await page.mouse.down()
      await page.mouse.move(box.x + 83, box.y + 10, { steps: 8 })
      await page.mouse.up()
      await expect
        .poll(() => headers.first().evaluate((el) => el.clientWidth))
        .toBe(old + 80)
      await grip.dblclick()
      await expect
        .poll(() => headers.first().evaluate((el) => el.clientWidth))
        .toBe(old)
      const clipboard = () =>
        page.evaluate(() => navigator.clipboard.readText())
      await grid.getByRole("cell", { name: "Одеса" }).click()
      await action(page, "Copy cell")
      await expect.poll(clipboard).toBe("Одеса")
      await action(page, "Copy row")
      await expect
        .poll(clipboard)
        .toBe("2\t9007199254740992\tОдеса\t2026-01-02\t0.07\t'-cmd")
      await grid.getByRole("cell", { name: "-10.5" }).click()
      await action(page, "Copy row")
      await expect.poll(clipboard).toContain("\t-10.5\t")
      await action(page, "Copy results")
      const pasted = await clipboard()
      expect(pasted).toContain("\t-10.5\t")
      expect(pasted.startsWith(columns.join("\t") + "\r\n-7\t")).toBeTruthy()
      expect(pasted).toContain('"Київ, ""центр""\nвул. Хрещатик"')
      await grid
        .locator("td[data-col='5']")
        .filter({ hasText: "Привіт" })
        .dblclick()
      const panel = page.getByRole("dialog", { name: "Cell value" })
      expect(await panel.locator("pre").textContent()).toBe(
        JSON.stringify(payload, null, 2),
      )
      await panel.getByRole("button", { name: "Copy value" }).click()
      await expect.poll(clipboard).toBe(JSON.stringify(payload))
      await page.keyboard.press("Escape")
      const csv = await download(page, "CSV")
      expect(csv).toContain(
        '\uFEFF"id","id","customer","date","amount","details"\r\n-7,"","\' +123",,"-10.5","\'@bad"',
      )
      expect(csv).toContain('"Київ, ""центр""\nвул. Хрещатик"')
      expect(csv).toContain(',"NULL","\'=SUM(1,2)"')
      const json = JSON.parse(await download(page, "JSON"))
      expect(json).toEqual({
        columns,
        rows: [rows[2], rows[3], rows[0], rows[1]],
      })
      await grid.getByLabel("Filter rows").fill("хрещатик")
      await expect(grid.getByText("1 of 4 rows")).toBeVisible()
      expect(JSON.parse(await download(page, "JSON"))).toEqual({
        columns,
        rows: [rows[0]],
      })
      await grid.getByLabel("Filter rows").fill("no match")
      await expect(grid.getByText(/No matches/)).toBeVisible()
    },
  )
}
test("keyboard sort, select, copy and inspect values", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"])
  const grid = await show(page)
  await grid.getByRole("columnheader").first().getByRole("button").focus()
  await page.keyboard.press("Enter")
  await page.keyboard.press("ArrowDown")
  await page.keyboard.press("ArrowRight")
  await page.keyboard.press("ArrowDown")
  await page.keyboard.press("ArrowRight")
  await page.keyboard.press("Control+c")
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toBe("Одеса")
  await page.keyboard.press("Enter")
  await expect(page.getByRole("dialog").locator("pre")).toHaveText("Одеса")
  await page.keyboard.press("Escape")
  await expect(grid.getByRole("cell", { name: "Одеса" })).toBeFocused()
})
test("a 50-column result scrolls inside the grid at 390px", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const names = Array.from({ length: 50 }, (_, i) => "field_" + i)
  const data = Array.from({ length: 2000 }, (_, row) =>
    names.map((_, col) => row + col),
  )
  const grid = await show(page, names, data)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  )
  const pane = grid.locator("table").locator("..")
  await pane.evaluate((el) => {
    el.scrollTop = el.scrollHeight
    el.scrollLeft = el.scrollWidth
  })
  await expect(grid.locator('[data-row="1999"] td').last()).toHaveText("2048")
  await grid.getByLabel("Filter rows").fill("2048")
  await expect(grid.getByText("1 of 2000 rows")).toBeVisible()
})

test("format JSON text without rewriting numbers or duplicate keys", async ({
  page,
}) => {
  const raw =
    '{"id":9007199254740993,"id":0.1234567890123456789,"city":"Київ, центр"}'
  const grid = await show(page, ["details"], [[raw]])
  await grid.getByRole("cell").dblclick()
  await expect(page.getByRole("dialog").locator("pre")).toHaveText(
    '{\n  "id": 9007199254740993,\n  "id": 0.1234567890123456789,\n  "city": "Київ, центр"\n}',
  )
})

test("CSV preserves signed numbers only when the whole string is numeric", async ({
  page,
}) => {
  const numbers = ["-10.5", "+10", "-1.23e+4", "+3E-5"]
  const formulas = [
    "-cmd",
    "-1+2",
    " +123",
    "=1",
    "+1+2",
    "@a",
    "＝1",
    "＋1",
    "－1",
    "＠a",
    "\t2",
    "\r2",
    "\n2",
    "-10.5\n",
  ]
  await show(
    page,
    ["value"],
    [...numbers, ...formulas].map((v) => [v]),
  )
  const csv = await download(page, "CSV")
  for (const number of numbers) expect(csv).toContain(`"${number}"`)
  for (const formula of formulas) expect(csv).toContain(`"'${formula}"`)
})

test("only tables with other pages use the partial label and filename", async ({
  page,
}) => {
  await show(page)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await button("summary").click()
  const grid = page.getByRole("region", { name: "Results", exact: true })
  await expect(grid.getByRole("cell", { name: "1", exact: true })).toBeVisible()
  const label = grid.getByText("This page only", { exact: true })
  await expect(label).toHaveCount(0)
  await download(page, "CSV", "results.csv")
  await button("orders").click()
  await expect(label).toBeVisible()
  await download(page, "CSV", "results-loaded.csv")
  await button("Next").click()
  await expect(grid.getByRole("cell", { name: "101" })).toBeVisible()
  await expect(label).toBeVisible()
  await download(page, "CSV", "results-loaded.csv")
})

test("a table opened from search preserves the sorted, filtered SQL viewport", async ({
  page,
}) => {
  const grid = await show(
    page,
    ["id", "state"],
    Array.from({ length: 500 }, (_, id) => [id, id % 2 ? "closed" : "open"]),
  )
  const sort = grid.getByRole("columnheader").first().getByRole("button")
  await sort.click()
  await sort.click()
  const filter = grid.getByLabel("Filter rows")
  await filter.fill("open")
  await expect(grid.getByText("250 of 500 rows")).toBeVisible()
  const pane = grid.locator("table").locator("..")
  await pane.evaluate((el) => {
    el.scrollTop = 3200
  })
  const cell = grid.locator('[data-row="101"] td').first()
  await expect(cell).toHaveText("296")
  await page.keyboard.press("Control+k")
  const search = page.getByRole("combobox", { name: "Search workspace" })
  await search.fill("orders")
  await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(1)
  await search.press("Enter")
  await expect(page.getByText("main.orders", { exact: true })).toBeVisible()
  await page.getByRole("tab", { name: "SQL console" }).click()
  await expect(filter).toHaveValue("open")
  await expect(pane).toHaveJSProperty("scrollTop", 3200)
  await expect(cell).toHaveText("296")
  await expect(cell).toBeInViewport()
  await pane.evaluate((el) => {
    el.scrollTop = el.scrollHeight
  })
  await expect(grid.locator('[data-row="249"] td').first()).toHaveText("0")
})
