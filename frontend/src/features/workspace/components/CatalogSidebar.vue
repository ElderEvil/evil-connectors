<script setup lang="ts">
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Label from "@/components/ui/Label.vue"
import Input from "@/components/ui/Input.vue"
import { Eye, Table2 } from "lucide-vue-next"
import type { useCatalog } from "../queries"
const { catalog } = defineProps<{ catalog: ReturnType<typeof useCatalog> }>()
const {
  tables,
  selectedSchema,
  schemas,
  tableSearch,
  schemasQuery,
  tablesError,
  tablesPending,
  filteredTables,
  selectedTable,
  selectTable,
} = catalog
function switchSchema(event: Event) {
  const select = event.target as HTMLSelectElement
  if (catalog.leaveRows()) selectedSchema.value = select.value
  else select.value = selectedSchema.value
}
</script>

<template>
  <aside class="flex min-w-0 flex-col gap-3 rounded-xl border bg-card p-4">
    <div class="flex items-center justify-between gap-2">
      <h2 class="text-sm font-semibold">Catalog</h2>
      <Badge v-if="tables.length" variant="outline">
        {{ tables.length }}
      </Badge>
    </div>

    <div class="grid gap-1.5">
      <Label for="catalog-schema" class="text-xs text-muted-foreground">
        Schema
      </Label>
      <select
        id="catalog-schema"
        :value="selectedSchema"
        @change="switchSchema"
        class="h-8 w-full rounded-md border border-input bg-transparent px-2 text-sm text-foreground shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px] dark:bg-input/30"
      >
        <option v-for="schema in schemas" :key="schema" :value="schema">
          {{ schema }}
        </option>
      </select>
    </div>

    <Input
      v-model="tableSearch"
      placeholder="Filter tables…"
      class="h-8 text-xs"
      aria-label="Filter tables"
    />

    <div class="flex max-h-[55vh] min-h-40 flex-col gap-0.5 overflow-auto">
      <p
        v-if="schemasQuery.isPending.value"
        class="p-2 text-xs text-muted-foreground"
      >
        Loading schemas…
      </p>
      <Alert v-else-if="schemasQuery.isError.value" variant="destructive">
        Failed to load schemas.
      </Alert>
      <p v-else-if="tablesPending" class="p-2 text-xs text-muted-foreground">
        Loading tables…
      </p>
      <Alert v-else-if="tablesError" variant="destructive">
        Failed to load tables.
      </Alert>
      <p
        v-else-if="filteredTables.length === 0"
        class="p-2 text-xs text-muted-foreground"
      >
        No tables found.
      </p>
      <button
        v-for="table in filteredTables"
        :key="table.name"
        type="button"
        :class="[
          'flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm outline-none transition-colors',
          selectedTable?.table.name === table.name &&
          selectedTable?.schema === selectedSchema
            ? 'bg-sidebar-accent font-medium text-sidebar-accent-foreground'
            : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
        ]"
        @click="selectTable(table)"
      >
        <component
          :is="table.kind === 'view' ? Eye : Table2"
          class="size-4 shrink-0 text-muted-foreground"
        />
        <span class="truncate">{{ table.name }}</span>
      </button>
    </div>
  </aside>
</template>
