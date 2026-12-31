import { expect, type Page, test } from "@playwright/test"
import { firstSuperuser, firstSuperuserPassword } from "./config.ts"
import { randomPassword } from "./utils/random.ts"

test.use({ storageState: { cookies: [], origins: [] } })

const fillForm = async (page: Page, email: string, password: string) => {
  await page.getByTestId("email-input").fill(email)
  await page.getByTestId("password-input").fill(password)
}

const verifyInput = async (page: Page, testId: string) => {
  const input = page.getByTestId(testId)
  await expect(input).toBeVisible()
  await expect(input).toHaveText("")
  await expect(input).toBeEditable()
}

test("Inputs are visible, empty and editable", async ({ page }) => {
  await page.goto("/login")

  await verifyInput(page, "email-input")
  await verifyInput(page, "password-input")
})

test("Log In button is visible", async ({ page }) => {
  await page.goto("/login")

  await expect(page.getByRole("button", { name: "Log In" })).toBeVisible()
})

test("Forgot Password link is visible", async ({ page }) => {
  await page.goto("/login")

  await expect(
    page.getByRole("link", { name: "Forgot your password?" }),
  ).toBeVisible()
})

test("Log in with valid email and password ", async ({ page }) => {
  await page.goto("/login")

  await fillForm(page, firstSuperuser, firstSuperuserPassword)
  await page.getByRole("button", { name: "Log In" }).click()

  await page.waitForURL("/")

  await expect(
    page.getByRole("heading", { name: "Dashboard", level: 1 }),
  ).toBeVisible()
})

test("Log in with invalid email", async ({ page }) => {
  await page.goto("/login")

  await fillForm(page, "invalidemail", firstSuperuserPassword)
  await page.getByRole("button", { name: "Log In" }).click()

  await expect(page.getByText("Invalid email address")).toBeVisible()
})

test("Log in with invalid password", async ({ page }) => {
  const password = randomPassword()

  await page.goto("/login")
  await fillForm(page, firstSuperuser, password)
  await page.getByRole("button", { name: "Log In" }).click()

  await expect(page.getByText("Incorrect email or password")).toBeVisible()
})

test("Successful log out", async ({ page }) => {
  await page.goto("/login")

  await fillForm(page, firstSuperuser, firstSuperuserPassword)
  await page.getByRole("button", { name: "Log In" }).click()

  await page.waitForURL("/")

  await expect(
    page.getByRole("heading", { name: "Dashboard", level: 1 }),
  ).toBeVisible()

  await page.getByTestId("user-menu").click()
  await page.getByRole("menuitem", { name: "Log out" }).click()
  await page.waitForURL("/login")
})

test("Logged-out user cannot access protected routes", async ({ page }) => {
  await page.goto("/login")

  await fillForm(page, firstSuperuser, firstSuperuserPassword)
  await page.getByRole("button", { name: "Log In" }).click()

  await page.waitForURL("/")

  await expect(
    page.getByRole("heading", { name: "Dashboard", level: 1 }),
  ).toBeVisible()

  await page.getByTestId("user-menu").click()
  await page.getByRole("menuitem", { name: "Log out" }).click()
  await page.waitForURL("/login")

  await page.goto("/settings")
  await page.waitForURL("/login")
})

test("Redirects to /login when token is wrong", async ({ page }) => {
  await page.goto("/login")
  await expect(page.getByTestId("email-input")).toBeVisible()
  await page.evaluate(() => {
    localStorage.setItem("access_token", "invalid_token")
  })
  await page.goto("/settings")
  await page.waitForURL("/login")
  await expect(page).toHaveURL("/login")
})

test("A stale session returns to login and can sign in again", async ({
  page,
}) => {
  await page.goto("/login")
  await expect(page.getByTestId("email-input")).toBeVisible()
  await page.evaluate(() => localStorage.setItem("access_token", "stale-token"))
  await page.goto("/connections")
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByTestId("email-input")).toBeVisible()
  expect(
    await page.evaluate(() => localStorage.getItem("access_token")),
  ).toBeNull()
  await fillForm(page, firstSuperuser, firstSuperuserPassword)
  await page.getByRole("button", { name: "Log In" }).click()
  await expect(page).toHaveURL(/\/$/)
  const response = page.waitForResponse((r) =>
    r.url().includes("/api/v1/connectors/"),
  )
  await page.goto("/connections")
  expect((await response).status()).toBe(200)
})

test("closed registration hides sign up and keeps login available", async ({
  page,
}) => {
  await page.route("**/utils/public-signup/", (route) =>
    route.fulfill({ json: false }),
  )
  await page.goto("/signup")
  await expect(page.getByText("Public registration is disabled.")).toBeVisible()
  await expect(page.locator("form")).toHaveCount(0)
  await page.getByRole("link", { name: "Log in" }).click()
  await expect(page.getByTestId("email-input")).toBeVisible()
  await expect(page.getByRole("link", { name: "Sign up" })).toHaveCount(0)
})

test("Login explains an ingress rate limit", async ({ page }) => {
  await page.route("**/api/v1/login/access-token", (route) =>
    route.fulfill({ status: 429, body: "Too Many Requests" }),
  )
  await page.goto("/login")
  await fillForm(page, firstSuperuser, randomPassword())
  await page.getByRole("button", { name: "Log In" }).click()
  await expect(
    page.getByText("Too many sign-in attempts. Try again in a minute."),
  ).toBeVisible()
  await expect(page).toHaveURL(/\/login$/)
})
