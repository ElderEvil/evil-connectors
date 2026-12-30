import { rmSync } from "node:fs"
import { join } from "node:path"
import { expect, test } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"
test.use({ storageState: { cookies: [], origins: [] } })
test("join two private sources", async ({ page }) => {
  const email = randomEmail(),
    password = randomPassword()
  const { id } = await createUser({ email, password })
  await logInUser(page, email, password)
  const dialog = page.getByRole("dialog")
  try {
    for (const name of ["North", "South"]) {
      await page.goto("/connections")
      await page.getByRole("button", { name: "New connection" }).click()
      await dialog.locator("#connection-name").fill(name)
      await dialog.locator("#connection-driver").selectOption("sqlite")
      await dialog.locator("#connection-path").fill(name + ".sqlite")
      await dialog.getByRole("button", { name: "Test connection" }).click()
      await expect(dialog.getByText("Connection successful")).toBeVisible()
      await dialog.getByRole("button", { name: "Create connection" }).click()
      await expect(dialog).toBeHidden()
    }
    await page.goto("/joins")
    await page.getByRole("combobox").first().selectOption({ label: "North" })
    await page.getByRole("combobox").last().selectOption({ label: "South" })
    await page.getByRole("button", { name: "Run join" }).click()
    await expect(page.getByRole("cell", { name: "Ada" })).toBeVisible()
    await expect(page.getByRole("cell", { name: "42" })).toBeVisible()
  } finally {
    for (const name of ["North", "South"])
      rmSync(join("../backend/connector-data", id, name + ".sqlite"), {
        force: true,
      })
  }
})
