<script setup lang="ts">
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Button from "@/components/ui/Button.vue"
import Skeleton from "@/components/ui/Skeleton.vue"
import { Table2, ChevronLeft, ChevronRight } from "lucide-vue-next"
import ResultGrid from "./ResultGrid.vue"
import type { useCatalog } from "../queries"
import { computed, ref } from "vue"
import type { ConnectorPublic } from "@/client"
import RowEditor from "./RowEditor.vue"
const { catalog, connector } = defineProps<{
  connector: ConnectorPublic
  catalog: ReturnType<typeof useCatalog>
}>()
const {
  selectedTable,
  columnsData,
  rowsData,
  rowsError,
  rowsPending,
  offset,
  previousPage,
  nextPage,
} = catalog
const editing = ref(false)
const editor = ref<InstanceType<typeof RowEditor>>()
const reason = computed(() => {
  if (connector.driver !== "postgres") return "Editing requires PostgreSQL."
  if (!connector.can_write) return "This connection is read-only."
  if (selectedTable.value?.table.kind !== "table") return "Views are read-only."
  if (!columnsData.value) return "Checking the primary key…"
  return columnsData.value.columns.some((c) => c.is_primary_key)
    ? ""
    : "Editing requires a primary key."
})
function leave() {
  if (!editing.value) return true
  if (editor.value && !editor.value.canLeave()) return false
  editing.value = false
  return true
}
function pageBy(back: boolean) {
  if (!leave()) return
  if (back) previousPage()
  else nextPage()
}
defineExpose({ leave })
</script>

<template>
  <div
    v-if="!selectedTable"
    class="flex flex-col items-center justify-center rounded-xl border border-dashed py-20 text-center"
  >
    <div class="mb-4 rounded-full bg-muted p-4">
      <Table2 class="size-8 text-muted-foreground" />
    </div>
    <h3 class="text-lg font-semibold">Select a table</h3>
    <p class="mt-1 text-sm text-muted-foreground">
      Pick a table or view from the catalog to browse its rows.
    </p>
  </div>

  <div v-else class="flex flex-col gap-3">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex min-w-0 items-center gap-2">
        <Table2 class="size-4 shrink-0 text-mauve" />
        <span class="truncate font-mono text-sm font-medium">
          {{ selectedTable.schema }}.{{ selectedTable.table.name }}
        </span>
      </div>
      <span v-if="reason" class="text-xs text-muted-foreground">{{
        reason
      }}</span>
      <Button
        v-else
        size="sm"
        :aria-pressed="editing"
        :variant="editing ? 'secondary' : 'outline'"
        @click="editing ? leave() : (editing = true)"
        >Edit rows</Button
      >
      <Button
        v-if="!editing"
        size="sm"
        variant="outline"
        @click="
          $router.push({
            name: 'compare',
            query: {
              connection: connector.id,
              schema: selectedTable.schema,
              table: selectedTable.table.name,
            },
          })
        "
        >Compare</Button
      >
      <span v-if="rowsData && !editing" class="text-xs text-muted-foreground">
        {{ rowsData.row_count }} rows · {{ rowsData.duration_ms }} ms
      </span>
    </div>

    <details
      v-if="columnsData && columnsData.columns.length"
      class="rounded-lg border bg-card px-3 py-2 text-sm"
    >
      <summary class="cursor-pointer text-xs font-medium text-muted-foreground">
        {{ columnsData.columns.length }} columns
      </summary>
      <div class="mt-2 flex flex-wrap gap-1.5">
        <div
          v-for="column in columnsData.columns"
          :key="column.name"
          class="flex items-center gap-1.5 rounded-md border bg-background px-2 py-1 font-mono text-xs"
        >
          <span class="font-semibold">{{ column.name }}</span>
          <span class="text-muted-foreground">
            {{ column.data_type }}
          </span>
          <Badge
            v-if="column.is_primary_key"
            variant="outline"
            class="px-1 py-0 text-[10px] text-yellow"
          >
            PK
          </Badge>
        </div>
      </div>
    </details>

    <RowEditor
      v-if="editing"
      ref="editor"
      :connector="connector"
      :schema="selectedTable.schema"
      :table="selectedTable.table.name"
      :offset="offset"
      @saved="
        editing = false;
        catalog.invalidateCatalog()
      "
      @page="pageBy"
    />
    <Alert v-else-if="rowsError" variant="destructive">
      Failed to load rows for this table.
    </Alert>

    <div v-else-if="rowsPending" class="grid gap-2">
      <Skeleton class="h-10 rounded-lg" />
      <Skeleton class="h-64 rounded-lg" />
    </div>

    <template v-else-if="rowsData">
      <ResultGrid
        :columns="rowsData.columns"
        :rows="rowsData.rows"
        :partial="offset > 0 || rowsData.truncated ? 'page' : undefined"
        empty-message="This table is empty."
      />

      <div class="flex flex-wrap items-center justify-between gap-2">
        <p class="text-xs text-muted-foreground">
          Showing
          {{ rowsData.row_count === 0 ? 0 : offset + 1 }}–{{
            offset + rowsData.row_count
          }}
          rows
        </p>
        <div class="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            :disabled="offset === 0 || rowsPending"
            @click="previousPage"
          >
            <ChevronLeft class="size-4" />
            Previous
          </Button>
          <Button
            variant="outline"
            size="sm"
            :disabled="!rowsData.truncated || rowsPending"
            @click="nextPage"
          >
            Next
            <ChevronRight class="size-4" />
          </Button>
        </div>
      </div>
    </template>
  </div>
</template>
