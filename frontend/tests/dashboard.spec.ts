import { rmSync } from "node:fs"
import { join } from "node:path"
import { test, expect } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"

test.use({ storageState: { cookies: [], origins: [] } })

test("pin a connection, save a query and review private history", async ({
  page,
}) => {
  const email = randomEmail(),
    password = randomPassword()
  const { id } = await createUser({ email, password })
  const file = "dashboard.sqlite"
  const name = "My local database"
  const sql = "SELECT 42 AS answer"
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  const dialog = page.getByRole("dialog")
  await logInUser(page, email, password)
  await expect(page.getByText("No queries this week")).toBeVisible()
  await expect(page.getByRole("link", { name: "Items" })).toHaveCount(0)
  try {
    await button("New connection").click()
    await dialog.locator("#connection-name").fill(name)
    await dialog.locator("#connection-driver").selectOption("sqlite")
    await dialog.locator("#connection-path").fill(file)
    await button("Test connection").click()
    await expect(dialog.getByText("Connection successful")).toBeVisible()
    await button("Create connection").click()
    await button("Pin " + name).click()
    await expect(button("Unpin " + name)).toBeVisible()
    await button("SQL console").click()
    await dialog.getByRole("link", { name: new RegExp(name) }).click()
    await page.locator("#sql-editor").fill(sql)
    await button("Run query").click()
    await expect(page.getByRole("cell", { name: "42" })).toBeVisible()
    await button("Save query").click()
    await dialog.getByLabel("Query name").fill("My answer")
    await button("Save to favorites").click()
    await expect(dialog).toBeHidden()
    await page.goto("/")
    await expect(page.getByText(sql, { exact: true })).toBeVisible()
    await expect(page.getByText("1 succeeded")).toBeVisible()
    await page.getByRole("link", { name: /My answer/ }).click()
    await expect(page.locator("#sql-editor")).toHaveValue(sql)
    await expect(page.getByRole("cell", { name: "42" })).toHaveCount(0)
    await page.goto("/")
    page.on("dialog", (d) => d.accept())
    await page.goto("/queries")
    await button("Duplicate My answer").click()
    await button("Edit My answer (copy)").click()
    await dialog.getByLabel("Query name").fill("Totals")
    await dialog.getByLabel("Folder").fill("Work")
    await dialog.getByLabel("SQL").fill("SELECT 77")
    await button("Save changes").click()
    await page.getByLabel("Filter by folder").selectOption("folder/Work")
    await page.getByLabel("Search saved queries").fill("tot")
    await expect(button("Edit My answer")).toHaveCount(0)
    await page.getByRole("link", { name: /Totals/ }).click()
    await expect(page.locator("#sql-editor")).toHaveValue("SELECT 77")
    await page.goto("/queries")
    await button("Delete Totals").click()
    await expect(button("Edit Totals")).toHaveCount(0)
    await page.goto("/")
    await button("Clear history").click()
    await expect(page.getByText("No queries this week")).toBeVisible()
    await button("Delete saved query My answer").click()
    await expect(page.getByRole("link", { name: /My answer/ })).toHaveCount(0)
    await button("Unpin " + name).click()
    await expect(button("Pin " + name)).toBeVisible()
    await page.setViewportSize({ width: 390, height: 844 })
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390)
  } finally {
    rmSync(join("../backend/connector-data", id, file), { force: true })
  }
})

test("the retired Items route shows the not-found page", async ({ page }) => {
  await page.goto("/items")
  await expect(page.getByTestId("not-found")).toBeVisible()
})
