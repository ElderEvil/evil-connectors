import { rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { expect, test } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"

test.describe("Connections", () => {
  test.use({ storageState: { cookies: [], origins: [] } })
  let email: string
  const password = randomPassword()

  test.beforeAll(async () => {
    email = randomEmail()
    await createUser({ email, password })
  })

  test.beforeEach(async ({ page }) => {
    await logInUser(page, email, password)
    await page.goto("/connections")
  })

  test("create, test, browse catalog, query and delete a connection", async ({
    page,
  }) => {
    const name = `conn-${Math.random().toString(36).slice(2, 8)}`

    await page.getByRole("button", { name: "New connection" }).click()
    const dialog = page.getByRole("dialog")
    await dialog.locator("#connection-name").fill(name)
    await dialog.locator("#connection-host").fill("localhost")
    await dialog.locator("#connection-port").fill("5432")
    await dialog.locator("#connection-database").fill("app")
    await dialog.locator("#connection-username").fill("postgres")
    await dialog.locator("#connection-password").fill("changethis")

    await dialog.getByRole("button", { name: "Test connection" }).click()
    await expect(dialog.getByText("Connection successful")).toBeVisible()

    await dialog.getByRole("button", { name: "Create connection" }).click()
    await expect(page.getByText("Connection created")).toBeVisible()
    await expect(dialog).not.toBeVisible()

    const card = page.locator('[data-slot="card"]').filter({ hasText: name })
    await expect(card).toBeVisible()
    await card.getByRole("button", { name: "Open" }).click()
    await page.waitForURL(/\/connections\//)
    await expect(page.getByRole("heading", { name })).toBeVisible()

    await page.getByRole("button", { name: "item", exact: true }).click()
    await expect(
      page.getByRole("columnheader", { name: "title" }),
    ).toBeVisible()

    await page.getByRole("tab", { name: "SQL console" }).click()
    await page
      .locator("#sql-editor")
      .fill("SELECT 1 AS answer, 'evil' AS label")
    await page.getByRole("button", { name: "Run query" }).click()
    await expect(
      page.getByRole("columnheader", { name: "answer" }),
    ).toBeVisible()
    await expect(page.getByRole("cell", { name: "evil" })).toBeVisible()

    await page.getByRole("button", { name: "Delete" }).click()
    const deleteDialog = page.getByRole("dialog")
    await deleteDialog.getByRole("button", { name: "Delete" }).click()
    await page.waitForURL("/connections")
    await expect(page.getByText(name)).not.toBeVisible()
  })

  test("create a SQLite connection and run DDL/DML in write mode", async ({
    page,
  }) => {
    const name = `sqlite-${Math.random().toString(36).slice(2, 8)}`
    const file = join(tmpdir(), `evil-connectors-e2e-${Date.now()}.sqlite`)

    try {
      await page.getByRole("button", { name: "New connection" }).click()
      const dialog = page.getByRole("dialog")
      await dialog.locator("#connection-name").fill(name)
      await dialog.locator("#connection-driver").selectOption("sqlite")
      await dialog.locator("#connection-path").fill(file)

      await dialog.getByRole("button", { name: "Test connection" }).click()
      await expect(dialog.getByText("Connection successful")).toBeVisible()

      await dialog.getByRole("button", { name: "Create connection" }).click()
      await expect(page.getByText("Connection created")).toBeVisible()
      await expect(dialog).not.toBeVisible()

      const card = page.locator('[data-slot="card"]').filter({ hasText: name })
      await expect(card).toBeVisible()
      await card.getByRole("button", { name: "Open" }).click()
      await page.waitForURL(/\/connections\//)
      await expect(page.getByRole("heading", { name })).toBeVisible()

      await page.getByRole("tab", { name: "SQL console" }).click()
      await page.getByRole("button", { name: "Read / Write" }).click()
      await page
        .locator("#sql-editor")
        .fill(
          "CREATE TABLE notes (id INTEGER PRIMARY KEY, title TEXT NOT NULL)",
        )
      await page.getByRole("button", { name: "Execute statement" }).click()
      await expect(page.getByText("CREATE", { exact: true })).toBeVisible()
      await expect(page.getByText("notes", { exact: true })).toBeVisible()

      await page
        .locator("#sql-editor")
        .fill("INSERT INTO notes (title) VALUES ('hello')")
      await page.getByRole("button", { name: "Execute statement" }).click()
      await expect(page.getByText("1 row affected")).toBeVisible()

      await page.getByRole("button", { name: "Read-only" }).click()
      await page.locator("#sql-editor").fill("SELECT title FROM notes")
      await page.getByRole("button", { name: "Run query" }).click()
      await expect(
        page.getByRole("columnheader", { name: "title" }),
      ).toBeVisible()
      await expect(page.getByRole("cell", { name: "hello" })).toBeVisible()

      await page.getByRole("button", { name: "Delete" }).click()
      const deleteDialog = page.getByRole("dialog")
      await deleteDialog.getByRole("button", { name: "Delete" }).click()
      await page.waitForURL("/connections")
      await expect(page.getByText(name)).not.toBeVisible()
    } finally {
      rmSync(file, { force: true })
    }
  })
})
