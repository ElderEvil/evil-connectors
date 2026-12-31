import { reactive, type InjectionKey } from "vue"
import type { QueryResult, StatementResult } from "@/client"

function queryTab(id: number, input = "", name?: string) {
  // Match CodeMirror offsets even for saved SQL with Windows line endings.
  const sql = input.replace(/\r\n?/g, "\n")
  return {
    id,
    name: name || `Query ${id}`,
    sql,
    saved: name ? sql : "",
    selection: { anchor: 0, head: 0 },
    writeMode: false,
    running: false,
    result: null as QueryResult | null,
    statement: null as StatementResult | null,
    error: "",
  }
}
export function createTabs() {
  const first = queryTab(1)
  let next = 2
  const book = reactive({ tabs: [first], current: first })
  function open(sql = "", name?: string) {
    const tab = queryTab(next++, sql, name)
    book.tabs.push(tab)
    book.current = tab
  }
  function close() {
    const tab = book.current
    if (
      tab.running ||
      (tab.sql !== tab.saved &&
        !window.confirm(`Discard unsaved changes to “${tab.name}”?`))
    )
      return
    const index = book.tabs.indexOf(tab)
    book.tabs.splice(index, 1)
    if (!book.tabs.length) open()
    else book.current = book.tabs[Math.min(index, book.tabs.length - 1)]!
  }
  return { book, open, close }
}
export type SqlSessions = Map<string, ReturnType<typeof createTabs>>
export const sqlSessions: InjectionKey<SqlSessions> = Symbol("SQL tabs")
export function isRunning(sessions: SqlSessions) {
  return [...sessions.values()].some(({ book }) =>
    book.tabs.some((tab) => tab.running),
  )
}

// Only split an uncomplicated script. The server still validates every request.
export function runTarget({
  sql,
  selection: { anchor, head },
}: ReturnType<typeof queryTab>) {
  const selection = anchor !== head
  if (selection)
    return {
      label: "Selection",
      text: sql.slice(Math.min(head, anchor), Math.max(head, anchor)).trim(),
    }
  if (!sql.trim().replace(/;$/, "").includes(";"))
    return { label: "Entire query", text: sql.trim() }
  if (
    /['"`$#\\[\]]|--|\/\*|\*\/|\b(begin|declare|do|end|delimiter|trigger|procedure|function|loop|atomic|compound)\b/i.test(
      sql,
    )
  )
    return { label: "Select one statement to run", text: "" }
  // After a final delimiter the cursor still belongs to the last statement.
  const cursor =
    head && sql[head - 1] === ";" && !sql.slice(head).trim() ? head - 1 : head
  const start = sql.slice(0, cursor).lastIndexOf(";") + 1
  const end = sql.indexOf(";", cursor)
  const text = sql.slice(start, end < 0 ? undefined : end).trim()
  if (!text) return { label: "Select one statement to run", text: "" }
  const line = sql
    .slice(0, start + sql.slice(start).search(/\S/))
    .split("\n").length
  return { label: `Statement at line ${line}`, text }
}
