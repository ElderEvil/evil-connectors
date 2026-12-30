import { expect, test } from "@playwright/test"

test("Turso requires a new database token when the URL changes", async ({
  page,
}) => {
  const name = "Turso " + crypto.randomUUID().slice(0, 8)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await page.goto("/connections")
  await button("New connection").click()
  await page.locator("#connection-name").fill(name)
  await page.locator("#connection-driver").selectOption("turso")
  const url = page.getByLabel("Database URL")
  const token = page.getByLabel("Database auth token")
  await url.fill("libsql://demo.example")
  await expect(token).toHaveAttribute("type", "password")
  await token.fill("test-placeholder")
  await button("Create connection").click()
  const card = page.locator('[data-slot="card"]').filter({ hasText: name })
  await expect(card).toContainText("libsql://demo.example")
  await card.getByRole("button", { name: "Edit" }).click()
  await expect(token).toHaveValue("")
  await url.fill("libsql://other.example")
  await button("Test connection").click()
  await expect(
    page.getByText("Enter the database auth token for this URL"),
  ).toBeVisible()
  await page.keyboard.press("Escape")
  await card.getByRole("button", { name: "Delete" }).click()
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click()
  await expect(card).toHaveCount(0)
})
