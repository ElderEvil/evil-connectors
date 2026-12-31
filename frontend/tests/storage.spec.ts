import { sqlEditor, expectSql } from "./utils/sqlEditor"
import { readFile } from "node:fs/promises"
import { expect, test } from "@playwright/test"

test("Storage viewers can browse prefixes and run read-only SQL", async ({
  page,
}) => {
  const id = "00000000-0000-4000-8000-000000000005"
  const unexpected: string[] = []
  await page.route(`**/api/v1/dashboard/connections/${id}/visit`, (route) =>
    route.fulfill({ status: 204 }),
  )
  await page.route(`**/api/v1/connectors/${id}**`, async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.split(id)[1]
    if (!path)
      return route.fulfill({
        json: {
          id,
          driver: "s3",
          name: "Reports",
          endpoint: "https://storage.example.org",
          region: "us-east-1",
          can_write: false,
          can_manage: false,
        },
      })
    if (path === "/query") {
      expect(route.request().postDataJSON()).toEqual({
        sql: "SELECT count(*) FROM read_json('s3://reports/monthly/*.json')",
        max_rows: 500,
      })
      return route.fulfill({
        json: {
          columns: ["count"],
          rows: [[42]],
          duration_ms: 3,
          row_count: 1,
          truncated: false,
        },
      })
    }
    if (path === "/storage/buckets") return route.fulfill({ json: ["reports"] })
    if (path === "/storage/objects") {
      const next = url.searchParams.get("token")
      const prefix = url.searchParams.get("prefix") ?? ""
      return route.fulfill({
        json: {
          folders: next ? ["archive/"] : prefix ? [] : ["monthly/"],
          objects: [],
          next_token: next || prefix ? null : "next",
        },
      })
    }
    unexpected.push(path)
    return route.abort()
  })
  await page.goto(`/connections/${id}`)
  await expect(page.getByRole("button", { name: "monthly/" })).toBeVisible()
  const path = page.getByRole("navigation", { name: "Storage path" })
  const bucket = path.getByRole("button", { name: "reports" })
  await expect(bucket).toBeVisible()
  const center = (element: Element) => {
    const rect = element.getBoundingClientRect()
    return rect.y + rect.height / 2
  }
  for (const name of ["Objects", "SQL console"]) {
    const tab = page.getByRole("tab", { name })
    expect(
      Math.abs((await bucket.evaluate(center)) - (await tab.evaluate(center))),
    ).toBeLessThan(1)
  }
  await expect(page.getByRole("button", { name: "Upload" })).toHaveCount(0)
  await page.getByRole("tab", { name: "SQL console" }).click()
  await expect(path).toBeHidden()
  await expect(page.getByRole("button", { name: "Read / Write" })).toHaveCount(
    0,
  )
  await expect(page.getByRole("button", { name: "Run query" })).toBeDisabled()
  await sqlEditor(page).fill(
    "SELECT count(*) FROM read_json('s3://reports/monthly/*.json')",
  )
  await page.getByRole("button", { name: "Run query" }).click()
  await expect(page.getByRole("cell", { name: "42" })).toBeVisible()
  await page.getByRole("tab", { name: "Objects" }).click()
  await page.getByRole("button", { name: "Next" }).click()
  await expect(page.getByRole("button", { name: "archive/" })).toBeVisible()
  await page.getByRole("button", { name: "Previous" }).click()
  await page.getByRole("button", { name: "monthly/" }).click()
  await expect(path.getByRole("button", { name: "monthly" })).toBeVisible()
  await expect(page.getByText("This folder is empty.")).toBeVisible()
  await page.getByLabel("Search by prefix").fill("missing")
  await page.getByRole("button", { name: "Search", exact: true }).click()
  await expect(page.getByText("No matches for this prefix.")).toBeVisible()
  expect(unexpected).toEqual([])
})

test("RustFS round trip with a real local bucket", async ({ page }) => {
  const bucket = process.env.RUSTFS_TEST_BUCKET
  test.skip(!bucket, "Set RUSTFS_TEST_BUCKET to use the local RustFS service")
  const name = "rust-" + crypto.randomUUID().slice(0, 8)
  const dialog = page.getByRole("dialog")
  const button = (label: string) =>
    page.getByRole("button", { name: label, exact: true })
  const payload = "id,title\n1,hello\n"
  await page.goto("/connections")
  await button("New connection").click()
  await dialog.locator("#connection-name").fill(name)
  await dialog.locator("#connection-driver").selectOption("s3")
  await dialog.getByLabel("Access key ID").fill(process.env.RUSTFS_ACCESS_KEY!)
  await dialog.getByLabel("Secret key").fill(process.env.RUSTFS_SECRET_KEY!)
  await button("Test connection").click()
  await expect(dialog.getByText("Connection successful")).toBeVisible()
  await button("Create connection").click()
  await page
    .locator('[data-slot="card"]')
    .filter({ hasText: name })
    .getByRole("button", { name: "Open" })
    .click()
  await page
    .getByRole("complementary")
    .filter({ hasText: "Buckets" })
    .getByRole("button", { name: bucket, exact: true })
    .click()
  await button("Upload").click()
  await dialog.getByLabel("Choose file").setInputFiles({
    name: "notes.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(payload),
  })
  await dialog.getByLabel("Object key").fill(name + "/notes.csv")
  await dialog.getByRole("button", { name: "Upload" }).click()
  await button(name + "/").click()
  await page.getByRole("button", { name: /notes.csv/ }).click()
  await expect(page.getByRole("cell", { name: "hello" })).toBeVisible()
  await button("Open in SQL").click()
  await expectSql(
    page,
    `SELECT *\nFROM read_csv('s3://${bucket}/${name}/notes.csv')\nLIMIT 100;`,
  )
  await expect(button("Read / Write")).toHaveCount(0)
  await button("Run query").click()
  await expect(page.getByRole("cell", { name: "hello" })).toBeVisible()
  await page.getByRole("tab", { name: "Objects" }).click()
  await button("Rename").click()
  await dialog.getByLabel("Object key").fill(name + "/moved.csv")
  await dialog.getByRole("button", { name: "Rename" }).click()
  await page.getByRole("button", { name: /moved.csv/ }).click()
  const downloading = page.waitForEvent("download")
  await button("Download").click()
  const downloaded = await downloading
  expect(downloaded.suggestedFilename()).toBe("moved.csv")
  expect(await readFile(await downloaded.path(), "utf8")).toBe(payload)
  await button("Delete object").click()
  await dialog.getByRole("button", { name: "Delete", exact: true }).click()
  await expect(page.getByText("This folder is empty.")).toBeVisible()
  await button("Delete").click()
  await dialog.getByRole("button", { name: "Delete" }).click()
  await expect(page).toHaveURL(/\/connections$/)
})
