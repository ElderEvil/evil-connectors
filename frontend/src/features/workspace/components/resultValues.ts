export function text(value: unknown): string {
  if (value == null) return "NULL"
  return typeof value === "string" ? value : JSON.stringify(value)
}

export function display(value: unknown) {
  if (value === "" || value === "NULL") return JSON.stringify(value)
  return text(value)
}

export function unsafe(value: unknown): boolean {
  if (typeof value === "number")
    return Number.isInteger(value) && !Number.isSafeInteger(value)
  return (
    !!value && typeof value === "object" && Object.values(value).some(unsafe)
  )
}

export function expanded(value: unknown) {
  if (value && typeof value === "object") return JSON.stringify(value, null, 2)
  if (typeof value === "string" && /^\s*[[{]/.test(value)) {
    try {
      // Validate the syntax, then indent the original tokens. Re-serializing
      // the parsed object would round decimals and discard repeated keys.
      JSON.parse(value)
      let depth = 0
      const newline = () => "\n" + "  ".repeat(Math.min(depth, 64))
      return value.replace(/"(?:[^"\\]|\\.)*"|\s+|[{}[\],:]/g, (token) => {
        if (token.startsWith('"')) return token
        if (token === ":") return ": "
        if (token === ",") return "," + newline()
        if (token === "{" || token === "[") {
          depth++
          return token + newline()
        }
        if (token === "}" || token === "]") {
          depth--
          return newline() + token
        }
        return ""
      })
    } catch {
      /* A string that starts with a brace need not be JSON. */
    }
  }
  return display(value)
}

const collator = new Intl.Collator(undefined, {
  numeric: true,
  sensitivity: "base",
})
const decimal = /^([+-]?)(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/

// Decimal strings from database drivers may have more digits than Number.
function numericKey(value: string) {
  const match = decimal.exec(value)
  if (!match) return
  const digits = match[2] + (match[3] ?? "")
  const first = digits.search(/[1-9]/)
  return {
    sign: first < 0 ? 0 : match[1] === "-" ? -1 : 1,
    magnitude: match[2].length - first + Number(match[4] ?? 0),
    digits: digits.slice(first).replace(/0+$/, ""),
  }
}

export function sortRows(rows: unknown[][], column: number, direction: 1 | -1) {
  const entries = rows.map((row) => {
    const value = row[column]
    const raw = text(value)
    return {
      row,
      missing: value == null,
      raw,
      number: numericKey(raw),
      date: /^\d{4}-\d\d-\d\d(?:[T ].*)?$/.test(raw) ? Date.parse(raw) : NaN,
    }
  })
  // Pick one ordering for the entire column, including mixed-type results.
  const numeric = entries.every((e) => e.missing || e.number)
  const dates = entries.every((e) => e.missing || Number.isFinite(e.date))
  return entries
    .sort((a, b) => {
      if (a.missing || b.missing) return Number(a.missing) - Number(b.missing)
      if (numeric && a.number && b.number) {
        const x = a.number,
          y = b.number
        return (
          direction *
          (x.sign - y.sign ||
            x.sign *
              (x.magnitude - y.magnitude ||
                (x.digits === y.digits ? 0 : x.digits < y.digits ? -1 : 1)))
        )
      }
      return (
        direction * (dates ? a.date - b.date : collator.compare(a.raw, b.raw))
      )
    })
    .map((e) => e.row)
}

function field(value: unknown, delimiter: string) {
  if (value == null) return ""
  let raw = text(value)
  if (
    typeof value === "string" &&
    !decimal.test(raw) &&
    /^(?:[\t\r\n]|\s*[=+@\-＝＋＠－])/.test(raw)
  )
    raw = "'" + raw
  if (
    (delimiter === "," && typeof value === "string") ||
    raw.includes(delimiter) ||
    /["\r\n]/.test(raw)
  )
    return '"' + raw.replaceAll('"', '""') + '"'
  return raw
}

export function delimited(rows: unknown[][], delimiter: "," | "\t") {
  return rows
    .map((row) => row.map((v) => field(v, delimiter)).join(delimiter))
    .join("\r\n")
}

export function download(
  columns: string[],
  rows: unknown[][],
  format: "csv" | "json",
  partial: boolean,
  filtered: boolean,
) {
  const json = format === "json"
  const data = json
    ? JSON.stringify({ columns, rows }, null, 2)
    : "\uFEFF" + delimited([columns, ...rows], ",")
  const blob = new Blob([data], {
    type: json ? "application/json" : "text/csv;charset=utf-8",
  })
  const a = document.createElement("a")
  a.href = URL.createObjectURL(blob)
  a.download =
    "results" +
    (partial ? "-loaded" : "") +
    (filtered ? "-filtered" : "") +
    "." +
    format
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
