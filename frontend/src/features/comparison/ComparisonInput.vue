<script setup lang="ts">
import { computed, watch } from "vue"
import type { ConnectionSummary, CatalogTable } from "@/client"
import { drivers } from "@/features/connections/drivers.gen"
import { useCatalog } from "@/features/workspace/queries"
import { SqlEditor } from "@/features/workspace/editor"

const props = defineProps<{
  side: string
  connection: ConnectionSummary
  disabled: boolean
  schema?: string
  table?: string
}>()
const sql = defineModel<string>({ required: true })
const emit = defineEmits<{ suggest: [keys: string[]]; run: [] }>()
const catalogEnabled = computed(() => drivers[props.connection.driver].catalog)
const {
  schemasQuery,
  schemas,
  selectedSchema,
  tables,
  tablesPending,
  tablesError,
  selectedTable,
  columnsData,
  columnsError,
  activeTab,
} = useCatalog(props.connection.id, () => catalogEnabled.value, props.schema)
// Only request metadata. The comparison itself owns both reads.
activeTab.value = "schema"
const backticks = ["mysql", "mariadb", "clickhouse"].includes(
  props.connection.driver,
)
function select(table?: CatalogTable) {
  selectedTable.value = table ? { table, schema: selectedSchema.value } : null
  if (!table) return
  const quote = backticks ? "`" : '"'
  const identifier = (name: string) =>
    quote + name.replaceAll(quote, quote + quote) + quote
  sql.value =
    "SELECT * FROM " +
    [selectedSchema.value, table.name].map(identifier).join(".")
}
function edit(text: string) {
  if (text === sql.value) return
  initial = undefined
  selectedTable.value = null
  sql.value = text
}
let initial = props.table
watch(
  tables,
  (list) => {
    if (!initial) return
    const found = list.find(
      (t) => t.name === initial && t.schema_name === props.schema,
    )
    if (found) {
      initial = undefined
      select(found)
    }
  },
  { immediate: true },
)
watch(
  columnsData,
  (data) => {
    emit(
      "suggest",
      data?.columns.filter((c) => c.is_primary_key).map((c) => c.name) ?? [],
    )
  },
  { immediate: true },
)
</script>
<template>
  <template v-if="catalogEnabled">
    <p v-if="schemasQuery.isError.value || tablesError" class="text-red">
      Catalog unavailable. Enter SQL or refresh to retry.
    </p>
    <div v-else class="grid min-w-0 grid-cols-2 gap-2">
      <select
        :aria-label="side + ' schema'"
        v-model="selectedSchema"
        class="h-9 min-w-0 rounded-md border bg-background px-2"
      >
        <option v-if="!schemas.length" :value="selectedSchema">
          {{ schemasQuery.isPending.value ? "Loading…" : "No schemas" }}
        </option>
        <option v-for="schema in schemas" :key="schema">{{ schema }}</option>
      </select>
      <select
        :aria-label="side + ' table'"
        class="h-9 min-w-0 rounded-md border bg-background px-2"
        :value="selectedTable?.table.name ?? ''"
        @change="
          select(
            tables.find(
              (t) => t.name === ($event.target as HTMLSelectElement).value,
            ),
          )
        "
      >
        <option value="">
          {{ tablesPending && schemas.length ? "Loading…" : "Custom SQL" }}
        </option>
        <option
          v-for="t in tables"
          :key="t.name"
          :disabled="backticks && (t.name + selectedSchema).includes('\\')"
        >
          {{ t.name }}
        </option>
      </select>
    </div>
    <p v-if="columnsError" class="text-red">
      Cannot load primary key. Enter key columns below.
    </p>
  </template>
  <SqlEditor
    :label="side + ' SQL'"
    :model-value="sql"
    @update:model-value="edit"
    :driver="connection.driver"
    :disabled="disabled"
    hint="Select a table or enter a SELECT…"
    @run="emit('run')"
  />
</template>
