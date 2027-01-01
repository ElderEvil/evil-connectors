import { expect, test, type Page } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"

const connections = [
  { id: "orders", name: "Orders", driver: "sqlite" },
  { id: "warehouse", name: "Warehouse", driver: "duckdb" },
  { id: "events", name: "Events", driver: "kafka" },
  { id: "archive", name: "Archive", driver: "s3" },
].map((c) => ({ ...c, can_write: true }))
const original = {
  id: "daily",
  name: "Daily orders",
  source_id: "orders",
  destination_id: "warehouse",
  status: "ready",
  target: "orders",
  next_run: "2030-01-01T00:00:00Z",
  interval_minutes: 60,
  watermark: "42",
  watermark_column: "id",
}
const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true })
const node = (page: Page, id: string) =>
  page.locator('.vue-flow__node[data-id="' + id + '"]')
const disclosure = (page: Page) =>
  page.getByText("Link without dragging", { exact: true })
async function open(page: Page, existing = false, palette = connections) {
  const jobs = existing ? [{ ...original }] : []
  const writes: string[] = []
  await page.route("**/api/v1/connectors/?**", (route) =>
    route.fulfill({ json: { data: palette, count: palette.length } }),
  )
  await page.route("**/api/v1/pipelines/**", (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.split("/").pop()
    if (request.method() === "GET") {
      if (!path) return route.fulfill({ json: jobs })
      if (path === "sql")
        return route.fulfill({ json: "SELECT id FROM orders" })
      return route.continue()
    }
    writes.push(request.method() + " " + path)
    const { sql, ...body } = request.postDataJSON()
    expect(sql).toContain("SELECT")
    const job = { ...body, id: path || "new", status: "ready", next_run: null }
    jobs.splice(0, jobs.length, job)
    return route.fulfill({ json: job })
  })
  await page.goto("/pipelines")
  await button(page, "Canvas").press("Enter")
  await button(page, "Edit").press("Enter")
  await expect(page.getByLabel("Search connections")).toBeVisible()
  return { jobs, writes }
}
async function link(page: Page, from: string, to: string) {
  await node(page, from)
    .locator(".source")
    .dragTo(node(page, to).locator(".target"), { steps: 15 })
}
async function details(page: Page) {
  const dialog = page.getByRole("dialog")
  await expect(dialog.getByLabel("Source connection")).toHaveValue("orders")
  await expect(dialog.getByLabel("Destination connection")).toHaveValue(
    "warehouse",
  )
  await dialog.getByLabel("Pipeline name").pressSequentially("Copy orders")
  await dialog
    .getByLabel("Read-only SQL")
    .pressSequentially("SELECT id FROM orders")
  await dialog.getByLabel("Existing table").pressSequentially("orders")
  await button(page, "Create pipeline").press("Enter")
  await expect(button(page, "Inspect Copy orders")).toBeVisible()
  await expect(page.locator(".vue-flow__edge-path")).toHaveCount(2)
  await expect(page.getByText("0 drafts")).toBeVisible()
}
test("drag connections onto an empty canvas, cancel a link and then save", async ({
  page,
}) => {
  const { writes } = await open(page)
  const pane = page.locator(".vue-flow__pane")
  for (const [name, x] of [
    ["Orders", 160],
    ["Warehouse", 540],
  ] as const)
    await button(page, "Add " + name)
      .locator("..")
      .dragTo(pane, { targetPosition: { x, y: 240 } })
  await expect(page.getByText("2 drafts")).toBeVisible()
  await link(page, "draftorders", "draftwarehouse")
  await expect(page.locator(".vue-flow__edge-path")).toHaveCount(1)
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click()
  expect(writes).toEqual([])
  await expect(page.locator(".vue-flow__edge-path")).toHaveCount(0)
  await link(page, "draftorders", "draftwarehouse")
  await details(page)
  expect(writes).toEqual(["POST "])
})
test("create with only the keyboard and searchable palette", async ({
  page,
}) => {
  const { writes } = await open(page)
  const search = page.getByLabel("Search connections")
  await search.pressSequentially("ware")
  await expect(button(page, "Add Orders")).toHaveCount(0)
  await search.press("ControlOrMeta+a")
  await search.press("Backspace")
  await button(page, "Add Orders").press("Enter")
  await button(page, "Add Warehouse").press("Enter")
  await disclosure(page).press("Enter")
  await button(page, "Link connections").press("Enter")
  await details(page)
  expect(writes).toEqual(["POST "])
})
test("refuse invalid Kafka links during dragging", async ({ page }) => {
  const { writes } = await open(page)
  await button(page, "Add Events").click()
  await button(page, "Add Archive").click()
  await link(page, "draftevents", "draftarchive")
  await expect(
    page.locator(".canvas").getByText(/upsert support/),
  ).toBeVisible()
  await page.getByLabel("Search connections").click()
  await expect(page.locator(".canvas").getByRole("alert")).toHaveCount(0)
  await link(page, "draftarchive", "draftevents")
  await expect(
    page.locator(".canvas").getByText(/only be a source/),
  ).toBeVisible()
  await expect(page.locator(".canvas").getByRole("alert")).toHaveCount(0, {
    timeout: 7000,
  })
  await expect(page.getByRole("dialog")).toHaveCount(0)
  expect(writes).toEqual([])
})
test("reconnect a scheduled pipeline and review the checkpoint reset", async ({
  page,
}) => {
  const { writes } = await open(page, true)
  await button(page, "Add Archive").click()
  await page
    .locator(".vue-flow__edgeupdater-target")
    .dragTo(node(page, "draftarchive").locator(".target"), { steps: 15 })
  const dialog = page.getByRole("dialog")
  await expect(dialog.getByLabel("Destination connection")).toHaveValue(
    "archive",
  )
  await expect(
    dialog.getByText(/resets the watermark.*pauses the schedule/),
  ).toBeVisible()
  expect(writes).toEqual([])
  await dialog.getByLabel("Bucket").fill("reports")
  await button(page, "Save changes").click()
  await expect(node(page, "destinationarchive")).toBeVisible()
  expect(writes).toEqual(["PUT daily"])
})
test("refresh preserves drafts and placed cards, leaving requires consent", async ({
  page,
}) => {
  const { jobs } = await open(page, true)
  await button(page, "Add Events").click()
  const card = node(page, "draftevents")
  await expect(card).toBeVisible()
  await card.dragTo(card, {
    sourcePosition: { x: 12, y: 15 },
    targetPosition: { x: 55, y: 50 },
    steps: 10,
  })
  const position = await card.evaluate(
    (el) => (el as HTMLElement).style.transform,
  )
  jobs.push({ ...original, id: "remote", name: "Other pipeline" })
  await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")))
  await expect(button(page, "Inspect Other pipeline")).toBeVisible()
  expect(
    await card.evaluate((el) => (el as HTMLElement).style.transform),
  ).toEqual(position)
  await button(page, "List").click()
  await button(page, "Cancel").click()
  await expect(card).toBeVisible()
  await button(page, "List").click()
  await button(page, "Discard drafts").click()
  await expect(card).toHaveCount(0)
})
test("390px touch menu edits a pipeline without dragging", async ({
  browser,
  baseURL,
}) => {
  const page = await browser.newPage({
    baseURL,
    storageState: "playwright/.auth/user.json",
    viewport: { width: 390, height: 844 },
    hasTouch: true,
  })
  try {
    await open(page, true)
    const select = (name: string) =>
      page.getByRole("combobox", { name, exact: true })
    await select("Pipeline").selectOption("daily")
    await select("Source").selectOption("warehouse")
    await button(page, "Edit pipeline").tap()
    await expect(page.getByLabel("Source connection")).toHaveValue("warehouse")
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390)
    await button(page, "Cancel").tap()
    await button(page, "Add Archive").tap()
    await expect(node(page, "draftarchive")).toBeVisible()
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390)
  } finally {
    await page.close()
  }
})

test("Kafka retains the offset for batch size edits but resets it on reconnect", async ({
  page,
}) => {
  await page.route("**/kafka/topics", (r) =>
    r.fulfill({ json: [{ name: "orders", partitions: [0] }] }),
  )
  const { jobs, writes } = await open(page, true)
  Object.assign(jobs[0], {
    source_id: "events",
    name: "Stream",
    watermark: null,
    watermark_column: null,
    stream: {
      topic: "orders",
      partition: 0,
      batch_size: 100,
      start: "earliest",
    },
    next_offset: "0",
  })
  await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")))
  await expect(button(page, "Inspect Stream")).toBeVisible()
  await disclosure(page).click()
  await page
    .getByRole("combobox", { name: "Pipeline", exact: true })
    .selectOption("daily")
  await button(page, "Edit pipeline").click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Batch size").fill("150")
  await expect(dialog.getByRole("status")).toHaveText(
    "Saving pauses the stream.",
  )
  await dialog.getByLabel("Destination connection").selectOption("orders")
  await expect(dialog.getByRole("status")).toHaveText(
    "Saving resets the Kafka offset. Saving pauses the stream.",
  )
  await button(page, "Cancel").click()
  expect(writes).toEqual([])
})

test.describe("canvas API integration", () => {
  test.use({ storageState: { cookies: [], origins: [] } })
  test("only submit creates a paused pipeline with no runs", async ({
    page,
  }) => {
    const email = randomEmail(),
      password = randomPassword()
    await createUser({ email, password })
    await logInUser(page, email, password)
    const headers = {
      Authorization:
        "Bearer " +
        (await page.evaluate(() => localStorage.getItem("access_token"))),
    }
    const root = process.env.VITE_API_URL + "/api/v1/"
    for (const driver of ["sqlite", "duckdb"]) {
      const response = await page.request.post(root + "connectors/", {
        headers,
        data: { driver, name: driver, path: "canvas." + driver },
      })
      expect(response.ok()).toBeTruthy()
    }
    await page.goto("/pipelines")
    await button(page, "Canvas").click()
    await button(page, "Edit").click()
    await button(page, "Add sqlite").click()
    await button(page, "Add duckdb").click()
    await disclosure(page).click()
    await button(page, "Link connections").click()
    const list = async () =>
      (await page.request.get(root + "pipelines/", { headers })).json()
    expect(await list()).toEqual([])
    const dialog = page.getByRole("dialog")
    await dialog.getByLabel("Pipeline name").fill("Snapshot")
    await dialog.getByLabel("Read-only SQL").fill("SELECT 1 AS id")
    await dialog.getByLabel("Existing table").fill("orders")
    await dialog.getByLabel("Schedule").selectOption("60")
    await button(page, "Create pipeline").click()
    await expect(button(page, "Inspect Snapshot")).toBeVisible()
    expect(await list()).toMatchObject([
      {
        name: "Snapshot",
        interval_minutes: 60,
        next_run: null,
        last_run: null,
        status: "ready",
      },
    ])
    await expect(
      page.getByRole("region", { name: "Pipeline canvas" }),
    ).not.toContainText("SELECT")
  })
})

for (const width of [1280, 1440]) {
  test(
    "palette scroll and keyboard search at " + width + "px",
    async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      const many = Array.from({ length: 36 }, (_, i) => ({
        ...connections[0],
        id: "db" + i,
        name: "Database " + i,
      }))
      await open(page, true, many)
      const palette = page.getByLabel("Connection palette")
      const list = palette.getByRole("list")
      await expect(button(page, "Link connections")).toBeHidden()
      await expect(button(page, "Add Database 8")).toBeInViewport()
      await button(page, "Add Database 35").scrollIntoViewIfNeeded()
      await expect(button(page, "Add Database 35")).toBeInViewport()
      const search = palette.getByLabel("Search connections")
      await expect(search).toBeInViewport()
      await search.fill("Database 23")
      await expect(list.getByRole("listitem")).toHaveCount(1)
      await search.fill("")
      const height = await list.evaluate((el) => el.clientHeight)
      await disclosure(page).press("Enter")
      await expect(button(page, "Link connections")).toBeVisible()
      expect(await list.evaluate((el) => el.clientHeight)).toBeLessThan(height)
      await palette
        .getByRole("combobox", { name: "Source", exact: true })
        .press("Escape")
      await expect(disclosure(page)).toBeFocused()
      await expect(button(page, "Link connections")).toBeHidden()
    },
  )
}

const transform = (page: Page) =>
  page
    .locator(".vue-flow__viewport")
    .evaluate((el) => (el as HTMLElement).style.transform)
test("keep pan and zoom when adding a visible card and saving a source reconnect", async ({
  page,
}) => {
  const { writes } = await open(page, true)
  await page.locator(".vue-flow__controls-zoomout").click()
  const pane = page.locator(".vue-flow__pane")
  await pane.dragTo(pane, {
    sourcePosition: { x: 100, y: 90 },
    targetPosition: { x: 120, y: 120 },
    steps: 8,
  })
  const before = await transform(page)
  await button(page, "Add Archive").click()
  await expect(node(page, "draftarchive")).toBeInViewport()
  expect(await transform(page)).toBe(before)
  await page
    .locator(".vue-flow__edgeupdater-source")
    .dragTo(node(page, "draftarchive").locator(".source"), { steps: 15 })
  await expect(page.getByLabel("Source connection")).toHaveValue("archive")
  await button(page, "Save changes").click()
  await expect(node(page, "sourcearchive")).toBeVisible()
  expect(writes).toEqual(["PUT daily"])
  expect(await transform(page)).toBe(before)
})
test("pan only enough to reveal an offscreen card without zooming", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 1080 })
  await open(page, true)
  const pane = page.locator(".vue-flow__pane")
  await pane.dragTo(pane, {
    sourcePosition: { x: 520, y: 90 },
    targetPosition: { x: 100, y: 90 },
    steps: 10,
  })
  const matrix = () =>
    page.locator(".vue-flow__viewport").evaluate((el) => {
      const m = new DOMMatrix(getComputedStyle(el).transform)
      return { x: m.e, y: m.f, zoom: m.a }
    })
  const before = await matrix()
  await button(page, "Add Events").click()
  await expect(node(page, "draftevents")).toBeInViewport({ ratio: 0.99 })
  const after = await matrix()
  expect(after.x).toBeGreaterThan(before.x)
  expect(after.y).toBeCloseTo(before.y)
  expect(after.zoom).toBeCloseTo(before.zoom)
})

test("Escape closes the palette before the native toggle event arrives", async ({
  page,
}) => {
  await open(page, true)
  await disclosure(page).evaluate((summary) => {
    ;(summary as HTMLElement).click()
    summary.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Escape", bubbles: true }),
    )
  })
  await expect(disclosure(page)).toBeFocused()
  await expect(button(page, "Link connections")).toBeHidden()
})
