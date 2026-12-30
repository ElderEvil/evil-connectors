<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { KeyRound, Table2, Network, ArrowRight } from "lucide-vue-next"
import {
  ConnectorsService,
  type CatalogColumn,
  type CatalogTable,
} from "@/client"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"

const props = defineProps<{
  connectorId: string
  schema: string
  tables: CatalogTable[]
  selected?: string
  columns?: CatalogColumn[]
  columnError: boolean
}>()
const emit = defineEmits<{ focusTable: [table: CatalogTable]; browse: [] }>()
const { data, isPending, isError, refetch } = useQuery({
  queryKey: computed(() => [
    "catalog-relationships",
    props.connectorId,
    props.schema,
  ]),
  enabled: computed(() => !!props.schema && props.tables.length > 0),
  queryFn: async () =>
    (
      await ConnectorsService.readRelationships({
        path: { connector_id: props.connectorId },
        query: { schema: props.schema },
      })
    ).data,
})
const filter = ref("")
const wholeSchema = ref(false)
const limit = ref(30)
watch([wholeSchema, filter], () => {
  limit.value = 30
})
const keys = computed(() => data.value?.foreign_keys ?? [])
const related = computed(() =>
  keys.value.filter(
    (k) =>
      k.table === props.selected ||
      (k.referenced_schema === props.schema &&
        k.referenced_table === props.selected),
  ),
)
const visible = computed(() =>
  (wholeSchema.value ? keys.value : related.value).filter((k) =>
    [k.table, k.referenced_table, ...k.columns, ...k.referenced_columns].some(
      (name) => name.toLowerCase().includes(filter.value.trim().toLowerCase()),
    ),
  ),
)
const foreign = computed(
  () =>
    new Set(
      keys.value
        .filter((k) => k.table === props.selected)
        .flatMap((k) => k.columns),
    ),
)
function focus(name: string) {
  const table = props.tables.find((t) => t.name === name)
  if (table) emit("focusTable", table)
}
watch(
  () => props.selected,
  () => {
    wholeSchema.value = false
    filter.value = ""
  },
)
watch(
  () => props.tables,
  (tables) => {
    if (tables[0] && !tables.some((t) => t.name === props.selected))
      emit("focusTable", tables[0])
  },
  { immediate: true },
)
</script>
<template>
  <div class="space-y-4">
    <p v-if="!tables.length" class="text-sm text-muted-foreground">
      No tables available in this schema.
    </p>
    <template v-else>
      <section class="overflow-hidden rounded-xl border bg-card">
        <header class="flex flex-wrap items-center gap-3 border-b p-4">
          <Table2 class="size-4 text-lavender" />
          <select
            :value="selected"
            aria-label="Explore table"
            class="max-w-full min-w-0 rounded-md border bg-background px-3 py-2 text-sm font-semibold"
            @change="focus(($event.target as HTMLSelectElement).value)"
          >
            <option
              v-for="table in tables"
              :key="table.name"
              :value="table.name"
            >
              {{ table.name }}
            </option>
          </select>
          <span class="text-xs text-muted-foreground"
            >{{ columns?.length ?? 0 }} columns</span
          >
          <Button
            variant="outline"
            size="sm"
            class="ml-auto"
            @click="emit('browse')"
            >Browse rows <ArrowRight
          /></Button>
        </header>
        <p v-if="columnError" role="alert" class="p-4 text-sm text-red">
          Unable to load columns.
        </p>
        <div v-else class="max-h-72 divide-y overflow-auto">
          <div
            v-for="column in columns"
            :key="column.name"
            class="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-center gap-2 px-4 py-2 text-sm"
          >
            <span class="flex min-w-0 items-center gap-2"
              ><KeyRound
                v-if="column.is_primary_key"
                class="size-4 shrink-0 text-yellow"
                aria-label="Primary key"
              /><span :title="column.name" class="break-all font-mono">{{
                column.name
              }}</span
              ><span
                v-if="foreign.has(column.name)"
                class="text-xs font-medium text-teal"
                >FK</span
              ></span
            >
            <span
              :title="column.data_type"
              class="break-all font-mono text-xs text-lavender"
              >{{ column.data_type }}</span
            >
            <span class="text-xs text-muted-foreground">{{
              column.nullable ? "Nullable" : "Required"
            }}</span>
          </div>
        </div>
      </section>
      <section class="space-y-3">
        <header class="flex flex-wrap items-center gap-2">
          <Network class="size-4 text-teal" />
          <h2 class="font-semibold">Relationships</h2>
          <span class="text-xs text-muted-foreground"
            >{{ related.length }} linked · {{ keys.length }} in
            {{ schema }}</span
          >
          <Button
            v-if="keys.length"
            variant="outline"
            size="sm"
            :aria-pressed="wholeSchema"
            @click="
              wholeSchema = !wholeSchema;
              filter = ''
            "
            >{{ wholeSchema ? "Selected table" : "Entire schema" }}</Button
          >
          <Input
            v-if="(wholeSchema ? keys : related).length > 1"
            v-model="filter"
            class="ml-auto sm:max-w-48"
            type="search"
            placeholder="Filter relationships"
            aria-label="Filter relationships"
          />
        </header>
        <p v-if="isPending" class="text-sm text-muted-foreground">
          Loading relationships…
        </p>
        <div v-else-if="isError" role="alert" class="text-sm text-red">
          Unable to load relationships.
          <Button variant="outline" @click="refetch()">Retry</Button>
        </div>
        <p
          v-else-if="!visible.length"
          class="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground"
        >
          {{
            filter
              ? "No matching relationships."
              : "No declared foreign keys found for this table."
          }}
        </p>
        <div v-else class="space-y-4 rounded-xl border bg-muted/20 p-2 sm:p-4">
          <div
            v-for="k in visible.slice(0, limit)"
            :key="JSON.stringify([k.table, k.name])"
            class="grid grid-cols-[minmax(0,1fr)_12%_minmax(0,1fr)] items-center text-sm"
          >
            <button
              type="button"
              :aria-label="'Explore ' + k.table"
              class="overflow-hidden rounded-lg border bg-card text-left hover:border-lavender"
              :class="{ 'border-lavender': k.table === selected }"
              @click="focus(k.table)"
            >
              <span
                class="block break-all border-b bg-muted/50 px-2 py-2 font-semibold sm:px-3"
                >{{ k.table }}</span
              >
              <span
                v-for="c in k.columns"
                :key="c"
                class="block break-all px-2 py-2 font-mono text-xs sm:px-3"
                ><span class="text-teal">FK </span>{{ c }}</span
              >
            </button>
            <svg
              viewBox="0 0 100 28"
              class="mt-9 w-full text-teal"
              role="img"
              aria-label="References"
            >
              <path
                d="M0 14H98M86 3L98 14L86 25"
                fill="none"
                stroke="currentColor"
                stroke-width="2.5"
              />
            </svg>
            <button
              type="button"
              :aria-label="'Explore ' + k.referenced_table"
              :disabled="k.referenced_schema !== schema"
              class="overflow-hidden rounded-lg border bg-card text-left enabled:hover:border-lavender"
              :class="{
                'border-lavender':
                  k.referenced_table === selected &&
                  k.referenced_schema === schema,
              }"
              @click="focus(k.referenced_table)"
            >
              <span
                class="block break-all border-b bg-muted/50 px-2 py-2 font-semibold sm:px-3"
                >{{
                  k.referenced_schema === schema
                    ? ""
                    : k.referenced_schema + "."
                }}{{ k.referenced_table }}</span
              >
              <span
                v-for="c in k.referenced_columns"
                :key="c"
                class="block break-all px-2 py-2 font-mono text-xs sm:px-3"
                >{{ c }}</span
              >
            </button>
          </div>
        </div>
        <Button
          v-if="visible.length > limit"
          size="sm"
          variant="outline"
          @click="limit += 30"
          >Show more relationships</Button
        >
      </section>
    </template>
  </div>
</template>
