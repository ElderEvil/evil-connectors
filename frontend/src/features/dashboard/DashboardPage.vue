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
const preview = ref<string>()
function inspectSnippet(event: Event, id: string) {
  const code = event.currentTarget as HTMLElement
  if (code.scrollWidth > code.clientWidth) preview.value = id
}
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
        class="grid min-w-0 items-start gap-x-4 lg:grid-cols-2"
      >
        <section class="min-w-0 border-t py-4 xl:py-3">
          <header
            class="mb-2 flex min-h-8 flex-wrap items-center justify-between gap-2 xl:mb-1"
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
            class="flex items-center gap-2 py-2 xl:py-1"
          >
            <RouterLink
              :to="workspace(c.id)"
              class="group flex min-w-0 flex-1 items-center gap-3"
            >
              <component
                :is="drivers[c.driver].form === 'storage' ? Cloud : Database"
                class="size-8 shrink-0 rounded-lg bg-muted p-2 text-muted-foreground"
              />
              <div
                class="min-w-0 flex-1 xl:flex xl:items-center xl:justify-between xl:gap-2"
              >
                <p
                  class="truncate text-sm font-medium group-hover:text-foreground"
                >
                  {{ c.name }}
                </p>
                <p
                  class="mt-0.5 shrink-0 text-xs text-muted-foreground xl:mt-0"
                >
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
        <section class="min-w-0 border-t py-4 xl:py-3">
          <header
            class="mb-2 flex min-h-8 flex-wrap items-center justify-between gap-2 xl:mb-1"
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
            Star a connection or save a query.
          </p>
          <RouterLink
            v-for="c in pins"
            :key="c.id"
            class="flex items-center gap-2 py-2 text-sm hover:text-foreground xl:py-1.5"
            :to="workspace(c.id)"
            ><Star class="size-4 shrink-0 fill-yellow text-yellow" /><span
              class="truncate"
              >{{ c.name }}</span
            ></RouterLink
          >
          <div
            v-for="q in data.saved.slice(0, 5)"
            :key="q.id"
            class="flex items-center gap-2 py-1 xl:py-0.5"
          >
            <RouterLink
              :to="workspace(q.connector_id, 'sql', q.id)"
              class="flex min-w-0 flex-1 items-center gap-2 text-sm hover:text-foreground"
              ><Bookmark class="size-4 shrink-0 text-muted-foreground" /><span
                class="min-w-0 flex-1 xl:flex xl:items-center xl:justify-between xl:gap-2"
                ><span class="block truncate">{{ q.name }}</span
                ><span
                  class="block truncate text-xs text-muted-foreground xl:max-w-1/2"
                  >{{ names.get(q.connector_id) }}</span
                ></span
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
        <section class="min-w-0 border-t py-4 xl:py-3 lg:col-span-2">
          <header class="flex items-center justify-between gap-2">
            <h2 id="recent-queries" class="font-semibold">Recent queries</h2>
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
          <table
            v-else
            aria-labelledby="recent-queries"
            class="mt-3 block w-full table-fixed text-left text-xs xl:mt-2 xl:table"
          >
            <thead class="sr-only text-muted-foreground xl:not-sr-only">
              <tr class="border-b [&>th]:pb-2 [&>th]:font-medium">
                <th scope="col" class="w-26">Status</th>
                <th scope="col">SQL</th>
                <th scope="col" class="w-44 2xl:w-56">Connection</th>
                <th scope="col" class="w-24">Mode</th>
                <th scope="col" class="w-30">Time</th>
                <th scope="col" class="w-24 text-right">Duration</th>
                <th scope="col" class="w-16 text-right">Rows</th>
              </tr>
            </thead>
            <tbody class="block divide-y xl:table-row-group">
              <tr
                v-for="run in expanded ? data.runs : data.runs.slice(0, 10)"
                :key="run.id"
                class="grid grid-cols-[auto_minmax(0,1fr)_auto_auto_auto] items-center gap-x-2 gap-y-1 py-3 hover:bg-muted/40 xl:table-row xl:[&>td]:py-1.5"
              >
                <td class="row-span-2">
                  <span
                    class="flex items-center gap-1.5"
                    :class="
                      run.success
                        ? 'text-muted-foreground'
                        : 'font-medium text-red'
                    "
                  >
                    <component
                      :is="run.success ? CheckCircle2 : XCircle"
                      aria-hidden="true"
                      class="size-4 shrink-0"
                      :class="{ 'text-green': run.success }"
                    />
                    <span class="sr-only xl:not-sr-only">{{
                      run.success ? "Succeeded" : "Failed"
                    }}</span>
                  </span>
                </td>
                <td class="col-span-3 min-w-0 xl:pr-5">
                  <div v-if="run.snippet != null" class="relative h-5">
                    <code
                      tabindex="0"
                      class="block rounded-sm text-[13px] leading-5 focus-visible:ring-2 focus-visible:ring-ring"
                      :class="
                        preview === run.id
                          ? 'absolute inset-x-0 bottom-0 z-10 border bg-popover p-2 whitespace-pre-wrap text-popover-foreground shadow-md [overflow-wrap:anywhere]'
                          : 'truncate'
                      "
                      @mouseenter="inspectSnippet($event, run.id)"
                      @focus="inspectSnippet($event, run.id)"
                      @mouseleave="preview = undefined"
                      @blur="preview = undefined"
                      @keydown.esc="preview = undefined"
                      >{{ run.snippet }}</code
                    >
                  </div>
                  <span v-else class="text-muted-foreground italic leading-5"
                    >API key execution</span
                  >
                </td>
                <td class="min-w-0 xl:pr-4">
                  <RouterLink
                    class="block truncate hover:underline"
                    :title="names.get(run.connector_id)"
                    :to="workspace(run.connector_id, 'sql')"
                    >{{ names.get(run.connector_id) }}</RouterLink
                  >
                </td>
                <td class="whitespace-nowrap text-muted-foreground">
                  {{ run.write ? "Read / Write" : "Read-only" }}
                </td>
                <td class="whitespace-nowrap text-muted-foreground">
                  <time :datetime="run.ran_at">{{ when(run.ran_at) }}</time>
                </td>
                <td
                  class="col-start-5 row-start-1 text-right whitespace-nowrap tabular-nums"
                >
                  {{ run.duration_ms }} ms
                </td>
                <td class="text-right whitespace-nowrap tabular-nums">
                  <template v-if="run.success"
                    >{{ run.rows ?? 0
                    }}<span class="xl:hidden">{{
                      run.rows === 1 ? " row" : " rows"
                    }}</span></template
                  >
                  <template v-else
                    ><span aria-hidden="true" class="text-red xl:hidden"
                      >Failed</span
                    ><span class="hidden text-muted-foreground xl:inline"
                      >—</span
                    ></template
                  >
                </td>
              </tr>
            </tbody>
          </table>
          <button
            v-if="data.runs.length > 10"
            class="w-full border-t p-3 text-sm text-foreground"
            :aria-expanded="expanded"
            @click="expanded = !expanded"
          >
            {{ expanded ? "Show less" : "Show latest " + data.runs.length }}
          </button>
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
