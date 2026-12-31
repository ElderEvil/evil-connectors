import { sqlEditor, expectSql } from "./utils/sqlEditor"
import { rmSync } from "node:fs"
import { join } from "node:path"
import { expect, test, type Page, type Locator } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser, logOutUser } from "./utils/user"

async function fits(page: Page) {
  await expect
    .poll(
      () =>
        page.evaluate(() => document.documentElement.scrollWidth - innerWidth),
      { message: page.url() },
    )
    .toBeLessThanOrEqual(0)
}

async function checkHeading(page: Page) {
  const main = page.getByRole("main")
  const heading = main.getByRole("heading", { level: 1 })
  await expect(heading).toBeVisible()
  const left = await heading.evaluate((el) => el.getBoundingClientRect().left)
  const edge = await main.evaluate(
    (el) =>
      el.getBoundingClientRect().left +
      parseFloat(getComputedStyle(el).paddingLeft),
  )
  expect(left, page.url()).toBe(edge)
  return left
}

async function tabTo(page: Page, target: Locator) {
  await expect(target).toBeVisible()
  for (let i = 0; i < 35; i++) {
    await page.keyboard.press("Tab")
    if (await target.evaluate((el) => el.matches(":focus-visible"))) break
  }
  await expect(target).toBeFocused()
  expect(
    await target.evaluate((el) => {
      const style = getComputedStyle(el)
      return (
        el.matches(":focus-visible") &&
        (style.outlineStyle !== "none" || style.boxShadow !== "none")
      )
    }),
  ).toBe(true)
}

for (const width of [1280, 1440, 390]) {
  test("main navigation at " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 })
    const main = page.getByRole("main")
    const button = (name: string) =>
      main.getByRole("button", { name, exact: true })
    const routes: [string, Locator][] = [
      [
        "/",
        button("New connection").or(
          main.getByRole("link", { name: /^Resume / }),
        ),
      ],
      ["/connections", button("New connection")],
      ["/queries", main.getByLabel("Search saved queries")],
      ["/joins", main.getByRole("combobox").first()],
      ["/pipelines", button("New pipeline")],
      ["/settings", main.getByRole("tab", { name: "My profile" })],
      ["/styleguide", button("Primary")],
      ["/admin", button("Add User")],
    ]
    let headingLeft: number | undefined
    for (const [url, action] of routes) {
      await page.goto(url)
      await expect(action).toBeVisible()
      if (width > 390) {
        const left = await checkHeading(page)
        headingLeft ??= left
        expect(left, url).toBe(headingLeft)
        await tabTo(page, action)
      }
      await fits(page)
    }
    if (width === 390) {
      await page.getByRole("button", { name: "Open sidebar" }).click()
      await page.getByRole("link", { name: "Connections", exact: true }).click()
      await expect(page).toHaveURL(/\/connections$/)
      await expect(page.getByRole("navigation")).toBeHidden()
    } else {
      await page.keyboard.press("Control+k")
      await expect(
        page.getByRole("combobox", { name: "Search workspace" }),
      ).toBeFocused()
      await page.keyboard.press("Escape")
      await expect(button("Add User")).toBeFocused()
    }
  })
}

test.describe("workspace search", () => {
  test.use({ storageState: { cookies: [], origins: [] } })
  const workspace = test.extend<{
    sources: {
      ids: string[]
      auth: () => Promise<{ Authorization: string }>
      api: string
      email: string
      password: string
    }
  }>({
    sources: async ({ page }, use) => {
      const email = randomEmail(),
        password = randomPassword()
      const owner = await createUser({ email, password })
      await logInUser(page, email, password)
      const auth = async () => ({
        Authorization:
          "Bearer " +
          (await page.evaluate(() => localStorage.getItem("access_token"))),
      })
      const headers = await auth()
      const api = process.env.VITE_API_URL + "/api/v1/"
      const names = ["North", "South", "Offline"]
      const ids: string[] = []
      try {
        for (const name of names) {
          const response = await page.request.post(api + "connectors/", {
            headers,
            data: { name, driver: "sqlite", path: name + ".sqlite" },
          })
          expect(response.ok()).toBeTruthy()
          const { id } = await response.json()
          ids.push(id)
          const ddl = await page.request.post(
            api + "connectors/" + id + "/execute",
            {
              headers,
              data: { sql: "CREATE TABLE orders (" + name + " INT)" },
            },
          )
          expect(ddl.ok()).toBeTruthy()
        }
        const saved = await page.request.post(
          api + "dashboard/connections/" + ids[0] + "/queries",
          { headers, data: { name: "Quarterly", sql: "SELECT 42" } },
        )
        expect(saved.ok()).toBeTruthy()
        await use({ ids, auth, api, email, password })
      } finally {
        for (const name of names)
          rmSync(
            join("../backend/connector-data", owner.id, name + ".sqlite"),
            {
              force: true,
            },
          )
      }
    },
  })
  workspace(
    "open a specific table or draft despite an offline source and isolate accounts",
    async ({ page, sources: { ids, auth, api, password } }) => {
      let release!: () => void
      const offline = new Promise<void>((resolve) => {
        release = resolve
      })
      await page.route(
        "**/connectors/" + ids[2] + "/catalog/schemas",
        async (route) => {
          await offline
          await route.fulfill({ status: 503 })
        },
      )
      await page.goto("/queries")
      await expect(page.getByLabel("Search saved queries")).toBeVisible()
      const input = page.getByRole("combobox", { name: "Search workspace" })
      const options = page.getByRole("listbox").getByRole("option")
      let reads = 0
      page.on("request", (r) => {
        if (r.url().includes("/catalog/")) reads++
      })
      await page.keyboard.press("Control+k")
      await input.pressSequentially("orders")
      await expect(options).toHaveCount(2)
      await expect(page.getByText("Searching catalogs…")).toBeVisible()
      release()
      await expect(page.getByText(/Could not search Offline/)).toBeVisible()
      await expect(options.filter({ hasText: "North · main" })).toHaveCount(1)
      await expect(options.filter({ hasText: "South · main" })).toHaveCount(1)
      await input.fill("not_a_table")
      await expect(page.getByText(/No results/)).toBeVisible()
      await input.fill("orders")
      await input.press("ArrowDown")
      await expect(options.nth(1)).toHaveAttribute("aria-selected", "true")
      await input.press("ArrowUp")
      await expect(options.first()).toHaveAttribute("aria-selected", "true")
      expect(reads).toBe(5)
      await input.fill("South orders")
      await input.press("Enter")
      await expect(
        page.getByRole("columnheader", { name: "South" }),
      ).toBeVisible()
      for (const width of [1280, 1440, 390]) {
        await page.setViewportSize({ width, height: 850 })
        await fits(page)
        if (width > 390) {
          await checkHeading(page)
          await tabTo(
            page,
            page.getByRole("tab", { name: "Data", exact: true }),
          )
          await page.keyboard.press("Control+k")
          await input.pressSequentially("South orders")
          await expect(options).toHaveCount(1)
          await input.press("Enter")
          await expect(
            page.getByRole("columnheader", { name: "South" }),
          ).toBeVisible()
        }
      }
      await page.setViewportSize({ width: 1440, height: 850 })
      await page.getByLabel("Switch connection").selectOption(ids[0]!)
      await expect(page.getByRole("heading", { name: "North" })).toBeVisible()
      await page.keyboard.press("Meta+k")
      await input.fill("Quarterly")
      await expect(options).toHaveCount(1)
      await input.press("Enter")
      await expectSql(page, "SELECT 42")
      await page.getByRole("button", { name: "Search workspace" }).click()
      await input.fill("South")
      await expect(options.first()).toContainText("South")
      await input.press("Enter")
      await expect(page.getByRole("heading", { name: "South" })).toBeVisible()
      await logOutUser(page)
      const other = randomEmail()
      await createUser({ email: other, password })
      await logInUser(page, other, password)
      await page.keyboard.press("Control+k")
      await expect(page.getByText(/No results/)).toBeVisible()
      await expect(options).toHaveCount(0)
      const denied = await page.request.get(
        api + "connectors/" + ids[0] + "/catalog/schemas",
        { headers: await auth() },
      )
      expect(denied.status()).toBe(403)
    },
  )
  workspace(
    "table lookup preserves SQL, write mode and result",
    async ({ page, sources: { ids } }) => {
      await page.goto("/connections/" + ids[0] + "?tab=sql")
      const editor = sqlEditor(page)
      await page.getByRole("button", { name: "Read / Write" }).click()
      await editor.fill("SELECT 381 AS sample")
      await page.getByRole("button", { name: "Execute statement" }).click()
      await expect(page.getByRole("cell", { name: "381" })).toBeVisible()
      await page.keyboard.press("Control+k")
      const search = page.getByRole("combobox", { name: "Search workspace" })
      await search.fill("North orders")
      await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(1)
      await search.press("Enter")
      await expect(
        page.getByRole("columnheader", { name: "North" }),
      ).toBeVisible()
      await page.getByRole("tab", { name: "SQL console" }).click()
      await expectSql(page, "SELECT 381 AS sample")
      await expect(
        page.getByRole("button", { name: "Execute statement" }),
      ).toBeVisible()
      await expect(page.getByRole("cell", { name: "381" })).toBeVisible()
    },
  )
  for (const width of [1280, 1440]) {
    workspace(
      "switching connections keeps private drafts separate at " + width,
      async ({ page, sources: { ids, email, password } }) => {
        await page.setViewportSize({ width, height: 850 })
        await page.goto("/connections/" + ids[0] + "?tab=sql")
        const editor = sqlEditor(page)
        await editor.fill("SELECT 783")
        const switcher = page.getByLabel("Switch connection")
        const sql = page.getByRole("tab", { name: "SQL console" })
        await switcher.selectOption(ids[1]!)
        await expect(page.getByRole("heading", { name: "South" })).toBeVisible()
        await sql.click()
        await expectSql(page, "")
        await switcher.selectOption(ids[0]!)
        await expect(page.getByRole("heading", { name: "North" })).toBeVisible()
        await sql.click()
        await expectSql(page, "SELECT 783")
        await page.getByRole("button", { name: "Read / Write" }).click()
        await editor.press("Control+k")
        const input = page.getByRole("combobox", { name: "Search workspace" })
        await input.fill("Quarterly")
        await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(
          1,
        )
        await input.press("Enter")
        await expectSql(page, "SELECT 42")
        await expect(
          page.getByRole("button", { name: "Run query" }),
        ).toBeVisible()
        await editor.press("Control+k")
        await input.fill("North orders")
        await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(
          1,
        )
        await input.press("Enter")
        await expect(
          page.getByRole("columnheader", { name: "North" }),
        ).toBeVisible()
        await sql.click()
        await expectSql(page, "SELECT 42")
        await expect(
          page.getByRole("button", { name: "Quarterly" }),
        ).toHaveAttribute("aria-pressed", "true")
        await page.getByRole("button", { name: /^Query 1/ }).click()
        await expectSql(page, "SELECT 783")
        await expect(
          page.getByRole("button", { name: "Execute statement" }),
        ).toBeVisible()
        await page.getByTestId("user-menu").click()
        await page.getByRole("menuitem", { name: "Log out" }).click()
        await page.waitForURL("/login")
        await logInUser(page, email, password)
        await page.getByRole("link", { name: "Resume North" }).click()
        await sql.click()
        await expectSql(page, "")
        await expect(
          page.getByRole("group", { name: "Query tabs" }).getByRole("button"),
        ).toHaveCount(1)
      },
    )
  }
  workspace(
    "rank exact tables, preserve a keyboard selection and reuse successful catalogs",
    async ({ page, sources: { api, ids, auth } }) => {
      const headers = await auth()
      for (const name of ["Orders by city", "Orders"]) {
        const saved = await page.request.post(
          api + "dashboard/connections/" + ids[0] + "/queries",
          { headers, data: { name, sql: "SELECT 1" } },
        )
        expect(saved.ok()).toBeTruthy()
      }
      let reads = 0
      page.on("request", (r) => {
        if (r.url().includes("/catalog/")) reads++
      })
      let release!: () => void
      const late = new Promise<void>((resolve) => {
        release = resolve
      })
      await page.route(
        "**/connectors/" + ids[1] + "/catalog/schemas",
        async (route) => {
          await late
          await route.continue()
        },
      )
      await page.keyboard.press("Control+k")
      const input = page.getByRole("combobox", { name: "Search workspace" })
      await input.fill("orders")
      const results = page.getByRole("listbox").getByRole("option")
      await expect(results).toHaveCount(4)
      await input.press("ArrowUp")
      release()
      await expect(results).toHaveCount(5)
      await expect(results.first()).toContainText("· main")
      await expect(results.nth(3)).toContainText("OrdersNorth")
      await expect(results.last()).toContainText("Orders by city")
      await expect(results.last()).toHaveAttribute("aria-selected", "true")
      await input.press("Escape")
      await page.keyboard.press("Control+k")
      await input.fill("orders")
      await expect(results).toHaveCount(5)
      expect(reads).toBe(6)
      await page.getByRole("button", { name: "Refresh catalogs" }).click()
      await expect.poll(() => reads).toBe(12)
      await expect(results).toHaveCount(5)
      await input.press("Enter")
      await expect(page.getByText("main.orders", { exact: true })).toBeVisible()
      await page.getByRole("tab", { name: "SQL console" }).click()
      await page.getByRole("button", { name: "Read / Write" }).click()
      await sqlEditor(page).fill("CREATE TABLE shipments (id INTEGER)")
      await page.getByRole("button", { name: "Execute statement" }).click()
      await expect(
        page.locator('[data-slot="badge"]').filter({ hasText: /^CREATE$/ }),
      ).toBeVisible()
      await page.keyboard.press("Control+k")
      await input.fill("shipments")
      await expect(results).toHaveCount(1)
    },
  )
  workspace(
    "cancel switching away while SQL is running",
    async ({ page, sources: { ids } }) => {
      await page.goto("/connections/" + ids[0] + "?tab=sql")
      await sqlEditor(page).fill("SELECT 792")
      let release!: () => void
      const hold = new Promise<void>((resolve) => {
        release = resolve
      })
      await page.route("**/connectors/" + ids[0] + "/query", async (route) => {
        await hold
        await route.continue()
      })
      const request = page.waitForRequest("**/connectors/" + ids[0] + "/query")
      await page.getByRole("button", { name: "Run query" }).click()
      await request
      const confirmation = page.waitForEvent("dialog")
      page.once("dialog", (dialog) => dialog.dismiss())
      const switcher = page.getByLabel("Switch connection")
      await switcher.selectOption(ids[1]!)
      release()
      expect((await confirmation).message()).toContain("SQL is still running")
      await expect(switcher).toHaveValue(ids[0]!)
      await expect(page.getByRole("cell", { name: "792" })).toBeVisible()
    },
  )
})
