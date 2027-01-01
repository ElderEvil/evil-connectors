import { rmSync } from "node:fs"
import { join } from "node:path"
import { expect, test, type Page } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"
import { sqlEditor } from "./utils/sqlEditor"

async function openDatabase(page: Page, name: string) {
  const dialog = page.getByRole("dialog")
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
}

test.use({ storageState: { cookies: [], origins: [] } })
test("compare tables across connections, then rerun with custom SQL", async ({
  page,
}) => {
  test.setTimeout(60000)
  const email = randomEmail(),
    password = randomPassword()
  const { id } = await createUser({ email, password })
  await logInUser(page, email, password)
  const names = ["Today", "Yesterday"]
  try {
    for (const name of names) {
      await openDatabase(page, name)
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
    await expect(page.getByRole("textbox", { name: "Right SQL" })).toHaveText(
      'SELECT * FROM "main"."orders" ORDER BY "id"',
    )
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
    await expect(page.getByRole("alert")).toContainText(
      "Sort both queries by the key",
    )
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

test("align partial tables by declared composite key and preserve edits during metadata loading", async ({
  page,
}) => {
  const email = randomEmail(),
    password = randomPassword()
  const { id } = await createUser({ email, password })
  await logInUser(page, email, password)
  try {
    await openDatabase(page, "Snapshots")
    const execute = page.getByRole("button", { name: "Execute statement" })
    for (const table of ["before_run", "after_run"]) {
      await sqlEditor(page).fill(
        `CREATE TABLE ${table} (item INT, "group" INT, units INT, PRIMARY KEY ("group", item))`,
      )
      await execute.click()
      await expect(page.getByText("CREATE", { exact: true })).toBeVisible()
      await sqlEditor(page)
        .fill(`INSERT INTO ${table} WITH RECURSIVE t(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM t WHERE i<620)
        SELECT i, i%2, ${table === "before_run" ? "0" : "i=12"} FROM t ORDER BY i ${table === "before_run" ? "ASC" : "DESC"}`)
      await execute.click()
      await expect(page.getByText("620 rows affected")).toBeVisible()
    }
    await sqlEditor(page).fill("CREATE TABLE keyless (item INT)")
    const created = page.waitForResponse("**/execute")
    await execute.click()
    await created
    // Leaving while a statement runs asks for confirmation.
    await expect(execute).toBeEnabled()
    await page.getByRole("link", { name: "Compare", exact: true }).click()
    for (const side of ["Left", "Right"])
      await page
        .getByLabel(side + " connection")
        .selectOption({ label: "Snapshots · SQLite" })
    const left = page.getByRole("textbox", { name: "Left SQL" })
    const keyless = page.waitForResponse("**/keyless/columns")
    await page.getByLabel("Left table").selectOption("keyless")
    await keyless
    await expect(left).toHaveText('SELECT * FROM "main"."keyless"')
    await page.route(
      "**/before_run/columns",
      async (route) => {
        await expect(left).toHaveText('SELECT * FROM "main"."before_run"')
        await left.fill("SELECT 42 AS item")
        await route.continue()
      },
      { times: 1 },
    )
    const response = page.waitForResponse("**/before_run/columns")
    await page.getByLabel("Left table").selectOption("before_run")
    await response
    await page.getByLabel("Right table").selectOption("after_run")
    await expect(page.getByLabel("Key columns")).toHaveValue("group, item")
    await expect(left).toHaveText("SELECT 42 AS item")
    await page.getByLabel("Left table").selectOption("before_run")
    await expect(left).toHaveText(
      'SELECT * FROM "main"."before_run" ORDER BY "group", "item"',
    )
    await page.getByRole("button", { name: "Compare rows" }).click()
    await expect(page.getByRole("alert")).toContainText("Partial comparison")
    await expect(page.getByRole("alert")).not.toContainText("Sort both queries")
    await expect(page.locator("dl dd")).toHaveText(["0", "0", "1", "499"])
    await expect(
      page.getByRole("cell", { name: "12", exact: true }),
    ).toBeVisible()
  } finally {
    rmSync(join("../backend/connector-data", id, "Snapshots.sqlite"), {
      force: true,
    })
  }
})
