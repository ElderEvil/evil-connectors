import {
  MariaSQL,
  MySQL,
  PostgreSQL,
  SQLite,
  StandardSQL,
  SQLDialect,
} from "@codemirror/lang-sql"

// CodeMirror has no built-in DuckDB or ClickHouse dialect. Extend its SQL
// lexer for common source-specific syntax. Execution stays server-validated.
const duckdb = SQLDialect.define({
  doubleDollarQuotedStrings: true,
  builtin:
    "qualify pivot unpivot asof exclude replace summarize sample read_csv read_json read_parquet unnest",
  caseInsensitiveIdentifiers: true,
})
const dialects: Record<string, SQLDialect> = {
  postgres: PostgreSQL,
  sqlite: SQLite,
  turso: SQLite,
  mysql: MySQL,
  mariadb: MariaSQL,
  duckdb,
  s3: duckdb,
  clickhouse: SQLDialect.define({
    identifierQuotes: '"`',
    hashComments: true,
    backslashEscapes: true,
    builtin:
      "prewhere final format settings sample arrayjoin mergetree todate today countif sumif",
  }),
}
export function dialectFor(driver?: string | null) {
  return dialects[driver ?? ""] ?? StandardSQL
}
