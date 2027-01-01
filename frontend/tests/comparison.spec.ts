import { rmSync } from "node:fs"
import { join } from "node:path"
import { expect, test } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"
import { sqlEditor } from "./utils/sqlEditor"

test.use({ storageState: { cookies: [], origins: [] } })
test("compare tables across connections, then rerun with custom SQL", async ({
  page,
}) => {
  test.setTimeout(60000)
  const email = randomEmail(),
    password = randomPassword()
  const { id } = await createUser({ email, password })
  await logInUser(page, email, password)
  const dialog = page.getByRole("dialog")
  const names = ["Today", "Yesterday"]
  try {
    for (const name of names) {
      await page.goto("/connections")
      await page.getByRole("button", { name: "New connection" }).click()
      await dialog.locator("#connection-name").fill(name)
      await dialog.locator("#connection-driver").selectOption("sqlite")
      await dialog.locator("#connection-path").fill(name + ".sqlite")
      await dialog.getByRole("button", { name: "Test connection" }).click()
      await expect(dialog.getByText("Connection successful")).toBeVisible()
      await dialog.getByRole("button", { name: "Create connection" }).click()
      await expect(dialog).toBeHidden()
      await page
        .locator('[data-slot="card"]')
        .filter({ hasText: name })
        .getByRole("button", { name: "Open" })
        .click()
      await page.getByRole("tab", { name: "SQL console" }).click()
      await page.getByRole("button", { name: "Read / Write" }).click()
      await sqlEditor(page).fill(
        "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer TEXT, units INTEGER, state TEXT)",
      )
      const execute = page.getByRole("button", { name: "Execute statement" })
      await execute.click()
      await expect(page.getByText("CREATE", { exact: true })).toBeVisible()
      await sqlEditor(page).fill(
        "INSERT INTO orders VALUES (101,'Aster',4,'sent')," +
          (name === "Today"
            ? "(102,'Birch',7,'sent'),(104,'Dune',8,'new')"
            : "(102,'Birch',5,'packed'),(103,'Cedar',2,'new')"),
      )
      await execute.click()
      await expect(page.getByText("3 rows affected")).toBeVisible()
      if (name === "Today") await sqlEditor(page).fill("")
    }
    await page.getByRole("button", { name: "orders", exact: true }).click()
    await page.getByRole("button", { name: "Compare", exact: true }).click()
    await expect(page.getByLabel("Left table")).toHaveValue("orders")
    await expect(page.getByLabel("Key columns")).toHaveValue("id")
    await page
      .getByLabel("Right connection")
      .selectOption({ label: "Today · SQLite" })
    await page.getByLabel("Right table").selectOption("orders")
    await page.getByRole("button", { name: "Compare rows" }).click()
    await expect(
      page.getByRole("cell", { name: "Changed", exact: true }),
    ).toBeVisible()
    await expect(page.getByRole("cell", { name: "Only left" })).toBeVisible()
    await expect(page.getByRole("cell", { name: "Only right" })).toBeVisible()
    await expect(page.getByText("≠ 5")).toBeVisible()
    await expect(page.getByText("≠ 7")).toBeVisible()
    await expect(page.getByRole("cell", { name: "Same" })).toHaveCount(0)
    await page.getByLabel("Differences only").uncheck()
    await expect(page.getByRole("cell", { name: "Same" })).toBeVisible()
    const right = page.getByRole("textbox", { name: "Right SQL" })
    await right.fill("SELECT 1 AS id UNION ALL SELECT 1")
    await right.press("Control+Enter")
    await expect(page.getByRole("alert")).toContainText("duplicate key")
    await right.fill(
      "WITH RECURSIVE t(id) AS (VALUES(1) UNION ALL SELECT id+1 FROM t WHERE id<501) SELECT id FROM t",
    )
    await right.press("Control+Enter")
    await expect(page.getByRole("alert")).toContainText("Partial comparison")
    await expect(page.getByText(/Left-only columns/)).toBeVisible()

    await page.goBack()
    await page.getByRole("tab", { name: "SQL console" }).click()
    await page.getByRole("button", { name: "Read-only" }).click()
    const original = "SELECT id FROM orders"
    await sqlEditor(page).fill(original)
    await page.getByRole("button", { name: "Run query" }).click()
    const compare = page.getByRole("button", { name: "Compare result" })
    await expect(compare).toBeVisible()
    await sqlEditor(page).fill("SELECT 2")
    await compare.click()
    await expect(page.getByRole("textbox", { name: "Left SQL" })).toHaveText(
      original,
    )
    expect(page.url()).not.toContain("SELECT")
  } finally {
    for (const name of names)
      rmSync(join("../backend/connector-data", id, name + ".sqlite"), {
        force: true,
      })
  }
})
