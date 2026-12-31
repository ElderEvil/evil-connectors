import { expectSql } from "./utils/sqlEditor"
import { expect, test } from "@playwright/test"

test("Reviewing a schema draft leaves it unexecuted in read-only mode", async ({
  page,
}) => {
  const id = "00000000-0000-4000-8000-000000000001"
  const draft = 'SELECT count(*) FROM "notes"'
  const requests: string[] = []
  await page.route(`**/api/v1/connectors/${id}**`, async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.split(id)[1]
    if (!path)
      return route.fulfill({
        json: {
          id,
          name: "Sample",
          driver: "sqlite",
          path: "sample.db",
          can_write: true,
          assistant_enabled: true,
        },
      })
    if (path === "/catalog/schemas")
      return route.fulfill({ json: { schemas: ["main"] } })
    if (path === "/catalog/tables")
      return route.fulfill({
        json: {
          tables: [{ name: "notes", schema_name: "main", kind: "table" }],
        },
      })
    if (path === "/assistant") {
      expect(req.postDataJSON()).toEqual({
        schema_name: "main",
        table: "notes",
        question: "Count notes",
      })
      return route.fulfill({
        json: { answer: "Review this count.", sql: draft },
      })
    }
    if (req.method() === "POST") requests.push(path)
    return route.fulfill({ json: { columns: [], rows: [] } })
  })
  await page.goto(`/connections/${id}`)
  await page.getByRole("tab", { name: "SQL console" }).click()
  await page.getByRole("button", { name: "Read / Write" }).click()
  await page.getByRole("tab", { name: "Assistant" }).click()
  await page.getByRole("button", { name: "notes", exact: true }).click()
  await page.getByLabel("Ask about main.notes").fill("Count notes")
  await page.getByRole("button", { name: "Ask assistant" }).click()
  await page.getByRole("button", { name: "Review in SQL console" }).click()
  await expectSql(page, draft)
  await expect(page.getByRole("button", { name: "Run query" })).toBeVisible()
  expect(requests).toEqual([])
})
