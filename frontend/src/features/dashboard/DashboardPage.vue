<script setup lang="ts">
import DashboardGlance from "./DashboardGlance.vue"
import { drivers } from "@/features/connections/drivers.gen"
import { computed, ref } from "vue"
import { useQuery } from "@tanstack/vue-query"
import {
  ArrowUpRight,
  Bookmark,
  Cloud,
  Database,
  Plus,
  Star,
  Terminal,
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

const { user } = useAuth()
const { showErrorToast } = useCustomToast()
const { data, isPending, isError, isFetching, refetch } = useQuery({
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
const create = ref(false)
const chooser = ref(false)
const mode = ref<"sql" | "pin">("sql")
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
      "Clear your execution history and activity totals? Saved queries will stay.",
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
  <div class="flex flex-col gap-6">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-bold tracking-tight">Dashboard</h1>
      <RouterLink
        v-if="connections.length"
        :to="workspace(connections[0]!.id)"
        class="inline-flex h-9 min-w-0 items-center gap-2 rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span class="truncate">Resume {{ connections[0]!.name }}</span
        ><ArrowUpRight class="size-4 shrink-0"
      /></RouterLink>
      <span
        v-else-if="isPending"
        class="h-9 w-56 animate-pulse rounded-md bg-muted"
      />
    </header>
    <div
      v-if="isPending"
      class="h-[37rem] animate-pulse rounded-xl bg-muted sm:h-[33.25rem] lg:h-[17.25rem]"
      aria-label="Loading dashboard"
    />
    <div
      v-else-if="isError && !data"
      role="alert"
      class="rounded-xl border p-5"
    >
      Could not load the dashboard.
      <Button variant="outline" @click="refetch()">Retry</Button>
    </div>
    <template v-else-if="data">
      <div
        v-if="isError"
        role="status"
        class="flex flex-wrap items-center gap-2 text-sm text-muted-foreground"
      >
        Could not refresh the dashboard. Showing previous data.
        <button
          class="font-medium text-foreground underline underline-offset-2"
          :disabled="isFetching"
          @click="refetch()"
        >
          Retry
        </button>
      </div>
      <div
        v-if="!connections.length"
        class="flex flex-wrap items-center gap-4 border-y py-6"
      >
        <Database class="size-7 text-muted-foreground" />
        <div>
          <h2 class="font-semibold">Connect your first data source</h2>
          <p class="mt-1 text-sm text-muted-foreground">
            Add a connection to browse tables and run queries.
          </p>
        </div>
        <Button @click="create = true"><Plus />New connection</Button>
      </div>
      <p v-if="!connections.length" class="text-sm text-muted-foreground">
        No queries this week
      </p>
      <DashboardGlance v-else :dashboard="data" />
      <div
        v-if="connections.length"
        class="grid min-w-0 gap-x-8 xl:grid-cols-[minmax(0,1fr)_minmax(20rem,32%)]"
      >
        <section class="min-w-0 border-t py-4">
          <header
            class="mb-3 flex flex-wrap items-center justify-between gap-2"
          >
            <h2 class="mr-auto font-semibold">Recent connections</h2>
            <Button
              v-if="connections.some((c) => drivers[c.driver].query)"
              variant="ghost"
              size="sm"
              @click="choose('sql')"
              ><Terminal />SQL console</Button
            >
            <RouterLink
              to="/connections"
              class="text-xs text-foreground hover:underline"
              >View all</RouterLink
            >
          </header>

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
                class="size-8 shrink-0 rounded-lg bg-muted p-2 text-muted-foreground"
              />
              <div class="min-w-0">
                <p
                  class="truncate text-sm font-medium group-hover:text-foreground"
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
        <section class="min-w-0 border-t py-4">
          <header class="flex items-center justify-between gap-2">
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
            class="pt-3 text-sm text-muted-foreground"
          >
            Run a query to see its status here.
          </p>
          <div
            v-for="run in data.runs.slice(0, expanded ? 50 : 5)"
            :key="run.id"
            class="flex items-center gap-3 py-3"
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
                  class="max-w-full truncate text-foreground hover:underline"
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
            class="w-full border-t p-3 text-sm text-foreground"
            @click="expanded = !expanded"
          >
            {{ expanded ? "Show less" : "Show latest " + data.runs.length }}
          </button>
        </section>
        <section
          class="min-w-0 border-t py-4 xl:col-start-2 xl:row-start-1 xl:row-span-2"
        >
          <header
            class="mb-3 flex flex-wrap items-center justify-between gap-2"
          >
            <h2 class="mr-auto font-semibold">Favorites</h2>
            <RouterLink
              to="/queries"
              class="text-xs text-foreground hover:underline"
              >View library</RouterLink
            >
            <button
              v-if="connections.length"
              class="text-xs text-foreground hover:underline"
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
            class="flex items-center gap-2 py-2 text-sm hover:text-foreground"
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
              class="flex min-w-0 flex-1 items-center gap-2 text-sm hover:text-foreground"
              ><Bookmark class="size-4 shrink-0 text-muted-foreground" /><span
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
          mode === "pin" ? "Pin connections" : "Open SQL console"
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
