import { expect, test } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"

test.use({ storageState: { cookies: [], origins: [] } })

test("issue a personal MCP token, show it once and revoke it", async ({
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
  const response = await page.request.post(root, {
    headers,
    data: { name: "Orders", driver: "sqlite", path: "store.sqlite" },
  })
  expect(response.ok()).toBeTruthy()
  const { id } = await response.json()
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  const tab = page.getByRole("tab", { name: "MCP tokens" })
  try {
    await page.goto("/settings")
    await tab.click()
    await button("New token").click()
    await page.getByLabel("Token name").fill("Hermes")
    await expect(button("Create token")).toBeDisabled()
    await page.getByRole("checkbox", { name: /Orders/ }).check()
    await expect(page.getByLabel("Explore schemas")).toBeChecked()
    await expect(page.getByLabel("Run read-only SQL")).not.toBeChecked()
    await page.getByLabel("Run read-only SQL").check()
    await button("Create token").click()
    await expect(page.getByRole("dialog").locator("code")).toHaveText(/^ecp_/)
    await button("Done").click()
    await page.reload()
    await tab.click()
    await expect(page.getByText("Hermes")).toBeVisible()
    await expect(page.getByText(/^ecp_/)).toHaveCount(0)
    await button("Revoke").click()
    await button("Confirm revocation").click()
    await expect(page.getByText("No personal tokens yet.")).toBeVisible()
  } finally {
    await page.request.delete(root + id, { headers })
  }
})
