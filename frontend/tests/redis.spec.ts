import { expect, test } from "@playwright/test"

test("read-only Redis browser follows empty scan pages and hides SQL and mutations", async ({
  page,
}) => {
  const id = "00000000-0000-4000-8000-000000000013"
  const unexpected: string[] = []
  const item = { key: "YTox", kind: "hash", name: "a:1", ttl_ms: null }
  await page.route(`**/api/v1/dashboard/connections/${id}/visit`, (route) =>
    route.fulfill({ status: 204 }),
  )
  await page.route(`**/api/v1/connectors/${id}**`, (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.split(id)[1]
    if (!path)
      return route.fulfill({
        json: {
          id,
          name: "Analytics",
          driver: "redis",
          host: "localhost",
          port: 6379,
          database: "0",
          can_manage: false,
          can_write: false,
        },
      })
    if (path === "/redis/keys")
      return route.fulfill({
        json:
          url.searchParams.get("cursor") === "9223372036854775808"
            ? { keys: [item], cursor: null }
            : { keys: [], cursor: "9223372036854775808" },
      })
    if (path === "/redis/preview")
      return route.fulfill({
        json: {
          ...item,
          columns: ["Field", "Value"],
          rows: [["name", "Ada"]],
          truncated: false,
        },
      })
    unexpected.push(path)
    return route.abort()
  })
  await page.goto("/connections/" + id)
  await page.getByRole("button", { name: "Next" }).click()
  await page.getByRole("button", { name: /a:1/ }).click()
  await expect(page.getByRole("cell", { name: "Ada" })).toBeVisible()
  await expect(page.getByText("Read-only access")).toBeVisible()
  await expect(page.getByRole("button", { name: "Set expiry" })).toHaveCount(0)
  await expect(page.getByText("SQL console")).toHaveCount(0)
  await page.getByRole("button", { name: "Previous" }).click()
  await expect(page.getByText("Select a key")).toBeVisible()
  expect(unexpected).toEqual([])
})

test("test a live Redis connection and change TTL", async ({ page }) => {
  const port = process.env.EC_TEST_REDIS_PORT
  test.skip(!port, "Requires a disposable Redis with demo:customer")
  const name = "Redis " + crypto.randomUUID().slice(0, 8)
  const button = (label: string) =>
    page.getByRole("button", { name: label, exact: true })
  await page.goto("/connections")
  await button("New connection").click()
  await page.locator("#connection-name").fill(name)
  await page.locator("#connection-driver").selectOption("redis")
  await expect(page.locator("#connection-port")).toHaveValue("6379")
  await expect(page.locator("#connection-database")).toHaveValue("0")
  await page.locator("#connection-host").fill("127.0.0.1")
  await page.locator("#connection-port").fill(port!)
  await button("Test connection").click()
  await expect(page.getByText("Connection successful")).toBeVisible()
  await button("Create connection").click()
  await page
    .locator('[data-slot="card"]')
    .filter({ hasText: name })
    .getByRole("button", { name: "Open" })
    .click()
  await page.getByLabel("Key pattern").fill("demo:*")
  await button("Search keys").click()
  await page.getByRole("button", { name: /demo:customer/ }).click()
  await expect(page.getByRole("cell", { name: "Ada" })).toBeVisible()
  page.on("dialog", (d) => d.accept())
  await page.getByLabel("TTL in seconds").fill("300")
  await button("Set expiry").click()
  await button("Remove expiry").click()
  await expect(button("Remove expiry")).toHaveCount(0)
  await expect(page.getByText("Expiry removed")).toBeVisible()
  await button("Delete").click()
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click()
})
