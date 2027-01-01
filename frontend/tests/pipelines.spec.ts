import { rmSync } from "node:fs"
import { join } from "node:path"
import { expect, test } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"
test.use({ storageState: { cookies: [], origins: [] } })
test("run and pause a SQLite to DuckDB pipeline", async ({ page }) => {
  const email = randomEmail(),
    password = randomPassword()
  const { id } = await createUser({ email, password })
  await logInUser(page, email, password)
  const headers = {
    Authorization:
      "Bearer " +
      (await page.evaluate(() => localStorage.getItem("access_token"))),
  }
  const root = process.env.VITE_API_URL + "/api/v1/connectors/"
  const dialog = page.getByRole("dialog")
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  try {
    for (const driver of ["sqlite", "duckdb"]) {
      const data = { name: driver, path: "transfer." + driver, driver }
      const res = await page.request.post(root, { headers, data })
      expect(res.ok()).toBeTruthy()
      const cid = (await res.json()).id
      const init = await page.request.post(root + cid + "/execute", {
        headers,
        data: { sql: "CREATE TABLE results (id INT)" },
      })
      expect(init.ok()).toBeTruthy()
    }
    let received = false
    page.on("websocket", (socket) => {
      if (socket.url().includes("/api/v1/live"))
        socket.on("framereceived", ({ payload }) => {
          if (String(payload).includes("pipelines")) received = true
        })
    })
    await page.goto("/pipelines")
    await expect.poll(() => received).toBe(true)
    const rootElement = page.locator("html")
    await page.setViewportSize({ width: 390, height: 500 })
    await button("New pipeline").click()
    await expect(rootElement).toHaveCSS("overflow-y", "hidden")
    await expect(dialog).toHaveCSS("overflow-y", "auto")
    await expect
      .poll(() => dialog.evaluate((el) => el.scrollHeight > el.clientHeight))
      .toBe(true)
    await page.keyboard.press("Escape")
    await expect(rootElement).not.toHaveCSS("overflow-y", "hidden")
    await page.setViewportSize({ width: 1280, height: 800 })
    await button("New pipeline").click()
    await dialog.getByLabel("Pipeline name").fill("Nightly")
    await dialog
      .getByLabel("Source connection")
      .selectOption({ label: "sqlite" })
    await dialog
      .getByLabel("Destination connection")
      .selectOption({ label: "duckdb" })
    await dialog.getByLabel("Read-only SQL").fill("SELECT 42 AS id")
    await dialog.getByLabel("Existing table").fill("results")
    await dialog.getByLabel("Schedule").selectOption({ label: "Hourly" })
    await button("Create pipeline").click()
    await expect(dialog).toBeHidden()
    await button("Nightly").click()
    await button("Review SQL").click()
    await expect(
      dialog.locator(".cm-line").filter({ hasText: "SELECT 42 AS id" }),
    ).toBeVisible()
    await page.keyboard.press("Escape")
    await expect(dialog).toBeHidden()
    await button("Run now").click()
    await dialog.getByRole("button", { name: "Run now", exact: true }).click()
    await expect(page.getByText("succeeded", { exact: true })).toBeVisible()
    await button("Canvas").click()
    const graph = page.getByRole("region", { name: "Pipeline canvas" })
    await expect(graph.getByRole("link", { name: "sqlite" })).toBeVisible()
    await expect(graph.getByRole("link", { name: "duckdb" })).toBeVisible()
    await button("Inspect Nightly").click()
    await expect(dialog.getByText("manual")).toBeVisible()
    await page.keyboard.press("Escape")
    await expect(dialog).toBeHidden()
    // A horizontal SVG path has zero layout height but a clickable stroke.
    const midpoint = await graph
      .locator(".vue-flow__edge-path")
      .first()
      .evaluate((el) => {
        const path = el as SVGPathElement
        const { x, y } = path
          .getPointAtLength(path.getTotalLength() / 2)
          .matrixTransform(path.getScreenCTM()!)
        return { x, y }
      })
    await page.mouse.click(midpoint.x, midpoint.y)
    await expect(dialog.getByText("Nightly")).toBeVisible()
    await page.keyboard.press("Escape")
    await button("List").click()
    await button("Enable schedule").click()
    await expect(dialog).toHaveAccessibleName("Enable schedule?")
    await expect(rootElement).toHaveCSS("overflow-y", "hidden")
    await expect(dialog).toContainText("Nightly")
    await expect(dialog).toContainText("every 60 minutes")
    await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused()
    await page.keyboard.press("Escape")
    await expect(dialog).toBeHidden()
    await expect(rootElement).not.toHaveCSS("overflow-y", "hidden")
    await button("Enable schedule").click()
    await dialog.getByRole("button", { name: "Cancel" }).click()
    await button("Enable schedule").click()
    await dialog.getByRole("button", { name: "Enable schedule" }).click()
    await button("Pause").click()
    await expect(button("Enable schedule")).toBeVisible()
    await button("Nightly").click()
    await button("History").click()
    await expect(dialog.getByText("manual")).toBeVisible()
    await dialog.getByRole("button", { name: "7d" }).click()
    await expect(dialog.getByText(/Last 7d · 1 run ·/)).toBeVisible()
    await expect(dialog.getByText("100%")).toBeVisible()
    await dialog.locator("summary").click()
    await expect(dialog.getByText("Phase · completed")).toBeVisible()
    await expect(dialog.getByText(/Run ID/)).toBeVisible()
    await page.keyboard.press("Escape")
    await button("Edit").click()
    await dialog.getByLabel("Pipeline name").fill("Morning")
    await button("Save changes").click()
    await button("Duplicate").click()
    await button("Create pipeline").click()
    await button("Morning (copy)").click()
    await button("Delete Morning (copy)").click()
    await dialog
      .getByRole("button", { name: "Delete pipeline", exact: true })
      .click()
    await button("Delete Morning").click()
    await dialog
      .getByRole("button", { name: "Delete pipeline", exact: true })
      .click()
    await expect(page.getByText("No pipelines yet")).toBeVisible()
  } finally {
    for (const driver of ["sqlite", "duckdb"])
      rmSync(join("../backend/connector-data", id, "transfer." + driver), {
        force: true,
      })
  }
})

test("incremental upserts advance, skip empty runs and replay on reset", async ({
  page,
}) => {
  const email = randomEmail(),
    password = randomPassword()
  const { id } = await createUser({ email, password })
  await logInUser(page, email, password)
  const headers = {
    Authorization:
      "Bearer " +
      (await page.evaluate(() => localStorage.getItem("access_token"))),
  }
  const root = process.env.VITE_API_URL + "/api/v1/connectors/"
  const dialog = page.getByRole("dialog")
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  async function sql(cid: string, sql: string) {
    const r = await page.request.post(root + cid + "/execute", {
      headers,
      data: { sql },
    })
    expect(r.ok()).toBeTruthy()
    return (await r.json()).rows
  }
  async function connect(driver: string, ddl: string) {
    const res = await page.request.post(root, {
      headers,
      data: { name: driver, path: "events." + driver, driver },
    })
    const cid = (await res.json()).id
    await sql(cid, ddl)
    return cid
  }
  try {
    const source = await connect(
      "sqlite",
      "CREATE TABLE events(seq INT, id INT, label TEXT)",
    )
    const dest = await connect(
      "duckdb",
      "CREATE TABLE latest(seq INT, id INT PRIMARY KEY, label TEXT)",
    )
    await sql(source, "INSERT INTO events VALUES(1, 17, 'old')")
    await page.goto("/pipelines")
    await button("New pipeline").click()
    await dialog.getByLabel("Pipeline name").fill("Sync")
    await dialog.getByLabel("Source connection").selectOption(source)
    await dialog.getByLabel("Read-only SQL").fill("SELECT * FROM events")
    await dialog.getByLabel("Destination connection").selectOption(dest)
    await dialog.getByLabel("Existing table").fill("latest")
    await dialog.getByLabel("Incremental reads").check()
    await dialog.getByLabel("Watermark column").fill("seq")
    await dialog.getByLabel("Upsert matching rows").check()
    await dialog.getByLabel("Upsert key").fill("id")
    await button("Create pipeline").click()
    await button("Run now").click()
    await dialog.getByRole("button", { name: "Run now", exact: true }).click()
    await page.locator("article h3 button").click()
    await expect(page.getByText("Watermark · seq · 1")).toBeVisible()
    await button("Run now").click()
    await dialog.getByRole("button", { name: "Run now", exact: true }).click()
    await expect(
      page.getByRole("article").getByText("0 rows", { exact: true }),
    ).toBeVisible()
    await sql(source, "INSERT INTO events VALUES (2, 17, 'new')")
    await button("Run now").click()
    await dialog.getByRole("button", { name: "Run now", exact: true }).click()
    await expect(page.getByText("Watermark · seq · 2")).toBeVisible()
    expect(await sql(dest, "SELECT * FROM latest")).toEqual([[2, 17, "new"]])
    await button("Reset watermark").click()
    await dialog
      .getByRole("button", { name: "Reset watermark", exact: true })
      .click()
    await expect(page.getByText("Watermark · seq · Start")).toBeVisible()
    await button("Run now").click()
    await dialog.getByRole("button", { name: "Run now", exact: true }).click()
    await expect(
      page.getByRole("article").getByText("2 rows", { exact: true }),
    ).toBeVisible()
    expect(await sql(dest, "SELECT * FROM latest")).toEqual([[2, 17, "new"]])
  } finally {
    for (const driver of ["sqlite", "duckdb"])
      rmSync(join("../backend/connector-data", id, "events." + driver), {
        force: true,
      })
  }
})

test("configure a paused Kafka pipeline and inspect its partition", async ({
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
  const root = process.env.VITE_API_URL + "/api/v1/connectors/"
  for (const data of [
    { name: "Events", driver: "kafka", endpoint: "broker:9092" },
    { name: "Warehouse", driver: "duckdb", path: "events.duckdb" },
  ]) {
    const response = await page.request.post(root, { headers, data })
    expect(response.ok()).toBeTruthy()
  }
  let probes = 0
  await page.route("**/pipelines/*/lag", (route) => {
    probes++
    return route.fulfill({
      json: {
        observed_at: new Date().toISOString(),
        state: "uninitialized",
        next_offset: null,
        earliest: "0",
        end: "9007199254740993",
        lag: null,
      },
    })
  })
  await page.route("**/kafka/topics", (route) =>
    route.fulfill({ json: [{ name: "orders", partitions: [0, 1] }] }),
  )
  await page.goto("/pipelines")
  const dialog = page.getByRole("dialog")
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await button("New pipeline").click()
  await dialog.getByLabel("Pipeline name").fill("Archive")
  await dialog.getByLabel("Source connection").selectOption({ label: "Events" })
  await expect(dialog.getByLabel("Read-only SQL")).toHaveCount(0)
  await expect(
    dialog.getByLabel("Destination connection").locator("option"),
  ).toHaveCount(2)
  await dialog
    .getByLabel("Destination connection")
    .selectOption({ label: "Warehouse" })
  await dialog.getByLabel("Topic").selectOption("orders")
  await dialog.getByLabel("Partition").selectOption("1")
  await dialog.getByLabel("Batch size").fill("35")
  await dialog.getByLabel("First run").selectOption("latest")
  await dialog.getByLabel("Existing table").fill("kafka_events")
  await button("Create pipeline").click()
  await page.locator("article h3 button").click()
  await expect(page.getByText(/orders · Partition 1 · Batch 35/)).toBeVisible()
  await expect(page.getByText("Next offset Latest")).toBeVisible()
  expect(probes).toBe(0)
  await button("Check lag").click()
  await expect(page.getByText("No checkpoint yet")).toBeVisible()
  await expect(page.getByText(/End 9007199254740993/)).toBeVisible()
  expect(probes).toBe(1)
  await expect(button("Review SQL")).toHaveCount(0)
  await button("Start stream").click()
  await dialog
    .getByRole("button", { name: "Start stream", exact: true })
    .click()
  await button("Pause").click()
  await expect(button("Start stream")).toBeVisible()
  await button("Edit").click()
  await expect(dialog.getByLabel("Partition")).toHaveValue("1")
  await expect(dialog.getByLabel("Batch size")).toHaveValue("35")
  await expect(dialog.getByLabel("First run")).toHaveValue("latest")
})

test("canvas separates parallel transfers and respects reduced motion", async ({
  page,
}) => {
  const email = randomEmail(),
    password = randomPassword()
  await createUser({ email, password })
  await logInUser(page, email, password)
  const job = {
    id: "first",
    name: "Ingest",
    status: "ready",
    source_id: "hidden",
    destination_id: "hidden",
    target: "archive",
  }
  await page.route("**/api/v1/pipelines/", (route) =>
    route.fulfill({
      json: [job, { ...job, id: "second", name: "Export", status: "failed" }],
    }),
  )
  await page.routeWebSocket("**/api/v1/live", (socket) =>
    socket.onMessage((message) => {
      if (message !== "next")
        socket.send(
          JSON.stringify({
            pipelines: [
              {
                id: job.id,
                status: "running",
                seconds: 4,
                phase: "reading source",
              },
            ],
          }),
        )
    }),
  )
  await page.goto("/pipelines")
  await page.getByRole("button", { name: "Canvas", exact: true }).click()
  const graph = page.getByRole("region", { name: "Pipeline canvas" })
  await expect(graph.getByText("Unavailable")).toHaveCount(2)
  await expect(graph.getByText("reading source · 4s")).toBeVisible()
  await expect(graph.getByText("Failed · Inspect run")).toBeVisible()
  const paths = graph.locator(".flowing .vue-flow__edge-path")
  await expect(paths).toHaveCount(2)
  await expect(paths.first()).not.toHaveCSS("animation-name", "none")
  await page.emulateMedia({ reducedMotion: "reduce" })
  await expect(paths.first()).toHaveCSS("animation-name", "none")
  await page.setViewportSize({ width: 390, height: 844 })
  await graph.getByRole("button", { name: "Reset layout" }).click()
  await expect(
    graph.getByRole("button", { name: "Inspect Export" }),
  ).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  )
})

test("Jev triage needs an explicit request and flags uncertain decisions", async ({
  page,
}) => {
  const email = randomEmail(),
    password = randomPassword()
  await createUser({ email, password })
  await logInUser(page, email, password)
  const job = {
    id: "archive",
    name: "Archive",
    status: "failed",
    source_id: "a",
    destination_id: "b",
    target: "records",
  }
  const run = {
    id: "attempt",
    trigger: "manual",
    status: "failed",
    phase: "writing destination",
    started_at: new Date().toISOString(),
    error: "Write failed",
    duration_ms: 100,
  }
  let calls = 0
  let checks = 0
  await page.route(
    "**/pipelines/archive/history/attempt/diagnostics",
    (route) =>
      route.fulfill({
        json:
          ++checks === 1
            ? {
                status: "missing",
                draft: 'CREATE TABLE "records" ("id" BIGINT);',
              }
            : { status: "matched" },
      }),
  )
  await page.route("**/api/v1/pipelines/", (route) =>
    route.fulfill({ json: [{ ...job, last_run: run.started_at }] }),
  )
  await page.route("**/pipelines/archive/history", (route) =>
    route.fulfill({
      json: [
        { ...run, jev_available: true },
        { ...run, id: "disabled", started_at: "2025-01-01T00:00:00Z" },
      ],
    }),
  )
  await page.route("**/pipelines/archive/history/attempt/triage", (route) => {
    calls++
    expect(route.request().method()).toBe("POST")
    expect(route.request().postData()).toBeNull()
    return route.fulfill({
      json: {
        evidence: {
          phase: "destination",
          duration: "under_1s",
          trigger: "manual",
          earlier_attempts: 4,
          earlier_failures: 2,
          same_phase_failures: 1,
        },
        confidence: 0.53,
        choice: "destination",
        review_required: true,
        model: "jev-latest",
        policy: "pipeline-triage-v1",
        assessed_at: new Date().toISOString(),
      },
    })
  })
  await page.goto("/pipelines")
  await page.locator("article h3 button").click()
  await page.getByRole("button", { name: "History", exact: true }).click()
  const dialog = page.getByRole("dialog")
  await dialog.locator("summary").nth(1).click()
  await expect(dialog.getByText("Run ID · disabled")).toBeVisible()
  await expect(dialog.getByText("Jev triage")).toBeHidden()
  await dialog.locator("summary").first().click()
  expect(checks).toBe(0)
  await dialog.getByRole("button", { name: "Check destination" }).click()
  await expect(dialog.getByText("Destination table missing")).toBeVisible()
  await expect(dialog.getByText("Assess with Jev")).toBeHidden()
  await dialog.getByText("Preview SQL").click()
  await expect(dialog.locator(".cm-content")).toContainText("CREATE TABLE")
  await expect(
    dialog.getByRole("link", { name: "Open destination" }),
  ).toHaveAttribute("href", "/connections/b")
  await dialog.getByRole("button", { name: "Recheck" }).click()
  await expect(dialog.getByText("Output names match")).toBeVisible()
  await expect(dialog.getByText(/Send TypeSafe/)).toBeVisible()
  expect(calls).toBe(0)
  await dialog.getByRole("button", { name: "Assess with Jev" }).click()
  await expect(dialog.getByText("Human review needed")).toBeVisible()
  await expect(dialog.getByText("53% confidence")).toBeVisible()
  await dialog.getByText("Evidence and decision").click()
  await expect(dialog.getByText(/2 of 4 earlier attempts/)).toBeVisible()
  expect(calls).toBe(1)
})
