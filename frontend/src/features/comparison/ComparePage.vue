<script setup lang="ts">
import { computed, inject, ref, shallowRef, watch } from "vue"
import { useRoute } from "vue-router"
import { useQuery } from "@tanstack/vue-query"
import { Columns2 } from "lucide-vue-next"
import {
  DashboardService,
  ComparisonService,
  type ComparisonResult,
} from "@/client"
import { useAuth } from "@/stores/auth"
import { drivers } from "@/features/connections/drivers.gen"
import { sqlSessions } from "@/features/workspace/sqlTabs"
import ResultGrid from "@/features/workspace/components/ResultGrid.vue"
import { display } from "@/features/workspace/components/resultValues"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import { extractErrorMessage } from "@/utils"
import ComparisonInput from "./ComparisonInput.vue"

const { user } = useAuth()
const { data, isError, isPending, refetch } = useQuery({
  queryKey: computed(() => ["dashboard", user.value?.id]),
  enabled: computed(() => !!user.value),
  queryFn: async () => (await DashboardService.readDashboard()).data,
  gcTime: 0,
})
const connections = computed(
  () => data.value?.connections.filter((c) => drivers[c.driver].query) ?? [],
)
const { connection, result: tab, schema, table } = useRoute().query
const id = typeof connection === "string" ? connection : ""
const executed = inject(sqlSessions)!
  .get(id)
  ?.book.tabs.find((t) => t.id === Number(tab))?.resultSql
const sources = ref({
  Left: { connector_id: id, sql: executed ?? "" },
  Right: { connector_id: "", sql: "" },
})
const suggested = ref<Record<keyof typeof sources.value, string[] | undefined>>(
  { Left: [], Right: [] },
)
const primary = computed(() =>
  (suggested.value.Left?.length
    ? suggested.value.Left
    : (suggested.value.Right ?? [])
  ).join(", "),
)
const customKeys = ref<string>()
const keys = computed(() =>
  (customKeys.value ?? primary.value).split(",").map((k) => k.trim()),
)
const result = shallowRef<ComparisonResult>()
const busy = ref(false)
const error = ref("")
const differences = ref(true)
const ready = computed(
  () =>
    !busy.value &&
    !Object.values(suggested.value).includes(undefined) &&
    keys.value.every(Boolean) &&
    Object.values(sources.value).every((s) => s.connector_id && s.sql.trim()),
)
watch(
  [sources, keys],
  () => {
    result.value = undefined
    error.value = ""
  },
  { deep: true },
)
async function run() {
  if (!ready.value) return
  busy.value = true
  result.value = undefined
  error.value = ""
  differences.value = true
  try {
    result.value = (
      await ComparisonService.compare({
        body: {
          left: sources.value.Left,
          right: sources.value.Right,
          keys: keys.value,
        },
      })
    ).data
  } catch (e) {
    error.value = extractErrorMessage(e)
  } finally {
    busy.value = false
  }
}
const shown = computed(
  () =>
    result.value?.rows.filter(
      (r) => !differences.value || r.status !== "Same",
    ) ?? [],
)
const rows = computed(() => shown.value.map((r) => [r.status, ...r.values]))
</script>
<template>
  <div class="min-w-0 space-y-5 text-sm">
    <header>
      <h1 class="text-2xl font-semibold">Compare</h1>
      <p class="mt-1 text-muted-foreground">
        Pick a table or write a query on each side. Both run read-only, up to
        500 rows each.
      </p>
    </header>
    <p v-if="isPending" role="status">Loading connections…</p>
    <p v-else-if="isError" role="alert">
      Could not load connections.
      <Button variant="outline" @click="refetch()">Retry</Button>
    </p>
    <p v-else-if="!connections.length">
      Add a queryable source in
      <RouterLink class="underline" to="/connections">Connections</RouterLink>
      to get started.
    </p>
    <form v-else class="space-y-4" @submit.prevent="run">
      <div class="grid min-w-0 gap-4 lg:grid-cols-2">
        <fieldset
          v-for="(source, side) in sources"
          :key="side"
          :disabled="busy"
          :aria-label="side"
          class="min-w-0 space-y-3 rounded-xl border bg-card p-4"
        >
          <label class="flex items-center gap-4 font-semibold"
            >{{ side }}
            <select
              v-model="source.connector_id"
              class="h-9 min-w-0 flex-1 rounded-md border bg-background px-2 font-normal"
              :aria-label="side + ' connection'"
              @change="suggested[side] = []"
            >
              <option value="" disabled>Select connection</option>
              <option v-for="c in connections" :key="c.id" :value="c.id">
                {{ c.name }} · {{ drivers[c.driver].shortLabel }}
              </option>
            </select>
          </label>
          <ComparisonInput
            v-for="c in connections.filter((c) => c.id === source.connector_id)"
            :key="c.id"
            :connection="c"
            :side="side"
            :disabled="busy"
            v-model="source.sql"
            :schema="
              side === 'Left' && c.id === id && typeof schema === 'string'
                ? schema
                : undefined
            "
            :table="
              side === 'Left' && c.id === id && typeof table === 'string'
                ? table
                : undefined
            "
            @suggest="suggested[side] = $event"
            @run="run"
          />
          <p
            v-if="!source.connector_id"
            class="rounded-md border border-dashed py-8 text-center text-muted-foreground"
          >
            Select a connection to load its tables and SQL editor.
          </p>
        </fieldset>
      </div>
      <div class="flex flex-wrap items-end gap-3">
        <label class="grid min-w-0 flex-1 basis-60 gap-1 font-medium"
          >Key columns
          <Input
            :model-value="customKeys ?? primary"
            @update:model-value="customKeys = $event"
            placeholder="id, region"
            :disabled="busy"
          />
        </label>
        <Button
          v-if="primary && customKeys !== undefined"
          type="button"
          variant="outline"
          :disabled="busy"
          @click="customKeys = undefined"
          >Use primary key</Button
        >
        <Button type="submit" :disabled="!ready"
          ><Columns2 />{{ busy ? "Comparing…" : "Compare rows" }}</Button
        >
      </div>
      <p class="text-xs text-muted-foreground">
        Use unique, non-null columns shared by both results. Separate names with
        commas. Ctrl / ⌘ + Enter to compare.
      </p>
    </form>
    <p v-if="error" role="alert" class="break-words text-red">{{ error }}</p>
    <section v-if="result" class="min-w-0 space-y-3">
      <p
        v-if="result.truncated.length"
        role="alert"
        class="rounded-md border border-peach bg-peach/10 p-3"
      >
        <strong
          >Partial comparison ·
          {{ result.truncated.join(" and ") }} truncated.</strong
        >
        Counts cover loaded rows only. Unmatched keys may be beyond the limit.
        <template v-if="!suggested.Left?.length || !suggested.Right?.length"
          >Sort both queries by the key.</template
        >
        Filter to the same range.
      </p>
      <div class="flex flex-wrap items-center gap-3">
        <dl
          class="grid w-full grid-cols-2 gap-2 sm:grid-cols-4 lg:w-auto lg:flex-1"
          role="status"
        >
          <div
            v-for="(count, status) in result.counts"
            :key="status"
            class="flex items-center justify-between gap-3 rounded-lg border bg-card px-3 py-2"
          >
            <dt class="whitespace-nowrap text-muted-foreground">
              {{ status }}
            </dt>
            <dd class="text-lg font-semibold tabular-nums">{{ count }}</dd>
          </div>
        </dl>
        <label class="flex items-center gap-2"
          ><input
            type="checkbox"
            v-model="differences"
            class="size-4 accent-primary"
          />
          Differences only</label
        >
      </div>
      <p v-if="result.left_only_columns.length" class="break-words">
        Left-only columns · {{ result.left_only_columns.join(", ") }}
      </p>
      <p v-if="result.right_only_columns.length" class="break-words">
        Right-only columns · {{ result.right_only_columns.join(", ") }}
      </p>
      <ResultGrid
        :columns="['Status', ...result.columns]"
        :rows="rows"
        :partial="result.truncated.length ? 'limit' : undefined"
        :empty-message="
          result.rows.length
            ? 'No row differences in the loaded results.'
            : 'Both queries returned no rows.'
        "
      >
        <template #cell="{ row, column, value }">
          <span
            v-if="!column"
            class="font-semibold"
            :class="{
              'rounded bg-peach/20 px-1': value === 'Changed',
              'rounded bg-blue/15 px-1': value === 'Only left',
              'rounded bg-mauve/15 px-1': value === 'Only right',
            }"
            >{{ value }}</span
          >
          <span
            v-else-if="shown[row].changed.includes(column - 1)"
            class="rounded bg-peach/20 px-1 font-semibold"
            ><span aria-label="Changed">≠</span> {{ display(value) }}</span
          >
          <template v-else>{{ display(value) }}</template>
        </template>
      </ResultGrid>
    </section>
  </div>
</template>
