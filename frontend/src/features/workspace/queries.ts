import { useQuery, useQueryClient } from "@tanstack/vue-query"
import { computed, ref, watch } from "vue"
import { type CatalogTable, ConnectorsService } from "@/client"

export function catalogColumns(
  connector_id: string,
  schema: string,
  table: string,
) {
  return {
    queryKey: ["catalog-columns", connector_id, schema, table],
    queryFn: async () =>
      (
        await ConnectorsService.readCatalogColumns({
          path: { connector_id, schema, table },
        })
      ).data,
  }
}

export function useCatalog(
  connectorId: string,
  enabled: () => boolean,
  initialSchema?: string,
  leaveRows = () => true,
) {
  const queryClient = useQueryClient()
  const selectedSchema = ref(initialSchema || "public")
  const selectedTable = ref<{ schema: string; table: CatalogTable } | null>(
    null,
  )
  const tableSearch = ref("")
  const offset = ref(0)
  const limit = 100
  const activeTab = ref("data")

  const schemasQuery = useQuery({
    enabled: computed(enabled),
    queryKey: ["catalog-schemas", connectorId],
    queryFn: async () =>
      (
        await ConnectorsService.readCatalogSchemas({
          path: { connector_id: connectorId },
        })
      ).data,
  })
  const schemas = computed(() => schemasQuery.data.value?.schemas ?? [])

  const tablesQuery = useQuery({
    queryKey: computed(() => [
      "catalog-tables",
      connectorId,
      selectedSchema.value,
    ]),
    queryFn: async () =>
      (
        await ConnectorsService.readCatalogTables({
          path: { connector_id: connectorId },
          query: { schema: selectedSchema.value },
        })
      ).data,
    enabled: computed(
      () => enabled() && schemas.value.includes(selectedSchema.value),
    ),
  })
  const tables = computed(() => tablesQuery.data.value?.tables ?? [])
  const tablesPending = computed(() => tablesQuery.isPending.value)
  const tablesError = computed(() => tablesQuery.isError.value)

  const filteredTables = computed(() => {
    const term = tableSearch.value.trim().toLowerCase()
    if (!term) return tables.value
    return tables.value.filter((table) =>
      table.name.toLowerCase().includes(term),
    )
  })

  const columnsQuery = useQuery(
    computed(() => {
      const selected = selectedTable.value
      return {
        ...catalogColumns(
          connectorId,
          selected?.schema ?? "",
          selected?.table.name ?? "",
        ),
        enabled: enabled() && !!selected,
      }
    }),
  )
  const columnsData = computed(() => columnsQuery.data.value ?? null)

  const rowsQuery = useQuery({
    queryKey: computed(() => [
      "table-rows",
      connectorId,
      selectedTable.value?.schema,
      selectedTable.value?.table.name,
      offset.value,
      limit,
    ]),
    queryFn: async () => {
      const selected = selectedTable.value
      if (!selected) throw new Error("No table selected")
      return (
        await ConnectorsService.readTableRows({
          path: {
            connector_id: connectorId,
            schema: selected.schema,
            table: selected.table.name,
          },
          query: { limit, offset: offset.value },
        })
      ).data
    },
    enabled: computed(
      () =>
        enabled() && Boolean(selectedTable.value) && activeTab.value === "data",
    ),
  })
  const rowsData = computed(() => rowsQuery.data.value ?? null)
  const rowsPending = computed(() => rowsQuery.isPending.value)
  const rowsError = computed(() => rowsQuery.isError.value)

  watch(
    schemas,
    (list) => {
      if (
        list.length > 0 &&
        !list.includes(selectedSchema.value) &&
        leaveRows()
      ) {
        selectedSchema.value = list[0] ?? "public"
      }
    },
    { immediate: true },
  )

  watch(selectedSchema, () => {
    selectedTable.value = null
    tableSearch.value = ""
    offset.value = 0
  })

  function selectTable(table: CatalogTable) {
    if (!leaveRows()) return
    selectedTable.value = { schema: selectedSchema.value, table }
    offset.value = 0
    if (!["assistant", "schema"].includes(activeTab.value))
      activeTab.value = "data"
  }

  function previousPage() {
    offset.value = Math.max(0, offset.value - limit)
  }

  function nextPage() {
    if (rowsData.value?.truncated) {
      offset.value += limit
    }
  }

  function invalidateCatalog() {
    void queryClient.invalidateQueries({
      queryKey: ["connectors", "search", connectorId],
    })
    void queryClient.invalidateQueries({
      queryKey: ["catalog-relationships", connectorId],
    })
    void queryClient.invalidateQueries({
      queryKey: ["catalog-schemas", connectorId],
    })
    void queryClient.invalidateQueries({
      queryKey: ["catalog-tables", connectorId],
    })
    void queryClient.invalidateQueries({
      queryKey: ["catalog-columns", connectorId],
    })
    void queryClient.invalidateQueries({
      queryKey: ["table-rows", connectorId],
    })
  }
  return {
    leaveRows,
    selectedSchema,
    selectedTable,
    tableSearch,
    offset,
    activeTab,
    schemasQuery,
    schemas,
    tables,
    tablesPending,
    tablesError,
    filteredTables,
    columnsData,
    columnsError: columnsQuery.isError,
    rowsData,
    rowsPending,
    rowsError,
    selectTable,
    previousPage,
    nextPage,
    invalidateCatalog,
  }
}
