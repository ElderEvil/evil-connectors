<script setup lang="ts">
import { drivers } from "@/features/connections/drivers.gen"
import PipelineMetrics from "@/features/pipelines/PipelineMetrics.vue"
import PipelineHealth from "@/features/pipelines/PipelineHealth.vue"
import { computed, ref } from "vue"
import { useQuery } from "@tanstack/vue-query"
import {
  ArrowUpRight,
  Bookmark,
  Cloud,
  Database,
  Layers,
  Plus,
  Star,
  Terminal,
  Users,
  Sparkles,
  Trash2,
  CheckCircle2,
  XCircle,
} from "lucide-vue-next"
import { DashboardService as api, type ConnectionSummary } from "@/client"
import { useAuth } from "@/stores/auth"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import ConnectionFormDialog from "@/features/connections/components/ConnectionFormDialog.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"
import ActivityChart from "./ActivityChart.vue"

const { user } = useAuth()
const { showErrorToast } = useCustomToast()
const { data, isPending, isError, refetch } = useQuery({
  queryKey: computed(() => ["dashboard", user.value?.id]),
  enabled: computed(() => !!user.value),
  queryFn: async () => (await api.readDashboard()).data,
  gcTime: 0,
})
const connections = computed(() => data.value?.connections ?? [])
const names = computed(
  () => new Map(connections.value.map((c) => [c.id, c.name])),
)
const pins = computed(() => connections.value.filter((c) => c.pinned))
const stats = computed(() => {
  const all = connections.value
  const stores = all.filter((c) => drivers[c.driver].form === "storage")
  const known = stores.filter((c) => c.bucket_count !== null)
  return [
    {
      label: "Connections",
      icon: Layers,
      color: "text-mauve",
      value: all.length,
    },
    {
      label: "Databases",
      icon: Database,
      color: "text-blue",
      value: all.length - stores.length,
    },
    {
      label: "Storage buckets",
      icon: Cloud,
      color: "text-teal",
      value:
        stores.length && !known.length
          ? "—"
          : known.reduce((n, c) => n + (c.bucket_count ?? 0), 0),
      hint: !stores.length
        ? ""
        : !known.length
          ? "Not listed yet"
          : known.length === stores.length
            ? "Last listed"
            : "Partial count",
    },
    {
      label: "Shared with me",
      icon: Users,
      color: "text-peach",
      value: all.filter((c) => c.shared).length,
    },
  ]
})
const create = ref(false)
const chooser = ref(false)
const mode = ref<"sql" | "assistant" | "pin">("sql")
const search = ref("")
function choose(action: typeof mode.value) {
  mode.value = action
  search.value = ""
  chooser.value = true
}
const options = computed(() =>
  connections.value.filter(
    (c) =>
      (mode.value === "pin" || drivers[c.driver].query) &&
      (mode.value !== "assistant" || drivers[c.driver].catalog) &&
      c.name.toLowerCase().includes(search.value.toLowerCase()),
  ),
)
const expanded = ref(false)
const busy = ref(false)
async function update(action: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  try {
    await action()
    await refetch()
  } catch (e) {
    handleError(showErrorToast, e)
  } finally {
    busy.value = false
  }
}
function pin(c: ConnectionSummary) {
  return update(() =>
    api.pinConnection({
      path: { connector_id: c.id },
      query: { pinned: !c.pinned },
    }),
  )
}
function remove(id: string) {
  if (window.confirm("Delete this saved query?"))
    void update(() => api.deleteQuery({ path: { query_id: id } }))
}
function clear() {
  if (
    window.confirm(
      "Clear your execution history and activity chart? Saved queries will stay.",
    )
  )
    void update(() => api.clearHistory())
}
function when(t: string) {
  return new Date(t).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  })
}
function workspace(id: string, tab?: string, saved?: string) {
  return { name: "connection", params: { id }, query: { tab, saved } }
}
</script>
<template>
  <div class="flex flex-col gap-5">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-bold tracking-tight">Dashboard</h1>
      <div class="flex flex-wrap gap-2">
        <Button
          v-if="
            data?.assistant_enabled &&
            connections.some((c) => drivers[c.driver].catalog)
          "
          variant="outline"
          @click="choose('assistant')"
          ><Sparkles />Assistant</Button
        >
        <Button
          v-if="connections.some((c) => drivers[c.driver].query)"
          variant="outline"
          @click="choose('sql')"
          ><Terminal />SQL console</Button
        >
        <Button @click="create = true"><Plus />New connection</Button>
      </div>
    </header>
    <div
      v-if="isPending"
      class="h-32 animate-pulse rounded-xl bg-muted"
      aria-label="Loading dashboard"
    />
    <div v-else-if="isError" role="alert" class="rounded-xl border p-5">
      Could not load the dashboard.
      <Button variant="outline" @click="refetch()">Retry</Button>
    </div>
    <template v-else-if="data">
      <PipelineHealth />
      <PipelineMetrics compact />
      <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div
          v-for="item in stats"
          :key="item.label"
          class="rounded-xl border bg-card p-4"
        >
          <div
            class="flex items-center justify-between gap-1 text-sm text-muted-foreground"
          >
            {{ item.label
            }}<component
              :is="item.icon"
              class="size-4 shrink-0"
              :class="item.color"
            />
          </div>
          <div class="mt-2 flex flex-wrap items-baseline gap-x-3">
            <strong class="text-2xl font-semibold tabular-nums">{{
              item.value
            }}</strong
            ><span v-if="item.hint" class="text-xs text-muted-foreground">{{
              item.hint
            }}</span>
          </div>
        </div>
      </div>
      <div
        v-if="!connections.length"
        class="flex flex-wrap items-center gap-4 rounded-xl border bg-card p-6"
      >
        <Database class="size-7 text-mauve" />
        <div>
          <h2 class="font-semibold">Connect your first data source</h2>
          <p class="mt-1 text-sm text-muted-foreground">
            Choose PostgreSQL, MySQL, MariaDB, ClickHouse, Redis, SQLite, DuckDB
            or S3-compatible storage.
          </p>
        </div>
        <Button class="sm:ml-auto" variant="secondary" @click="create = true"
          >Add connection</Button
        >
      </div>
      <div
        class="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]"
      >
        <ActivityChart class="self-stretch" :activity="data.activity" />
        <section class="min-w-0 rounded-xl border bg-card">
          <header class="flex items-center justify-between gap-2 p-5">
            <h2 class="font-semibold">Recent queries</h2>
            <button
              v-if="data.runs.length"
              class="text-xs text-muted-foreground hover:text-red"
              @click="clear"
            >
              Clear history
            </button>
          </header>
          <p
            v-if="!data.runs.length"
            class="px-5 pb-6 text-sm text-muted-foreground"
          >
            Run a query to see its status, duration and row count here.
          </p>
          <div
            v-for="run in data.runs.slice(0, expanded ? 50 : 5)"
            :key="run.id"
            class="flex items-center gap-3 border-t px-5 py-3"
          >
            <component
              :is="run.success ? CheckCircle2 : XCircle"
              class="size-4 shrink-0"
              :class="run.success ? 'text-green' : 'text-red'"
              :aria-label="run.success ? 'Succeeded' : 'Failed'"
            />
            <div class="min-w-0 flex-1">
              <p
                class="truncate font-mono text-sm"
                :title="run.snippet ?? undefined"
              >
                {{ run.snippet ?? "API key execution" }}
              </p>
              <div
                class="mt-1 flex flex-wrap gap-x-2 text-xs text-muted-foreground"
              >
                <RouterLink
                  class="max-w-full truncate text-lavender hover:underline"
                  :to="workspace(run.connector_id, 'sql')"
                  >{{ names.get(run.connector_id) }}</RouterLink
                ><span>{{ run.write ? "Read / Write" : "Read-only" }}</span
                ><span>{{ when(run.ran_at) }}</span>
              </div>
            </div>
            <div class="text-right text-xs tabular-nums">
              <p>{{ run.duration_ms }} ms</p>
              <p
                class="mt-1"
                :class="run.success ? 'text-muted-foreground' : 'text-red'"
              >
                {{
                  run.success
                    ? (run.rows ?? 0) + (run.rows === 1 ? " row" : " rows")
                    : "Failed"
                }}
              </p>
            </div>
          </div>
          <button
            v-if="data.runs.length > 5"
            class="w-full border-t p-3 text-sm text-lavender"
            @click="expanded = !expanded"
          >
            {{ expanded ? "Show less" : "Show latest " + data.runs.length }}
          </button>
        </section>
        <section
          class="min-w-0 self-stretch rounded-xl border bg-card p-5 xl:col-start-2 xl:row-start-1"
        >
          <header class="mb-3 flex items-center justify-between gap-2">
            <h2 class="font-semibold">Recent connections</h2>
            <RouterLink
              to="/connections"
              class="text-xs text-lavender hover:underline"
              >View all</RouterLink
            >
          </header>
          <p v-if="!connections.length" class="text-sm text-muted-foreground">
            No connections yet.
          </p>
          <div
            v-for="c in connections.slice(0, 4)"
            :key="c.id"
            class="flex items-center gap-2 py-2"
          >
            <RouterLink
              :to="workspace(c.id)"
              class="group flex min-w-0 flex-1 items-center gap-3"
            >
              <component
                :is="drivers[c.driver].form === 'storage' ? Cloud : Database"
                class="size-8 shrink-0 rounded-lg bg-muted p-2 text-mauve"
              />
              <div class="min-w-0">
                <p
                  class="truncate text-sm font-medium group-hover:text-lavender"
                >
                  {{ c.name }}
                </p>
                <p class="mt-0.5 text-xs text-muted-foreground">
                  {{ drivers[c.driver].shortLabel }} ·
                  {{ c.last_used ? when(c.last_used) : "Not opened yet" }}
                </p>
              </div></RouterLink
            >
            <Button
              size="icon-sm"
              variant="ghost"
              :aria-label="(c.pinned ? 'Unpin ' : 'Pin ') + c.name"
              :aria-pressed="c.pinned"
              :disabled="busy"
              @click="pin(c)"
              ><Star
                :class="
                  c.pinned ? 'fill-yellow text-yellow' : 'text-muted-foreground'
                "
            /></Button>
          </div>
        </section>
        <section class="min-w-0 rounded-xl border bg-card p-5">
          <header class="mb-3 flex items-center justify-between">
            <h2 class="font-semibold">Favorites</h2>
            <RouterLink
              to="/queries"
              class="text-xs text-lavender hover:underline"
              >View library</RouterLink
            >
            <button
              v-if="connections.length"
              class="text-xs text-lavender hover:underline"
              @click="choose('pin')"
            >
              Manage pins
            </button>
          </header>
          <p
            v-if="!pins.length && !data.saved.length"
            class="text-sm text-muted-foreground"
          >
            Star a connection or save a query from the SQL console.
          </p>
          <RouterLink
            v-for="c in pins"
            :key="c.id"
            class="flex items-center gap-2 py-2 text-sm hover:text-lavender"
            :to="workspace(c.id)"
            ><Star class="size-4 shrink-0 fill-yellow text-yellow" /><span
              class="truncate"
              >{{ c.name }}</span
            ></RouterLink
          >
          <div
            v-for="q in data.saved.slice(0, 5)"
            :key="q.id"
            class="flex items-center gap-2 py-1"
          >
            <RouterLink
              :to="workspace(q.connector_id, 'sql', q.id)"
              class="flex min-w-0 flex-1 items-center gap-2 text-sm hover:text-lavender"
              ><Bookmark class="size-4 shrink-0 text-blue" /><span
                class="truncate"
                >{{ q.name
                }}<span class="block truncate text-xs text-muted-foreground">{{
                  names.get(q.connector_id)
                }}</span></span
              ></RouterLink
            >
            <Button
              size="icon-sm"
              variant="ghost"
              :aria-label="'Delete saved query ' + q.name"
              @click="remove(q.id)"
              ><Trash2
            /></Button>
          </div>
        </section>
      </div>
    </template>
    <ConnectionFormDialog v-model:open="create" />
    <Dialog v-model:open="chooser"
      ><DialogContent>
        <DialogTitle>{{
          mode === "pin"
            ? "Pin connections"
            : mode === "sql"
              ? "Open SQL console"
              : "Open assistant"
        }}</DialogTitle>
        <Input
          v-model="search"
          aria-label="Find a connection"
          placeholder="Find a connection"
        />
        <div class="max-h-[50vh] overflow-auto">
          <p v-if="!options.length" class="text-sm text-muted-foreground">
            No matching connections.
          </p>
          <template v-for="c in options" :key="c.id">
            <button
              v-if="mode === 'pin'"
              class="flex w-full items-center gap-3 rounded-md p-3 hover:bg-muted"
              :aria-pressed="c.pinned"
              :disabled="busy"
              @click="pin(c)"
            >
              <Star
                class="size-4 shrink-0"
                :class="{ 'fill-yellow text-yellow': c.pinned }"
              /><span class="truncate">{{ c.name }}</span>
            </button>
            <RouterLink
              v-else
              class="flex min-w-0 items-center gap-3 rounded-md p-3 hover:bg-muted"
              :to="workspace(c.id, mode)"
              ><span class="truncate">{{ c.name }}</span
              ><span class="ml-auto text-xs text-muted-foreground">{{
                drivers[c.driver].shortLabel
              }}</span><ArrowUpRight class="size-4 shrink-0"
            /></RouterLink>
          </template>
        </div> </DialogContent
    ></Dialog>
  </div>
</template>
