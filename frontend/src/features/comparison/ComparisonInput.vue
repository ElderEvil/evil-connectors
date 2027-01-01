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
const emit = defineEmits<{ suggest: [keys: string[] | undefined]; run: [] }>()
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
const quote = backticks ? "`" : '"'
const identifier = (name: string) =>
  quote + name.replaceAll(quote, quote + quote) + quote

function select(table?: CatalogTable) {
  selectedTable.value = table ? { table, schema: selectedSchema.value } : null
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
// A user edit clears selectedTable, so late metadata can only update generated SQL.
watch(
  [selectedTable, columnsData, columnsError],
  ([selected, data, failed]) => {
    if (!selected) {
      emit("suggest", [])
      return
    }
    const keys = (data?.columns ?? [])
      .filter((c) => c.is_primary_key)
      .sort(
        (a, b) => (a.primary_key_position ?? 0) - (b.primary_key_position ?? 0),
      )
      .map((c) => c.name)
    const target = [selected.schema, selected.table.name]
      .map(identifier)
      .join(".")
    const order = keys.length
      ? " ORDER BY " + keys.map(identifier).join(", ")
      : ""
    sql.value = "SELECT * FROM " + target + order
    emit("suggest", data || failed ? keys : undefined)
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
