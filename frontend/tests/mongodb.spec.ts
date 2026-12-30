import { expect, test } from "@playwright/test"

test("browse and filter MongoDB documents without a SQL console", async ({
  page,
}) => {
  const id = "00000000-0000-4000-8000-000000000016"
  const unexpected: string[] = []
  await page.route(`**/api/v1/dashboard/connections/${id}/visit`, (r) =>
    r.fulfill({ status: 204 }),
  )
  await page.route(`**/api/v1/connectors/${id}**`, (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname.split(id)[1]
    if (!path)
      return r.fulfill({
        json: {
          id,
          name: "Shop",
          driver: "mongodb",
          endpoint: "mongodb://localhost/shop",
          can_manage: false,
          can_write: false,
        },
      })
    if (path === "/mongodb/collections")
      return r.fulfill({ json: ["customers", "orders"] })
    if (path === "/mongodb/find") {
      const { collection, offset, filter_json } = req.postDataJSON()
      if (filter_json === "{")
        return r.fulfill({
          status: 422,
          json: { detail: "Enter a valid JSON filter" },
        })
      const label =
        filter_json === "{}" ? collection + " " + offset : "Only paid"
      return r.fulfill({
        json: {
          documents: [{ content: JSON.stringify({ label }), truncated: false }],
          has_more: offset === 0,
        },
      })
    }
    unexpected.push(path)
    return r.fulfill({ status: 404 })
  })
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await page.goto("/connections/" + id)
  await expect(page.locator("pre").first()).toContainText("customers 0")
  await expect(page.getByText("SQL console")).toHaveCount(0)
  await page.getByLabel("Filter collections").fill("ord")
  await button("orders").click()
  await expect(page.locator("pre").first()).toContainText("orders 0")
  await button("Next").click()
  await expect(page.locator("pre").first()).toContainText("orders 20")
  await page.getByLabel("JSON filter").fill('{"status":"paid"}')
  await button("Find").click()
  await expect(page.locator("pre").first()).toContainText("Only paid")
  await expect(button("Previous")).toBeDisabled()
  await page.getByLabel("JSON filter").fill("{")
  await button("Find").click()
  await expect(page.getByText("Enter a valid JSON filter")).toBeVisible()
  await button("Clear").click()
  await expect(page.locator("pre").first()).toContainText("orders 0")
  expect(unexpected).toEqual([])
})

test("MongoDB form keeps credentials out of the endpoint", async ({ page }) => {
  await page.goto("/connections")
  await page.getByRole("button", { name: "New connection" }).click()
  await page.locator("#connection-name").fill("Mongo")
  await page.locator("#connection-driver").selectOption("mongodb")
  await page
    .getByLabel("MongoDB URI")
    .fill("mongodb://user:pass@localhost/shop")
  await page.getByRole("button", { name: "Test connection" }).click()
  await expect(page.getByText(/remove credentials from the URI/)).toBeVisible()
  await expect(page.locator("#mongo-password")).toHaveAttribute(
    "type",
    "password",
  )
})
