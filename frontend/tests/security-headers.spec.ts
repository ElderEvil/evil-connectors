import { expect, test } from "@playwright/test"

test("the built app loads every page without CSP violations", async ({
  page,
}) => {
  test.skip(
    !process.env.PLAYWRIGHT_BASE_URL,
    "Requires the backend serving the built frontend",
  )
  const violations: string[] = []
  page.on("console", (message) => {
    if (message.text().startsWith("CSP:")) violations.push(message.text())
  })
  await page.addInitScript(() => {
    window.addEventListener("securitypolicyviolation", (event) => {
      console.error(
        "CSP:",
        location.pathname,
        event.effectiveDirective,
        event.blockedURI,
      )
    })
  })
  async function visit(path: string) {
    const response = await page.goto(path)
    expect(response?.headers()["content-security-policy"]).toContain(
      "frame-ancestors 'none'",
    )
    await expect(page.locator("#app")).not.toBeEmpty()
    await expect(page).toHaveURL(path)
    expect(violations).toEqual([])
  }
  await visit("/")
  const token = await page.evaluate(() => {
    const token = localStorage.getItem("access_token")
    localStorage.removeItem("access_token")
    return token
  })
  for (const path of [
    "/login",
    "/signup",
    "/recover-password",
    "/reset-password?token=example",
    "/missing-page",
  ])
    await visit(path)
  await page.evaluate(
    (value) => localStorage.setItem("access_token", value!),
    token,
  )
  const id = "00000000-0000-4000-8000-000000000045"
  const connection = { id, driver: "sqlite", name: "Test", can_write: true }
  await page.route("**/api/v1/connectors/**", (route) => {
    const url = route.request().url()
    return route.fulfill({
      json: url.includes("/catalog/")
        ? { schemas: ["main"], tables: [] }
        : url.includes(id)
          ? connection
          : { data: [connection], count: 1 },
    })
  })
  await page.route("**/api/v1/dashboard/connections/**", (route) =>
    route.fulfill({ status: 204 }),
  )
  for (const path of ["/", "/connections", "/queries", "/joins", "/styleguide"])
    await visit(path)
  await visit("/connections/" + id)
  await page.getByRole("tab", { name: "SQL console" }).click()
  await expect(page.locator(".cm-content").first()).toBeVisible()
  expect(
    await page
      .locator("style[nonce]")
      .first()
      .evaluate((el) => el.nonce),
  ).toBeTruthy()
  const job = {
    id: "daily",
    name: "Daily",
    source_id: id,
    destination_id: id,
    target: "stats",
    status: "ready",
    interval_minutes: null,
  }
  await page.route("**/api/v1/pipelines/", (route) =>
    route.fulfill({ json: [job] }),
  )
  await page.route("**/pipelines/daily/sql", (route) =>
    route.fulfill({ json: "SELECT 1" }),
  )
  await visit("/pipelines")
  const row = page.getByRole("article", { name: job.name })
  await row.getByRole("button", { name: job.name }).click()
  await row.getByRole("button", { name: "Review SQL" }).click()
  await expect(page.getByRole("dialog").locator(".tok-keyword")).toHaveText(
    "SELECT",
  )
  await page.keyboard.press("Escape")
  await page.getByRole("button", { name: "New pipeline" }).click()
  await expect(page.getByRole("dialog").locator(".cm-content")).toBeVisible()
  await page.keyboard.press("Escape")
  await page.getByRole("button", { name: "Canvas" }).click()
  await expect(page.locator(".vue-flow")).toBeVisible()
  await visit("/admin")
  await page.getByRole("button", { name: "Add User" }).click()
  await expect(page.getByRole("dialog")).toBeVisible()
  await page.keyboard.press("Escape")
  await visit("/settings")
  const menu = page.getByTestId("theme-button")
  for (const id of ["blood", "hemo", "hetzner", "catppuccin"]) {
    await menu.click()
    await page.getByTestId("palette-" + id).click()
    await expect(page.locator("html")).toHaveAttribute("data-theme", id)
    for (const mode of ["light", "dark"]) {
      await menu.click()
      await page.getByTestId(mode + "-mode").click()
      await expect(page.locator("html")).toHaveClass(new RegExp(mode))
    }
  }
  await page.reload()
  await expect(page.locator("html")).toHaveAttribute("data-theme", "catppuccin")
  await expect(menu).toBeVisible()
  expect(violations).toEqual([])
})
