import { readFile } from "node:fs/promises"
import { expect, test } from "@playwright/test"

test("Storage viewers can browse prefixes without SQL or write controls", async ({
  page,
}) => {
  const id = "00000000-0000-4000-8000-000000000005"
  const unexpected: string[] = []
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
  await expect(page.getByRole("button", { name: "Upload" })).toHaveCount(0)
  await expect(page.getByRole("tab", { name: "SQL console" })).toHaveCount(0)
  await page.getByRole("button", { name: "Next" }).click()
  await expect(page.getByRole("button", { name: "archive/" })).toBeVisible()
  await page.getByRole("button", { name: "Previous" }).click()
  await page.getByRole("button", { name: "monthly/" }).click()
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
