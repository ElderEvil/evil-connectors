import { computed, ref, watch } from "vue"
import { useQueries, useQueryClient } from "@tanstack/vue-query"
import type { CatalogTablesPublic } from "@/client"
import { catalogColumns, type useCatalog } from "./queries"
import type { Completion } from "@codemirror/autocomplete"

export function useSqlSuggestions(props: {
  catalog?: ReturnType<typeof useCatalog>
  connection?: string
  modelValue: string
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
  const index = computed(
    () =>
      new Map(
        tables.value.map((t) => [
          t.schema_name + "." + t.name.toLowerCase(),
          t,
        ]),
      ),
  )
  const references = computed(() => {
    const found = new Set<(typeof tables.value)[number]>()
    const text = script.value.replace(
      /--[^\n]*|\/\*[\s\S]*?\*\/|'(?:''|[^'])*'/g,
      " ",
    )
    for (const match of text.matchAll(
      /\b(?:from|join|into|update)\s+(?:["`]?([\p{L}\d_$]+)["`]?\.)?["`]?([\p{L}\d_$]+)["`]?/giu,
    )) {
      const schema = match[1] ?? props.catalog?.selectedSchema.value
      const table = index.value.get(schema + "." + match[2]!.toLowerCase())
      if (table) found.add(table)
      if (found.size === 8) break
    }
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
  return computed<Completion[]>(() => [
    ...(props.catalog?.schemas.value ?? []).map((label) => ({
      label,
      type: "namespace",
      detail: "schema",
    })),
    ...tables.value.map((t) => ({
      label: t.name,
      type: "class",
      detail: t.schema_name,
    })),
    ...columns.value.flatMap(
      ({ data }) =>
        data?.columns.map((c) => ({
          label: c.name,
          type: "property",
          detail: data.table_name,
          boost: 5,
        })) ?? [],
    ),
  ])
}
