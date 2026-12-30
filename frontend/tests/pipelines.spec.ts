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
    page.on("dialog", (d) => d.accept())
    await button("Review SQL").click()
    await expect(dialog.getByText("SELECT 42 AS id")).toBeVisible()
    await page.keyboard.press("Escape")
    await expect(dialog).toBeHidden()
    await button("Run now").click()
    await expect(page.getByText("succeeded", { exact: true })).toBeVisible()
    await button("Enable schedule").click()
    await button("Pause").click()
    await expect(button("Enable schedule")).toBeVisible()
    await button("History").click()
    await expect(dialog.getByText("manual")).toBeVisible()
    await page.keyboard.press("Escape")
    await button("Edit").click()
    await dialog.getByLabel("Pipeline name").fill("Morning")
    await button("Save changes").click()
    await button("Duplicate").click()
    await button("Create pipeline").click()
    await button("Delete Morning (copy)").click()
    await button("Delete Morning").click()
    await expect(page.getByText("No pipelines yet")).toBeVisible()
  } finally {
    for (const driver of ["sqlite", "duckdb"])
      rmSync(join("../backend/connector-data", id, "transfer." + driver), {
        force: true,
      })
  }
})
