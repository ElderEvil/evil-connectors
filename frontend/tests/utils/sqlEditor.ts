import { expect, type Page } from "@playwright/test"

export function sqlEditor(page: Page) {
  return page.getByRole("textbox", { name: "SQL editor", exact: true })
}

// CodeMirror renders a div per line and a placeholder for an empty document.
export async function expectSql(page: Page, text: string) {
  const editor = sqlEditor(page)
  await expect(editor).toBeVisible()
  if (!text) return expect(editor.locator(".cm-placeholder")).toBeVisible()
  await expect
    .poll(async () =>
      (await editor.locator(".cm-line").allTextContents()).join("\n"),
    )
    .toBe(text)
}
