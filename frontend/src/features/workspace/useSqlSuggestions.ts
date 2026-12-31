import { computed, ref, watch } from "vue"
import { useQueries, useQueryClient } from "@tanstack/vue-query"
import type { CatalogTable, CatalogTablesPublic } from "@/client"
import { catalogColumns, type useCatalog } from "./queries"
import type { Completion, CompletionContext } from "@codemirror/autocomplete"
import {
  keywordCompletionSource,
  schemaCompletionSource,
  type SQLNamespace,
} from "@codemirror/lang-sql"
import { syntaxTree } from "@codemirror/language"
import { dialectFor } from "./dialects"

export function useSqlSuggestions(props: {
  catalog?: ReturnType<typeof useCatalog>
  connection?: string
  modelValue: string
  driver?: string | null
}) {
  const cache = useQueryClient()
  const script = ref("")
  watch(
    () => props.modelValue,
    (sql, _, cleanup) => {
      if (!props.catalog) return
      const timer = setTimeout(() => {
        script.value = sql
      }, 250)
      cleanup(() => clearTimeout(timer))
    },
    { immediate: true },
  )

  const tables = computed(() => {
    const catalog = props.catalog
    if (!catalog) return []
    return catalog.schemas.value.flatMap((schema) =>
      schema === catalog.selectedSchema.value
        ? catalog.tables.value
        : (cache.getQueryData<CatalogTablesPublic>([
            "catalog-tables",
            props.connection,
            schema,
          ])?.tables ?? []),
    )
  })
  const dialect = computed(() => dialectFor(props.driver))
  const index = computed(
    () =>
      new Map(
        tables.value.map((t) => [JSON.stringify([t.schema_name, t.name]), t]),
      ),
  )
  const references = computed(() => {
    const found = new Set<CatalogTable>()
    const text = script.value
    const unquote = (name: string) =>
      /^["`]/.test(name)
        ? name.slice(1, -1).replaceAll(name[0]!.repeat(2), name[0]!)
        : props.driver === "postgres"
          ? name.toLowerCase()
          : name
    dialect.value.language.parser.parse(text).iterate({
      enter({ node }) {
        if (
          found.size >= 8 ||
          node.name !== "Keyword" ||
          !/^(from|join|into|update)$/i.test(text.slice(node.from, node.to))
        )
          return
        const identifier = node.nextSibling
        if (!identifier || !identifier.name.endsWith("Identifier")) return
        const parts = text
          .slice(identifier.from, identifier.to)
          .match(/"(?:[^"]|"")*"|`(?:[^`]|``)*`|[\p{L}\d_$]+/gu)
          ?.map(unquote)
        if (!parts?.length || parts.length > 2) return
        const schema =
          parts.length === 2 ? parts[0] : props.catalog?.selectedSchema.value
        const table = index.value.get(JSON.stringify([schema, parts.at(-1)]))
        if (table) found.add(table)
      },
    })
    return [...found]
  })
  const columns = useQueries({
    queries: computed(() =>
      references.value.map((t) => ({
        ...catalogColumns(props.connection!, t.schema_name, t.name),
        retry: false,
        staleTime: 60000,
      })),
    ),
  })

  const sources = computed(() => {
    const driver = dialect.value
    const quote =
      props.driver === "mysql" || props.driver === "mariadb" ? "`" : '"'
    const reserved = new Set<string>()
    const keywords = keywordCompletionSource(driver, true, (label, type) => {
      if (type === "keyword") reserved.add(label)
      return { label, type, boost: -1 }
    })
    function option(label: string, type: string, detail: string): Completion {
      const bare =
        /^[a-z_][a-z0-9_]*$/i.test(label) &&
        !reserved.has(label.toUpperCase()) &&
        !(props.driver === "postgres" && /[A-Z]/.test(label))
      const quoted = quote + label.replaceAll(quote, quote + quote) + quote
      return {
        // CodeMirror uses the label itself inside an existing quote pair.
        label: label.includes(quote) ? quoted : label,
        type,
        detail,
        apply: bare ? label : quoted,
      }
    }
    const schema: Record<
      string,
      { self: Completion; children: Record<string, SQLNamespace> }
    > = Object.create(null)
    const key = (s: string) => s.replaceAll(".", "\\.")
    for (const name of props.catalog?.schemas.value ?? []) {
      schema[key(name)] = {
        self: option(name, "namespace", "schema"),
        children: Object.create(null),
      }
    }
    const fields = columns.value.map(
      ({ data }) =>
        data?.columns.map((c) => option(c.name, "property", data.table_name)) ??
        [],
    )
    for (const t of tables.value) {
      const group = schema[key(t.schema_name)]
      if (group)
        group.children[key(t.name)] = {
          self: option(t.name, "class", t.schema_name),
          children: fields[references.value.indexOf(t)] ?? [],
        }
    }
    const names = schemaCompletionSource({
      dialect: driver,
      schema,
      defaultSchema: props.catalog?.selectedSchema.value,
    })
    const unqualified = schemaCompletionSource({
      dialect: driver,
      schema: fields.flat(),
    })
    return { names, keywords, unqualified }
  })
  const qualified = (ctx: CompletionContext) =>
    syntaxTree(ctx.state).resolveInner(ctx.pos, -1).parent?.name ===
    "CompositeIdentifier"
  return [
    (ctx: CompletionContext) =>
      qualified(ctx) ? null : sources.value.keywords(ctx),
    (ctx: CompletionContext) => sources.value.names(ctx),
    (ctx: CompletionContext) =>
      qualified(ctx) ? null : sources.value.unqualified(ctx),
  ]
}
