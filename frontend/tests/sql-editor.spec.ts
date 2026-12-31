import { expect, test, type Page } from "@playwright/test"
import { expectSql, sqlEditor } from "./utils/sqlEditor"

async function workspace(
  page: Page,
  width: number,
  columns?: () => Promise<boolean>,
  driver = "sqlite",
) {
  await page.setViewportSize({ width, height: 900 })
  const id = "00000000-0000-4000-8000-000000000045"
  const connection = {
    id,
    name: "Warehouse",
    driver,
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
          tables: ["orders", "customers", "Sales Team", "OrdersArchive"].map(
            (name) => ({
              name,
              schema_name: "main",
              kind: "table",
            }),
          ),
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
    await page.waitForTimeout(100) // CodeMirror guards Enter for 75 ms after showing suggestions.
    await page.keyboard.press("Enter")
    await expectSql(page, "SELECT * FROM orders")
    await expect.poll(() => lookups.length).toBe(1)
    expect(lookups[0]).toContain("/orders/")
    await page.keyboard.type(" WHERE customer_c")
    await expect(option).toContainText("customer_city")
    await page.waitForTimeout(100) // CodeMirror guards Enter for 75 ms after showing suggestions.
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
      "SELECT 'a\\b'; DELETE FROM orders",
      "/* nested /* ; */ */ DELETE FROM orders",
      "SELECT 'unclosed; DELETE FROM orders",
      'SELECT "open; DELETE FROM orders',
      "SELECT 1; /* unclosed",
      "SELECT 1; # DELETE",
      "DECLARE x int; SELECT x",
      "DELIMITER //\nSELECT 1; SELECT 2;//",
      "CREATE TRIGGER t BEFORE INSERT ON orders BEGIN SELECT 1; END;",
      "CREATE PROCEDURE p() BEGIN SELECT 1; SELECT 2; END;",
      "CREATE FUNCTION f() RETURNS INT BEGIN RETURN 1; END;",
      "SELECT END; DELETE FROM orders",
      "SELECT CASE WHEN x THEN 1; DELETE FROM orders",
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

test("single statements bypass script scanning and run in full", async ({
  page,
}) => {
  const { editor, requests } = await workspace(
    page,
    1280,
    undefined,
    "postgres",
  )
  await page.getByRole("button", { name: "Read / Write" }).click()
  const run = page.getByRole("button", { name: "Execute statement" })
  await editor.fill("   ")
  await expect(run).toBeDisabled()
  for (const sql of [
    "SELECT * FROM a WHERE c ~ '\\d+'",
    "SELECT d #>> '{a,b}' FROM t",
    "SELECT $$it's$$",
    "INSERT INTO t VALUES (1) ON CONFLICT DO NOTHING",
    "SELECT a['x'] FROM t",
    "DELIMITER //",
    "CREATE FUNCTION f()",
  ]) {
    for (const suffix of ["", ";"]) {
      const text = sql + suffix
      await editor.fill("  " + text + "  ")
      await expect(
        page.getByText("Entire query", { exact: true }),
      ).toBeVisible()
      await run.click()
      await expect.poll(() => requests.at(-1)).toBe(text)
    }
  }
})

test("write cursor after a delimiter never targets the following DELETE", async ({
  page,
}) => {
  const { editor, requests } = await workspace(page, 1280)
  await page.getByRole("button", { name: "Read / Write" }).click()
  for (const gap of ["|\n", "   |\n", " | "]) {
    const script = "SELECT 1;" + gap + "DELETE FROM orders;"
    await editor.focus()
    await editor.press("Control+a")
    await page.keyboard.insertText(script.replace("|", ""))
    await editor.press("Control+Home")
    for (let i = 0; i < script.indexOf("|"); i++)
      await editor.press("ArrowRight")
    const count = requests.length
    await editor.press("Control+Enter")
    await expect.poll(() => requests.length).toBe(count + 1)
    expect(requests[count]).toBe("SELECT 1")
  }
  await editor.press("Control+a")
  await page.keyboard.insertText("SELECT 1;\n\nDELETE FROM orders;")
  await editor.press("Control+Home")
  await editor.press("ArrowDown")
  await expect(
    page.getByRole("button", { name: "Execute statement" }),
  ).toBeDisabled()
})
for (const panel of ["suggestions", "find"]) {
  test(
    "Escape dismisses " + panel + " before the pipeline draft",
    async ({ page }) => {
      await page.goto("/pipelines")
      await page.getByRole("button", { name: "New pipeline" }).click()
      const dialog = page.getByRole("dialog")
      const editor = dialog.getByLabel("Read-only SQL")
      await editor.pressSequentially("SEL")
      if (panel === "find") {
        await editor.press("Control+f")
        await expect(dialog.locator(".cm-search input").first()).toBeFocused()
      } else
        await expect(dialog.locator(".cm-tooltip-autocomplete")).toBeVisible()
      await page.keyboard.press("Escape")
      await expect(dialog).toBeVisible()
      await expect(editor).toHaveText("SEL")
      await expect(
        dialog.locator(".cm-tooltip-autocomplete,.cm-search"),
      ).toHaveCount(0)
      await page.keyboard.press("Escape")
      await expect(dialog).toBeHidden()
    },
  )
}

test("undo, redo, sorting and filtering belong to the original tab", async ({
  page,
}) => {
  const { editor } = await workspace(page, 1280)
  await editor.pressSequentially("SELECT 41")
  await editor.press("Control+Enter")
  const header = page.getByRole("columnheader", { name: "answer" })
  await header.getByRole("button").click()
  const filter = page.getByLabel("Filter rows")
  await filter.fill("41")
  await page.getByRole("button", { name: "New query tab" }).click()
  await editor.fill("SELECT 42")
  await editor.press("Control+Enter")
  await expect(filter).toHaveValue("")
  await expect(header).toHaveAttribute("aria-sort", "none")
  await page.getByRole("button", { name: /^Query 1/ }).click()
  await expect(filter).toHaveValue("41")
  await expect(header).toHaveAttribute("aria-sort", "ascending")
  await editor.press("Control+z")
  await expectSql(page, "")
  await editor.press("Control+Shift+z")
  await expectSql(page, "SELECT 41")
})

test("unload warns for a hidden draft and allows an expired session to redirect", async ({
  page,
}) => {
  const { editor } = await workspace(page, 1280)
  const warns = () =>
    page.evaluate(
      () =>
        !window.dispatchEvent(new Event("beforeunload", { cancelable: true })),
    )
  await editor.fill("   ")
  expect(await warns()).toBe(false)
  await editor.fill("SELECT 42")
  await page.getByRole("button", { name: "New query tab" }).click()
  expect(await warns()).toBe(true)
  await page.route("**/connectors/*/catalog/**/columns", (r) =>
    r.fulfill({ status: 401 }),
  )
  await editor.fill("SELECT * FROM orders")
  await page.waitForURL("**/login", { timeout: 5000 })
})

test("scanner ignores quoted and commented semicolons and matches CASE endings", async ({
  page,
}) => {
  const { editor, requests } = await workspace(page, 1280)
  await page.getByRole("button", { name: "Read / Write" }).click()
  for (const statement of [
    "SELECT 'a;b'",
    "SELECT 'O''Neil;2' AS \"a;\"\"b\"",
    "/* ; */ DELETE FROM orders",
    "SELECT 3 -- ;\nFROM orders",
    "SELECT CASE WHEN 1 THEN CASE WHEN 2 THEN 3 END ELSE 4 END",
  ]) {
    await editor.focus()
    await editor.press("Control+a")
    await page.keyboard.insertText(statement + ";\nDELETE FROM orders;")
    await editor.press("Control+Home")
    await editor.press("End")
    const count = requests.length
    await editor.press("Control+Enter")
    await expect.poll(() => requests.length).toBe(count + 1)
    expect(requests[count]).toBe(statement)
  }
})
for (const [driver, quote] of [
  ["postgres", '"'],
  ["mysql", "`"],
] as const) {
  test(
    driver + " completes scoped tables and aliases with one pair of quotes",
    async ({ page }) => {
      const { editor, lookups } = await workspace(page, 1280, undefined, driver)
      await expect(
        page.getByRole("button", { name: "Sales Team", exact: true }),
      ).toBeVisible()
      const list = page.locator(".cm-tooltip-autocomplete")
      const complete = async (prefix: string, expected: string) => {
        await editor.focus()
        await editor.press("Control+a")
        await page.keyboard.insertText(prefix)
        await editor.press("Control+Space")
        await expect(list.locator('[aria-selected="true"]')).toContainText(
          expected,
        )
        await page.waitForTimeout(100)
        await editor.press("Enter")
      }
      await complete("SELECT * FROM main.Sal", "Sales Team")
      await expectSql(
        page,
        "SELECT * FROM main." + quote + "Sales Team" + quote,
      )
      await complete("SELECT * FROM " + quote + "Sal", "Sales Team")
      await expectSql(page, "SELECT * FROM " + quote + "Sales Team" + quote)
      if (driver === "postgres") {
        await complete("SELECT * FROM OrdersAr", "OrdersArchive")
        await expectSql(page, 'SELECT * FROM "OrdersArchive"')
      }
      await editor.fill("SELECT * FROM orders AS o WHERE o.")
      await expect
        .poll(() => lookups.some((p) => p.includes("/orders/")))
        .toBe(true)
      await editor.press("End")
      await editor.press("Control+Space")
      await expect(list.getByRole("option")).toHaveCount(1)
      await expect(list).toContainText("customer_city")
      await editor.press("Escape")
      await complete(
        "SELECT * FROM orders WHERE orders.customer_c",
        "customer_city",
      )
      await expectSql(page, "SELECT * FROM orders WHERE orders.customer_city")
      await editor.fill("SELECT * FROM main.")
      await editor.press("End")
      await editor.press("Control+Space")
      await expect(list.getByRole("option")).toHaveCount(4)
      await expect(list).not.toContainText("customer_city")
    },
  )
}
