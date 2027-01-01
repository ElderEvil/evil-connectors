import { markRaw, reactive, type InjectionKey } from "vue"
import type { QueryResult, StatementResult } from "@/client"

function queryTab(id: number, input = "", name?: string) {
  // Match CodeMirror offsets even for saved SQL with Windows line endings.
  const sql = input.replace(/\r\n?/g, "\n")
  return {
    id,
    name: name || `Query ${id}`,
    sql,
    saved: name ? sql : "",
    undo: markRaw<{ state?: unknown }>({}),
    filter: "",
    sort: undefined as { column: number; direction: 1 | -1 } | undefined,
    selection: { anchor: 0, head: 0 },
    writeMode: false,
    running: false,
    resultSql: "",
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

export function hasDrafts(sessions: SqlSessions) {
  return [...sessions.values()].some(({ book }) =>
    book.tabs.some((tab) => tab.sql.trim() && tab.sql !== tab.saved),
  )
}
