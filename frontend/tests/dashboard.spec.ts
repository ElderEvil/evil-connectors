import { sqlEditor, expectSql } from "./utils/sqlEditor"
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
  await expect(
    page.getByRole("heading", { name: "Connect your first data source" }),
  ).toBeVisible()
  await expect(
    page.getByRole("region", { name: "Pipeline activity" }),
  ).toHaveCount(0)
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
    await sqlEditor(page).fill(sql)
    await button("Run query").click()
    await expect(page.getByRole("cell", { name: "42" })).toBeVisible()
    await button("Save query").click()
    await dialog.getByLabel("Query name").fill("My answer")
    await button("Save to favorites").click()
    await expect(dialog).toBeHidden()
    await page.goto("/")
    await expect(page.getByText(sql, { exact: true })).toBeVisible()
    await expect(page.getByText("1 succeeded")).toBeVisible()
    await expect(page.getByText("1 query", { exact: true })).toBeVisible()
    await page.getByRole("link", { name: /My answer/ }).click()
    await expectSql(page, sql)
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
    await expectSql(page, "SELECT 77")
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

test.describe("dashboard summaries", () => {
  test.use({ storageState: "playwright/.auth/user.json" })

  const warehouse = {
    id: "a",
    name: "Warehouse",
    driver: "postgres",
    shared: true,
  }
  const dashboard = {
    connections: [
      warehouse,
      { ...warehouse, id: "b", name: "Archive", shared: false },
    ],
    activity: [1, 10000, 0, 0, 0, 0, 0].map((succeeded, i) => ({
      day: "2026-11-0" + (i + 1),
      succeeded,
      failed: i === 1 ? 2 : 0,
    })),
    runs: [],
    saved: [{ id: "x", connector_id: "a", name: "Orders" }],
  }
  const overview = { online: true, running: 0, scheduled: 1, failed: 0 }
  const metrics = {
    interval_minutes: 60,
    buckets: Array.from({ length: 24 }, (_, i) => ({
      started_at: new Date(Date.UTC(2026, 10, 7, i)).toISOString(),
      succeeded: 2,
      failed: 0,
    })),
  }

  test.beforeEach(async ({ page }) => {
    await page.route("**/api/v1/dashboard", (r) =>
      r.fulfill({ json: dashboard }),
    )
    await page.route("**/pipelines/overview", (r) =>
      r.fulfill({ json: overview }),
    )
    await page.route("**/pipelines/metrics?window=24h", (r) =>
      r.fulfill({ json: metrics }),
    )
  })

  test("summary links, busy and quiet UTC days, and keyboard inspection", async ({
    page,
  }) => {
    await page.goto("/")
    for (const [name, path] of [
      ["2 connections (1 shared with you)", "/connections"],
      ["1 saved query", "/queries"],
      ["1 scheduled pipeline", "/pipelines"],
    ] as const)
      await expect(
        page.getByRole("link", { name, exact: true }),
      ).toHaveAttribute("href", path)
    await expect(page.getByText("10003 queries")).toBeVisible()
    const queries = page.getByRole("region", { name: "Query activity" })
    const days = queries.getByRole("img")
    await expect(days).toHaveCount(7)
    const detail = "2026-11-02 UTC · 10000 succeeded · 2 failed"
    await days.first().hover()
    await expect(
      queries.getByText("2026-11-01 UTC · 1 succeeded · 0 failed"),
    ).toBeVisible()
    await days.first().focus()
    await page.keyboard.press("ArrowRight")
    await expect(days.nth(1)).toBeFocused()
    await expect(days.nth(1)).toHaveAccessibleName(detail)
    await expect(queries.getByText(detail)).toBeVisible()
    await page.keyboard.press("Escape")
    await expect(queries.getByText(detail)).toBeHidden()
    await expect(queries.getByText("2 failed", { exact: true })).toBeVisible()
    const pipelines = page.getByRole("region", { name: "Pipeline activity" })
    await expect(pipelines.getByText("All runs succeeded")).toBeVisible()
    const hours = pipelines.getByRole("img", { name: /UTC/ })
    await expect(hours).toHaveCount(24)
    await hours.first().focus()
    await expect(
      pipelines.getByText(
        "2026-11-07 00:00–01:00 UTC · 2 succeeded · 0 failed",
      ),
    ).toBeVisible()
    await expect(
      pipelines.getByRole("link", { name: "Pipelines" }),
    ).toHaveAttribute("href", "/pipelines")
    await page.setViewportSize({ width: 390, height: 844 })
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390)
  })

  test("recent queries use the full width and expose truncated SQL", async ({
    page,
  }) => {
    const snippet =
      // Stored snippets stop at 160 characters. Use a long one so it overflows in narrow fallback fonts.
      "SELECT region, count(*) AS total_orders FROM orders WHERE placed_at > current_date - interval '7 days' AND ok GROUP BY region ORDER BY count(*) DESC LIMIT 100"
    const runs = Array.from({ length: 13 }, (_, i) => ({
      id: String(i),
      connector_id: "a",
      snippet: i === 1 ? null : i === 0 ? snippet : "SELECT " + i,
      write: i === 2,
      success: i !== 2,
      rows: i === 2 ? null : 8,
      duration_ms: 14.25,
      ran_at: "2026-11-07T12:30:00Z",
    }))
    await page.route("**/api/v1/dashboard", (r) =>
      r.fulfill({ json: { ...dashboard, saved: [], runs } }),
    )
    await page.goto("/")
    const table = page.getByRole("table", { name: "Recent queries" })
    const rows = table.locator("tbody tr")
    await expect(rows).toHaveCount(10)
    await expect(table.getByRole("columnheader")).toHaveText([
      "Status",
      "SQL",
      "Connection",
      "Mode",
      "Time",
      "Duration",
      "Rows",
    ])
    await expect(rows.nth(1).getByText("API key execution")).toBeVisible()
    await expect(
      rows.nth(2).getByRole("cell", { name: "Failed" }),
    ).toBeVisible()
    await expect(rows.nth(2).getByText("Read / Write")).toBeVisible()
    await expect(
      page.getByText("Star a connection or save a query."),
    ).toBeVisible()
    const code = table.getByText(snippet, { exact: true })
    for (const width of [1280, 1440, 1920]) {
      await page.setViewportSize({ width, height: 1080 })
      const [left, right] = await Promise.all(
        ["Query activity", "Pipeline activity"].map((name) =>
          page.getByRole("region", { name }).boundingBox(),
        ),
      )
      const [connections, favorites] = await Promise.all(
        ["Recent connections", "Favorites"].map((name) =>
          page.getByRole("heading", { name, exact: true }).boundingBox(),
        ),
      )
      expect(connections!.y).toBe(favorites!.y)
      expect(connections!.x).toBe(left!.x)
      expect(favorites!.x).toBe(right!.x)
      const box = (await table.boundingBox())!
      expect(box.x).toBe(left!.x)
      expect(box.x + box.width).toBe(right!.x + right!.width)
      expect(
        await rows
          .first()
          .evaluate(
            (row) =>
              new Set(
                Array.from(
                  row.querySelectorAll("td"),
                  (cell) => cell.offsetTop,
                ),
              ).size,
          ),
      ).toBe(1)
      expect(await code.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(
        true,
      )
    }
    await code.hover()
    await expect(code).toHaveCSS("white-space", "pre-wrap")
    await page.mouse.move(0, 0)
    await page.getByRole("button", { name: "Clear history" }).focus()
    await page.keyboard.press("Tab")
    await expect(code).toBeFocused()
    await expect(code).toHaveCSS("white-space", "pre-wrap")
    await page.keyboard.press("Escape")
    await expect(code).toHaveCSS("white-space", "nowrap")
    await page.getByRole("button", { name: "Show latest 13" }).click()
    await expect(rows).toHaveCount(13)
    await page.getByRole("button", { name: "Show less" }).click()
    await expect(rows).toHaveCount(10)
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(rows.first()).toHaveCSS("display", "grid")
    await expect(rows.nth(2).getByText("Failed").last()).toBeVisible()
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390)
  })

  test("a failed dashboard refresh keeps recent work until retry succeeds", async ({
    page,
  }) => {
    await page.goto("/")
    const pin = page.getByRole("button", { name: "Pin Warehouse" })
    await expect(pin).toBeVisible()
    await page.route("**/dashboard/connections/a/pin*", (r) =>
      r.fulfill({ json: {} }),
    )
    await page.route("**/api/v1/dashboard", (r) =>
      r.fulfill({
        json: { ...dashboard, connections: [{ ...warehouse, pinned: true }] },
      }),
    )
    await page.route("**/api/v1/dashboard", (r) => r.fulfill({ status: 503 }), {
      times: 4,
    })
    await pin.click()
    await expect(page.getByText(/Could not refresh/)).toBeVisible({
      timeout: 12000,
    })
    await expect(pin).toBeVisible()
    await expect(page.getByText("10003 queries")).toBeVisible()
    await page.getByRole("button", { name: "Retry" }).click()
    await expect(
      page.getByRole("button", { name: "Unpin Warehouse" }),
    ).toBeVisible()
    await expect(page.getByText(/Could not refresh/)).toHaveCount(0)
  })

  for (const endpoint of ["overview", "metrics"])
    test(
      "a failed " + endpoint + " refresh keeps the chart until recovery",
      async ({ page }) => {
        await page.clock.install()
        await page.goto("/")
        const card = page.getByRole("region", { name: "Pipeline activity" })
        await expect(card.getByText("All runs succeeded")).toBeVisible()
        await page.route(
          "**/pipelines/" + endpoint + "*",
          (r) => r.fulfill({ status: 503 }),
          { times: 4 },
        )
        await page.clock.fastForward(15000)
        await expect(card.getByText(/Could not refresh/)).toBeVisible({
          timeout: 12000,
        })
        await expect(card.getByRole("img", { name: /UTC/ })).toHaveCount(24)
        await expect(card.getByText("48 succeeded")).toBeVisible()
        await expect(card.getByText("All runs succeeded")).toHaveCount(0)
        if (endpoint === "overview")
          await expect(page.getByText("1 scheduled pipeline")).toHaveCount(0)
        await card.getByRole("button", { name: "Retry" }).click()
        await expect(card.getByText("All runs succeeded")).toBeVisible()
        await expect(card.getByText(/Could not refresh/)).toHaveCount(0)
      },
    )

  test("retry the dashboard before showing counts", async ({ page }) => {
    await page.route("**/api/v1/dashboard", (r) => r.fulfill({ status: 503 }), {
      times: 4,
    })
    await page.goto("/")
    await expect(page.getByRole("alert")).toContainText(
      "Could not load the dashboard",
      { timeout: 12000 },
    )
    await expect(
      page.getByText(/shared with you|scheduled pipeline/),
    ).toHaveCount(0)
    await page.getByRole("button", { name: "Retry" }).click()
    await expect(page.getByText("1 scheduled pipeline")).toBeVisible()
  })

  test("no queries or pipelines, no invented counts", async ({ page }) => {
    await page.route("**/api/v1/dashboard", (r) =>
      r.fulfill({
        json: {
          connections: [{ ...warehouse, shared: false }],
          activity: dashboard.activity.map(({ day }) => ({
            day,
            succeeded: 0,
            failed: 0,
          })),
          runs: [],
          saved: [],
        },
      }),
    )
    await page.route("**/pipelines/overview", (r) =>
      r.fulfill({ json: { ...overview, scheduled: 0 } }),
    )
    await page.route("**/pipelines/metrics*", (r) =>
      r.fulfill({
        json: { buckets: metrics.buckets.map((b) => ({ ...b, succeeded: 0 })) },
      }),
    )
    await page.goto("/")
    await expect(
      page.getByRole("link", { name: "1 connection", exact: true }),
    ).toBeVisible()
    await expect(page.getByText("No queries this week")).toBeVisible()
    await expect(page.getByText("No completed runs")).toBeVisible()
    await expect(
      page.getByText(/scheduled pipeline|saved queries|shared with you/),
    ).toHaveCount(0)
    await expect(page.getByRole("img", { name: /UTC/ })).toHaveCount(0)
    await expect(
      page.getByRole("link", { name: "View pipelines" }),
    ).toHaveAttribute("href", "/pipelines")
  })

  for (const [status, health] of [
    ["Worker offline", { online: false, failed: 2 }],
    ["2 pipelines failed", { failed: 2 }],
    ["1 running", { running: 1 }],
    ["Earlier runs failed", {}],
  ] as const)
    test(
      status + " is separate from the failed run count",
      async ({ page }) => {
        await page.route("**/pipelines/overview", (r) =>
          r.fulfill({ json: { ...overview, ...health, scheduled: 3 } }),
        )
        await page.route("**/pipelines/metrics*", (r) =>
          r.fulfill({
            json: {
              ...metrics,
              buckets: metrics.buckets.map((b, i) => ({
                ...b,
                failed: i === 0 ? 5 : 0,
              })),
            },
          }),
        )
        await page.goto("/")
        await expect(page.getByText(status, { exact: true })).toBeVisible()
        await expect(page.getByText("5 failed", { exact: true })).toBeVisible()
        await expect(page.getByText("3 scheduled pipelines")).toBeVisible()
        await expect(page.getByText("All runs succeeded")).toHaveCount(0)
      },
    )

  for (const endpoint of ["overview", "metrics"])
    test(
      endpoint + " loading, failure and retry keep recent work in place",
      async ({ page }) => {
        let release!: () => void
        const pending = new Promise<void>((resolve) => {
          release = resolve
        })
        await page.route(
          "**/pipelines/" + endpoint + "*",
          async (r) => {
            await pending
            await r.fulfill({ status: 503 })
          },
          { times: 4 },
        )
        await page.goto("/")
        await expect(page.getByLabel("Loading pipeline activity")).toBeVisible()
        const recent = page.getByRole("heading", { name: "Recent connections" })
        const top = await recent.evaluate(
          (el) => el.getBoundingClientRect().top,
        )
        release()
        await expect(page.getByRole("alert")).toContainText(
          "Could not load pipeline",
          { timeout: 12000 },
        )
        await expect(page.getByText("All runs succeeded")).toHaveCount(0)
        if (endpoint === "overview")
          await expect(page.getByText("1 scheduled pipeline")).toHaveCount(0)
        await page.getByRole("button", { name: "Retry" }).click()
        await expect(page.getByText("All runs succeeded")).toBeVisible()
        expect(
          await recent.evaluate((el) => el.getBoundingClientRect().top),
        ).toBe(top)
      },
    )
})
