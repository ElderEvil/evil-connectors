import { expect, test, type Page } from "@playwright/test"
import type { RowBatch } from "../src/client"

const id = "00000000-0000-4000-8000-000000000119"
const columns = ["id", "customer", "amount", "note"].map((name, i) => ({
  name,
  primary: i === 0,
  is_primary_key: i === 0,
  nullable: i === 3,
  data_type: i === 0 ? "bigint" : "text",
  read_only: i === 0 ? "Always generated identity" : null,
}))
const rows = [
  ["9007199254740993", "Cedar", "1.0000000000000001", "first\r\nsecond"],
  ["17", "Arbor", "18", null],
]
async function show(page: Page, write = true) {
  const saves: RowBatch[] = []
  await page.route("**/api/v1/dashboard**", (r) =>
    r.fulfill({
      json: {
        connections: [{ id, name: "Orders", driver: "postgres" }],
        saved: [],
      },
    }),
  )
  await page.route("**/connectors/" + id + "**", (r) => {
    const path = new URL(r.request().url()).pathname.split(id)[1]
    if (path === "/edit-rows") {
      if (r.request().method() === "GET")
        return r.fulfill({
          json: {
            revision: "snapshot",
            links: [
              {
                table: "sales.order_lines",
                columns: ["customer"],
                on_delete: "cascade",
                on_update: "set default",
              },
            ],
            rows: rows.map((cells, i) => ({ version: String(i), cells })),
            columns,
            more: true,
          },
        })
      saves.push(r.request().postDataJSON())
      return r.fulfill(
        saves.length === 1
          ? {
              status: 409,
              json: { detail: "Change 2 conflicted. Nothing was saved." },
            }
          : { json: { affected_rows: 3 } },
      )
    }
    if (path === "/catalog/schemas")
      return r.fulfill({ json: { schemas: ["public", "archive"] } })
    if (path === "/catalog/tables")
      return r.fulfill({
        json: {
          tables: ["orders", "notes", "totals"].map((name) => ({
            name,
            kind: name === "totals" ? "view" : "table",
            schema_name: "public",
          })),
        },
      })
    if (path.endsWith("/columns"))
      return r.fulfill({
        json: { columns: path.includes("notes") ? columns.slice(1) : columns },
      })
    if (path.endsWith("/rows"))
      return r.fulfill({
        json: {
          rows,
          columns: columns.map((c) => c.name),
          row_count: 2,
          duration_ms: 2,
          truncated: true,
        },
      })
    return r.fulfill({
      json: { id, name: "Warehouse", driver: "postgres", can_write: write },
    })
  })
  await page.goto("/connections/" + id + "?schema=public&table=orders")
  await expect(page.getByText("public.orders")).toBeVisible()
  return saves
}
test("keyboard edits, DEFAULT and NULL, review, deletion confirmation and conflict", async ({
  page,
}) => {
  const saves = await show(page)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await button("Edit rows").press("Enter")
  const grid = page.getByRole("region", { name: "Results" })
  await expect(grid.getByRole("button", { name: "Edit row 1" })).toBeAttached()
  await grid
    .getByRole("button", { name: "customer", exact: true })
    .press("ArrowDown")
  await page.keyboard.press("Enter")
  const panel = page.getByRole("dialog")
  await expect(panel.getByLabel(/customer/)).toBeFocused()
  await panel.getByLabel(/customer/).fill("")
  await button("NULL").last().press("Enter")
  await button("Done").press("Enter")
  await button("Edit row 2").click()
  await button("Mark for deletion").click()
  await button("Done").click()
  await button("Add row").click()
  await panel.getByLabel(/customer/).fill("New")
  await button("Done").click()
  await button("Review changes (3)").click()
  await expect(panel).toContainText("1 insert · 1 update · 1 delete")
  for (const value of [
    '"Cedar"',
    '""',
    "DEFAULT",
    "NULL",
    '"New"',
    "9007199254740993",
  ])
    await expect(panel).toContainText(value)
  await expect(button("Save changes")).toBeDisabled()
  expect(saves).toEqual([])
  await panel.getByRole("checkbox").check()
  await button("Save changes").click()
  await expect(panel).toContainText("Change 2 conflicted")
  expect(saves[0].changes.map((c) => c.values)).toEqual([
    { customer: "New" },
    { customer: "", note: null },
    {},
  ])
  expect(saves[0].changes[1].original?.cells).toEqual(rows[0])
  await expect(button("Save changes")).toBeDisabled()
  await panel.getByRole("checkbox").check()
  await button("Save changes").click()
  await expect(panel).toBeHidden()
  await expect(button("Edit rows")).toHaveAttribute("aria-pressed", "false")
  expect(saves[1]).toEqual(saves[0])
})

test("sort, page, table, schema and route guards keep dirty drafts", async ({
  page,
}) => {
  await show(page)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await button("Edit rows").click()
  await page.getByRole("cell", { name: "Cedar" }).dblclick()
  await page.getByLabel(/customer text/i).fill("Draft")
  await button("Done").click()
  const prompts: string[] = []
  page.on("dialog", async (d) => {
    prompts.push(d.message())
    await d.dismiss()
  })
  await button("customer").click()
  await button("Next").click()
  await button("notes").click()
  await page.locator("#catalog-schema").selectOption("archive")
  await page.getByRole("link", { name: "Dashboard" }).first().click()
  await expect.poll(() => prompts.length).toBe(5)
  await expect(page.getByRole("cell", { name: "Draft" })).toBeVisible()
  await button("Undo all").click()
  await expect(page.getByRole("cell", { name: "Cedar" })).toBeVisible()
  await button("notes").click()
  await expect(page.getByText("Editing requires a primary key.")).toBeVisible()
  await button("totals").click()
  await expect(page.getByText("Views are read-only.")).toBeVisible()
})
test("read-only connections never expose the editor", async ({ page }) => {
  await show(page, false)
  await expect(page.getByText("This connection is read-only.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Edit rows" })).toHaveCount(0)
})

test("sorting keeps the original key and undo restores just that row", async ({
  page,
}) => {
  await show(page)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await button("Edit rows").click()
  await button("customer").click()
  await page.getByRole("cell", { name: "Arbor" }).dblclick()
  const dialog = page.getByRole("dialog")
  await expect(dialog).toContainText('id = "17"')
  await dialog.getByLabel(/customer text/i).fill("Zed")
  await button("Done").click()
  await page.getByRole("cell", { name: "Cedar" }).dblclick()
  await button("Mark for deletion").click()
  await button("Done").click()
  await button("Review changes (2)").click()
  await dialog
    .locator("section")
    .filter({ hasText: 'id = "17"' })
    .getByRole("button", { name: "Undo" })
    .click()
  await expect(dialog).toContainText("0 inserts · 0 updates · 1 delete")
  await button("Back to rows").click()
  await expect(page.getByRole("cell", { name: "Arbor" })).toBeVisible()
  await button("Undo all").click()
})

test("review warns only for linked changes and confirms cascades", async ({
  page,
}) => {
  await show(page)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await button("Edit rows").click()
  await button("Edit row 1").click()
  await page.getByLabel(/amount text/).fill("14")
  await button("Done").click()
  await button("Review changes (1)").click()
  const dialog = page.getByRole("dialog")
  await expect(dialog).not.toContainText("sales.order_lines")
  await button("Back to rows").click()
  await button("Edit row 1").click()
  await page.getByLabel(/customer text/).fill("Acorn")
  await button("Done").click()
  await button("Review changes (1)").click()
  await expect(dialog).toContainText(/default.*sales.order_lines/)
  await button("Back to rows").click()
  await button("Edit row 1").click()
  await button("Mark for deletion").click()
  await button("Done").click()
  await button("Review changes (1)").click()
  await expect(dialog).not.toContainText("default")
  await expect(dialog).toContainText(
    "Deleting also deletes linked rows in sales.order_lines",
  )
  await expect(dialog.getByRole("checkbox")).toHaveAccessibleName(/linked/)
})

test("carriage return cells preserve line endings and allow NULL and undo", async ({
  page,
}) => {
  await show(page)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await button("Edit rows").click()
  await button("Edit row 1").click()
  const dialog = page.getByRole("dialog")
  await expect(dialog).toContainText(/carriage return/)
  await expect(dialog.locator("textarea[data-index='3']")).toHaveCount(0)
  await button("NULL").last().click()
  await expect(dialog.locator("textarea[data-index='3']")).toHaveCount(0)
  await button("Undo").click()
  await expect(dialog).toContainText("first\\r\\nsecond")
  await button("Done").click()
  await expect(button("Review changes (0)")).toBeDisabled()
})
