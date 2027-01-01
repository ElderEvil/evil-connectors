import { expect, test, type Page, type WebSocketRoute } from "@playwright/test"

const longName =
  "Daily subscription revenue by region and campaign with a long name"
async function openList(page: Page) {
  const stamp = (seconds: number) =>
    new Date(Date.now() + seconds * 1000).toISOString()
  const daily = {
    id: "daily",
    name: "Website traffic by day",
    source_id: "web",
    destination_id: "db",
    target: "web_traffic_daily",
    last_output: "web_traffic_daily",
    interval_minutes: 1440,
    last_run: stamp(-7200),
    next_run: stamp(22 * 3600),
    last_rows: 104,
    status: "succeeded",
  }
  const stream = {
    ...daily,
    id: "events",
    name: "Order events",
    target: "events",
    stream: { topic: "orders", partition: 1, batch_size: 100 },
    next_offset: "9007199254740993",
    interval_minutes: null,
    status: "failed",
    last_output: null,
    last_rows: null,
    last_error: "Could not write to the destination. " + "x".repeat(180),
    next_run: stamp(55),
    retry_count: 2,
    kuma_enabled: true,
    kuma_failed: true,
  }
  const jobs = [
    daily,
    stream,
    {
      ...daily,
      id: "new",
      name: longName,
      status: "ready",
      interval_minutes: null,
      last_run: null,
      last_rows: null,
      next_run: null,
    },
    { ...daily, id: "off", name: "Snapshot", next_run: null, last_rows: 1 },
    ...Array.from({ length: 6 }, (_, i) => ({
      ...daily,
      name: "Transfer " + i,
      id: "job" + i,
    })),
  ]
  const connections = [
    { id: "web", name: "Umami · read-only", driver: "postgres" },
    { id: "db", name: "Analytics", driver: "postgres", can_write: true },
  ]
  const writes: string[] = []
  let live: WebSocketRoute | undefined
  await page.routeWebSocket("**/live", (socket) => {
    live = socket
  })
  await page.route("**/api/v1/connectors/?**", (r) =>
    r.fulfill({ json: { data: connections, count: 2 } }),
  )
  await page.route("**/api/v1/pipelines/**", (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname.split("/").pop()
    if (path === "overview")
      return r.fulfill({
        json: { online: true, scheduled: 8, failed: 1, running: 0 },
      })
    if (path === "metrics") return r.fulfill({ json: { buckets: [] } })
    if (req.method() === "POST") {
      writes.push(path!)
      return r.fulfill({ json: stream })
    }
    return r.fulfill({ json: jobs })
  })
  await page.goto("/pipelines")
  await expect(page.getByRole("article")).toHaveCount(10)
  return {
    daily,
    stream,
    writes,
    refresh: () => {
      daily.last_rows = 220
      live!.send(
        JSON.stringify({
          pipelines: [
            {
              id: daily.id,
              status: "running",
              phase: "Writing destination",
              seconds: 12,
            },
          ],
        }),
      )
    },
  }
}

test("scan ten rows, expand by keyboard and keep focus through live refresh", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const { daily, refresh } = await openList(page)
  await expect(page.getByRole("article").last()).toBeInViewport({ ratio: 1 })
  const row = page.getByRole("article", { name: daily.name })
  for (const text of [
    "Daily",
    "104 rows",
    "Umami · read-only",
    "Analytics · web_traffic_daily",
    "2 hours ago",
    "in 22 hours",
    "succeeded",
  ])
    await expect(row).toContainText(text)
  expect((await row.innerText()).match(/web_traffic_daily/g)).toHaveLength(1)
  const time = row.locator("time").last()
  await time.focus()
  await expect(time.locator("span")).toBeVisible()
  await expect(time).toHaveAttribute("datetime", daily.last_run)
  const name = row.getByRole("button", { name: daily.name, exact: true })
  await name.press("Enter")
  const history = row.getByRole("button", { name: "History" })
  await history.focus()
  refresh()
  await expect(row).toContainText("220 rows")
  await expect(row).toContainText("Writing destination · 12s elapsed")
  await expect(row.getByRole("button", { name: "Run now" })).toBeDisabled()
  await expect(name).toHaveAttribute("aria-expanded", "true")
  await expect(history).toBeFocused()
  await expect(page.getByRole("article", { name: longName })).toContainText(
    "never run",
  )
  const paused = page.getByRole("article", { name: "Snapshot" })
  await expect(paused).toContainText("paused")
  await expect(paused.getByText("1 row", { exact: true })).toBeVisible()
})

test("stream errors and retries are visible and offset reset requires confirmation on a phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const { stream, writes } = await openList(page)
  const row = page.getByRole("article", { name: stream.name })
  await expect(row.getByText(stream.last_error)).toBeVisible()
  await expect(row).toContainText(/Retry 2 of 3\s*in \d+s/)
  await expect(row).toContainText("Last alert failed")
  await row.getByRole("button", { name: "Retry" }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByRole("button", { name: "Retry" }).click()
  await row.getByRole("button", { name: stream.name }).click()
  await expect(row).toContainText("Next offset " + stream.next_offset)
  await row.getByRole("button", { name: "Reset offset" }).click()
  await expect(dialog).toContainText("pauses the stream")
  expect(writes).toEqual(["run"])
  await dialog.getByRole("button", { name: "Reset offset" }).click()
  await expect.poll(() => writes).toEqual(["run", "reset-offset"])
  await page.getByRole("button", { name: longName }).click()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  )
})

test("SQL review loads on demand, wraps and copies the saved text on HTTP", async ({
  page,
}) => {
  const sql =
    "-- Звіт\r\nSELECT 'Київ' AS city, 42 AS total\r\n" +
    ("-- " + "detail ".repeat(28) + "\r\n").repeat(60) +
    "  "
  const scripts: string[] = []
  page.on("request", (r) => {
    if (r.resourceType() === "script" && r.url().includes("SqlEditor"))
      scripts.push(r.url())
  })
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: undefined })
    document.addEventListener("copy", (event) => {
      document.body.dataset.copied = event.clipboardData?.getData("text/plain")
    })
  })
  const { daily } = await openList(page)
  await page.route("**/pipelines/daily/sql", (r) => r.fulfill({ json: sql }))
  const row = page.getByRole("article", { name: daily.name })
  await row.getByRole("button", { name: daily.name }).press("Enter")
  expect(scripts).toHaveLength(0)
  await row.getByRole("button", { name: "Review SQL" }).press("Enter")
  const dialog = page.getByRole("dialog")
  const view = dialog.locator(".cm-content")
  await expect(view.locator(".tok-keyword").first()).toHaveText("SELECT")
  await expect(view.locator(".tok-string").first()).toHaveText("'Київ'")
  await expect(view).toHaveAttribute("aria-readonly", "true")
  await expect(view).toHaveAttribute("contenteditable", "false")
  await expect(dialog.locator(".cm-lineNumbers")).toBeVisible()
  const scroll = dialog.locator(".cm-scroller")
  await expect
    .poll(() =>
      scroll.evaluate(
        (e) =>
          e.scrollWidth <= e.clientWidth + 1 && e.scrollHeight > e.clientHeight,
      ),
    )
    .toBe(true)
  await expect(dialog.getByRole("button", { name: "Copy" })).toBeFocused()
  await page.keyboard.press("Tab")
  await expect(view).toBeFocused()
  await page.keyboard.type("XYZ")
  await expect(view).not.toContainText("XYZ")
  await page.keyboard.press("Shift+Tab")
  const copy = dialog.getByRole("button", { name: "Copy" })
  await expect(copy).toBeFocused()
  await copy.press("Enter")
  expect(await page.evaluate(() => document.body.dataset.copied)).toBe(sql)
  await expect(dialog.getByText("Copied")).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(dialog).toBeHidden()
  await expect(row.getByRole("button", { name: "Review SQL" })).toBeFocused()
})
