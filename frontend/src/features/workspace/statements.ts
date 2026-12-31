// Match the quoting and comment rules in adapters/sql.py. Refuse scripts
// outside this subset instead of guessing which text to send to the server.
type Statement = { from: number; first: number; last: number; end: number }
function scan(sql: string) {
  const spans: Statement[] = []
  let from = 0,
    first = -1,
    last = 0,
    cases = 0
  const word = /[\p{L}\d_]+/uy
  for (let i = 0; i <= sql.length;) {
    if (i === sql.length || sql[i] === ";") {
      if (cases) return
      if (first >= 0) spans.push({ from, first, last, end: i })
      first = -1
      from = ++i
      continue
    }
    if (/\s/.test(sql[i]!)) {
      i++
      continue
    }
    if (sql.startsWith("--", i)) {
      const newline = sql.indexOf("\n", i + 2)
      i = newline < 0 ? sql.length : newline + 1
      continue
    }
    if (sql.startsWith("/*", i)) {
      const end = sql.indexOf("*/", i + 2)
      if (
        end < 0 ||
        sql.slice(i + 2, end).includes("/*") ||
        /^M?!/i.test(sql.slice(i + 2, i + 4))
      )
        return
      i = end + 2
      continue
    }
    if (first < 0) first = i
    const ch = sql[i]!
    if (ch === "'" || ch === '"') {
      i++
      for (;;) {
        if (i >= sql.length || sql[i] === "\\") return
        if (sql[i++] === ch) {
          if (sql[i] !== ch) break
          i++
        }
      }
    } else if (ch === "`" || ch === "[") {
      // The server does not skip these identifiers. Allow only simple names.
      const end = sql.indexOf(ch === "[" ? "]" : ch, i + 1)
      if (end < 0 || !/^[\p{L}\d_ ]+$/u.test(sql.slice(i + 1, end))) return
      i = end + 1
    } else {
      if ("$#\\]".includes(ch) || sql.startsWith("*/", i)) return
      word.lastIndex = i
      const token = word.exec(sql)?.[0]
      const keyword = token?.toLowerCase()
      if (keyword === "case") cases++
      if (keyword === "end") {
        if (!cases) return
        cases--
      }
      if (
        keyword &&
        /^(begin|declare|do|delimiter|trigger|procedure|function|loop|atomic|compound)$/.test(
          keyword,
        )
      )
        return
      i += token?.length ?? 1
    }
    last = i
  }
  return spans
}
export function runTarget({
  sql,
  selection: { anchor, head },
}: {
  sql: string
  selection: { anchor: number; head: number }
}) {
  if (anchor !== head)
    return {
      label: "Selection",
      text: sql.slice(Math.min(anchor, head), Math.max(anchor, head)).trim(),
    }
  // A single trailing delimiter leaves no statement boundary to choose.
  const trimmed = sql.trim()
  if (!trimmed.slice(0, -1).includes(";"))
    return { label: "Entire query", text: trimmed }

  const refuse = { label: "Select one statement to run", text: "" }
  const spans = scan(sql)
  if (!spans?.length) return refuse
  if (
    spans.length === 1 &&
    spans[0]!.from === 0 &&
    !sql.slice(spans[0]!.end + 1).includes(";")
  )
    return { label: "Entire query", text: trimmed }
  for (const { from, first, last, end } of spans) {
    const inside = head >= first && head <= last
    const beforeDelimiter =
      head >= last && head <= end && /^[ \t]*$/.test(sql.slice(last, head))
    // Check the preceding span first, even when the next token starts at head.
    const afterDelimiter =
      head > end && /^[ \t]*$/.test(sql.slice(end + 1, head))
    if (inside || beforeDelimiter || afterDelimiter) {
      const line = sql.slice(0, first).split("\n").length
      return {
        label: `Statement at line ${line}`,
        text: sql.slice(from, end).trim(),
      }
    }
  }
  return refuse
}
