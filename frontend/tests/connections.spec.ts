import { rmSync } from "node:fs"
import { join } from "node:path"
import { expect, test } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"

test.describe("Connections", () => {
  test.use({ storageState: { cookies: [], origins: [] } })
  let email: string
  let owner: string
  const password = randomPassword()

  test.beforeAll(async () => {
    email = randomEmail()
    owner = (await createUser({ email, password })).id
  })

  test.beforeEach(async ({ page }) => {
    await logInUser(page, email, password)
    await page.goto("/connections")
  })

  test("Linux health keeps source credentials out of the workspace", async ({
    page,
  }) => {
    const name = "Health " + crypto.randomUUID().slice(0, 8)
    const dialog = page.getByRole("dialog")
    await page.getByRole("button", { name: "New connection" }).click()
    await dialog.locator("#connection-name").fill(name)
    await dialog.locator("#connection-driver").selectOption("linux_health")
    await dialog
      .getByLabel("Health snapshot URL")
      .fill("https://metrics.example/linux-health.json")
    const token = dialog.getByLabel("Source bearer token")
    await expect(token).toHaveAttribute("type", "password")
    await token.fill("test-only-placeholder")
    await dialog.getByRole("button", { name: "Create connection" }).click()
    const card = page.locator('[data-slot="card"]').filter({ hasText: name })
    await card.getByRole("button", { name: "Open" }).click()
    await expect(
      page.getByText(/create a read-only key for Evil Security/),
    ).toBeVisible()
    await expect(page.getByText("SQL console")).toHaveCount(0)
    await page.goto("/connections")
    await card.getByRole("button", { name: "Edit" }).click()
    await expect(token).toHaveValue("")
    await dialog
      .getByLabel("Health snapshot URL")
      .fill("https://other.example/linux-health.json")
    await dialog.getByRole("button", { name: "Test connection" }).click()
    await expect(
      dialog.getByText("Enter the source bearer token for this URL"),
    ).toBeVisible()
    await page.keyboard.press("Escape")
    await card.getByRole("button", { name: "Delete" }).click()
    await dialog.getByRole("button", { name: "Delete" }).click()
    await expect(card).toHaveCount(0)
  })

  test("changing the ConfigMap URL requires a new bearer token", async ({
    page,
  }) => {
    const name = "Report " + crypto.randomUUID().slice(0, 8)
    const url =
      "https://cluster.example/api/v1/namespaces/audit/configmaps/report"
    const dialog = page.getByRole("dialog")
    await page.getByRole("button", { name: "New connection" }).click()
    await dialog.locator("#connection-name").fill(name)
    await dialog.locator("#connection-driver").selectOption("kubernetes")
    await dialog.getByLabel("ConfigMap URL").fill(url)
    const token = dialog.getByLabel("Kubernetes bearer token")
    await expect(token).toHaveAttribute("type", "password")
    await token.fill("test-only-placeholder")
    await dialog.getByRole("button", { name: "Create connection" }).click()
    const card = page.locator('[data-slot="card"]').filter({ hasText: name })
    await card.getByRole("button", { name: "Edit" }).click()
    await expect(token).toHaveValue("")
    await dialog.getByLabel("ConfigMap URL").fill(url + "-other")
    await dialog.getByRole("button", { name: "Test connection" }).click()
    await expect(
      dialog.getByText("Enter the Kubernetes bearer token for this URL"),
    ).toBeVisible()
    await page.keyboard.press("Escape")
    await card.getByRole("button", { name: "Delete" }).click()
    await dialog.getByRole("button", { name: "Delete" }).click()
    await expect(card).toHaveCount(0)
  })

  test("create, test, browse catalog, query and delete a connection", async ({
    page,
  }) => {
    const name = `conn-${Math.random().toString(36).slice(2, 8)}`

    await page.getByRole("button", { name: "New connection" }).click()
    const dialog = page.getByRole("dialog")
    await dialog.locator("#connection-name").fill(name)
    await dialog
      .locator("#connection-host")
      .fill(process.env.CONNECTOR_TEST_HOST ?? "localhost")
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
    await expect(page.getByText(name, { exact: true })).not.toBeVisible()
  })

  test("create a SQLite connection and run DDL/DML in write mode", async ({
    page,
  }) => {
    const name = `sqlite-${Math.random().toString(36).slice(2, 8)}`
    const file = `${name}.sqlite`
    expect(owner).toMatch(/^[0-9a-f-]{36}$/)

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
      await page
        .locator("#sql-editor")
        .fill("CREATE TABLE comments (note_id INTEGER REFERENCES notes(id))")
      await page.getByRole("button", { name: "Execute statement" }).click()
      await expect(page.getByText("CREATE", { exact: true })).toBeVisible()
      await page.getByRole("tab", { name: "Schema", exact: true }).click()
      await page
        .getByLabel("Explore table", { exact: true })
        .selectOption("comments")
      await page.getByRole("button", { name: "Explore notes" }).click()
      await expect(
        page.getByLabel("Explore table", { exact: true }),
      ).toHaveValue("notes")
      await page.getByRole("button", { name: "Browse rows" }).click()
      await expect(page.getByRole("cell", { name: "hello" })).toBeVisible()
      await page.getByRole("tab", { name: "SQL console" }).click()

      await page.getByRole("button", { name: "Read-only" }).click()
      await page.locator("#sql-editor").fill("SELECT title FROM notes")
      await page.getByRole("button", { name: "Run query" }).click()
      await expect(
        page.getByRole("columnheader", { name: "title" }),
      ).toBeVisible()
      await expect(page.getByRole("cell", { name: "hello" })).toBeVisible()

      await page.getByRole("button", { name: "Manage access" }).click()
      const colleague = randomEmail()
      await createUser({ email: colleague, password: randomPassword() })
      await dialog.getByLabel("Account email").fill(colleague)
      await dialog
        .getByRole("button", { name: "Grant or update access" })
        .click()
      await expect(dialog.getByText(colleague)).toBeVisible()
      await dialog.getByRole("button", { name: "Remove", exact: true }).click()
      await dialog.getByRole("button", { name: "Confirm removal" }).click()
      await expect(dialog.getByText(colleague)).not.toBeVisible()
      await dialog.getByLabel("Key name").fill("Editor")
      await dialog.getByRole("button", { name: "Create key" }).click()
      const input = dialog.getByLabel("New API key")
      await expect(input).toHaveValue(/^ec_/)
      const token = await input.inputValue()
      await dialog.getByRole("button", { name: "Done" }).click()
      await expect(input).not.toBeVisible()
      const query = () =>
        page.request.post(
          `${process.env.VITE_API_URL}/api/v1/connectors/${page.url().split("/").pop()}/query`,
          {
            headers: { Authorization: `Bearer ${token}` },
            data: { sql: "SELECT 1" },
          },
        )
      expect((await query()).status()).toBe(200)
      await dialog.getByRole("button", { name: "Revoke" }).click()
      await dialog.getByRole("button", { name: "Confirm revoke" }).click()
      await expect(
        dialog.getByText("Editor", { exact: true }),
      ).not.toBeVisible()
      expect((await query()).status()).toBe(401)
      await page.keyboard.press("Escape")

      await page.getByRole("button", { name: "Delete" }).click()
      const deleteDialog = page.getByRole("dialog")
      await deleteDialog.getByRole("button", { name: "Delete" }).click()
      await page.waitForURL("/connections")
      await expect(page.getByText(name, { exact: true })).not.toBeVisible()
    } finally {
      rmSync(join("../backend/connector-data", owner, file), { force: true })
    }
  })
})

test("mixed connection cards align actions and contain long names", async ({
  page,
}) => {
  const data = [
    {
      driver: "postgres",
      username: "analyst",
      host: "db",
      port: 5432,
      database: "app",
    },
    { driver: "sqlite", path: "orders.sqlite" },
    {
      driver: "s3",
      region: "us-east-1",
      endpoint: "https://storage.example.org",
    },
  ].map((fields, index) => ({
    ...fields,
    id: String(index),
    name: "Long connection name ".repeat(4),
    can_manage: true,
  }))
  await page.route("**/api/v1/connectors/?*", (route) =>
    route.fulfill({ json: { data, count: data.length } }),
  )
  await page.goto("/connections")
  const cards = page.locator('[data-slot="card"]')
  await expect(cards).toHaveCount(3)
  for (const width of [1440, 768, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const positions = await cards.evaluateAll((elements) =>
      elements.map((card) => {
        const bounds = card.getBoundingClientRect()
        const controls = card.querySelectorAll('button, [data-slot="badge"]')
        return {
          top: card.querySelector("button")!.getBoundingClientRect().top,
          fits: Array.from(controls).every(
            (el) => el.getBoundingClientRect().right <= bounds.right,
          ),
        }
      }),
    )
    expect(positions.every((p) => p.fits)).toBe(true)
    if (width === 1440)
      expect(new Set(positions.map((p) => p.top)).size).toBe(1)
  }
})

test("switching drivers resets credentials and applies server defaults", async ({
  page,
}) => {
  await page.goto("/connections")
  await page.getByRole("button", { name: "New connection" }).click()
  const driver = page.locator("#connection-driver")
  const port = page.locator("#connection-port")
  await page.locator("#connection-password").fill("unused")
  await driver.selectOption("mysql")
  await expect(page.locator("#connection-password")).toHaveValue("")
  await expect(port).toHaveValue("3306")
  await driver.selectOption("clickhouse")
  await expect(port).toHaveValue("8123")
  await page.locator("#connection-sslmode").selectOption("verify-full")
  await expect(port).toHaveValue("8443")
  await port.fill("9440")
  await page.locator("#connection-sslmode").selectOption("")
  await expect(port).toHaveValue("9440")
})
