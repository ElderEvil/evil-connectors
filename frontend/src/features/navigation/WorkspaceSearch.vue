<script setup lang="ts">
import {
  Bookmark,
  Database,
  RefreshCw,
  Search,
  Table2,
  X,
} from "lucide-vue-next"
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
} from "vue"
import { useQueryClient } from "@tanstack/vue-query"
import { useAuth } from "@/stores/auth"
import { useRouter } from "vue-router"
import {
  ConnectorsService,
  DashboardService,
  type ConnectionSummary,
} from "@/client"
import Button from "@/components/ui/Button.vue"
import { drivers } from "@/features/connections/drivers.gen"

const emit = defineEmits<{ close: [] }>()
const router = useRouter()
const dialog = ref<HTMLDialogElement>()
const term = ref("")
const cache = useQueryClient()
const { user } = useAuth()
const highlighted = shallowRef<Destination>()
const pending = ref(true)
const failed = ref<string[]>([])
const error = ref(false)
const controller = new AbortController()
const request = { signal: controller.signal, timeout: 5000 }

type Destination = {
  id: string
  name: string
  detail: string
  query?: { saved: string } | { schema: string; table: string }
}
const items = shallowRef<Destination[]>([])
const visible = ref(50)
function revealMore(e: Event) {
  const list = e.currentTarget as HTMLElement
  if (list.scrollTop + list.clientHeight >= list.scrollHeight - 80)
    visible.value += 50
}
const results = computed(() => {
  const text = term.value.toLowerCase().trim()
  if (!text) return items.value
  const words = text.split(/\s+/)
  // Stable buckets avoid re-sorting the entire catalog on every keypress.
  const groups = Array.from({ length: 6 }, () => [] as Destination[])
  for (const item of items.value) {
    const name = item.name.toLowerCase()
    const label = name + " " + item.detail.toLowerCase()
    if (!words.every((word) => label.includes(word))) continue
    const rank = name === text ? 0 : name.startsWith(text) ? 2 : 4
    const saved = item.query && "saved" in item.query
    groups[rank + (saved ? 1 : 0)]!.push(item)
  }
  return groups.flat()
})
// Keep an explicit selection by identity as late catalogs change the ranking.
// Until the best match is known, don't highlight a provisional prefix match.
const index = computed(() => {
  if (highlighted.value) return results.value.indexOf(highlighted.value)
  const first = results.value[0]
  if (!first) return -1
  if (
    !pending.value ||
    !term.value.trim() ||
    (first.name.toLowerCase() === term.value.toLowerCase().trim() &&
      !(first.query && "saved" in first.query))
  )
    return 0
  return -1
})

// Connector mutations invalidate the ["connectors"] prefix. Never cache the
// permission check: each opening starts from a fresh visible connection list.
async function readSource(source: ConnectionSummary) {
  const path = { connector_id: source.id }
  const catalogKey = ["connectors", "search", source.id, user.value?.id]
  const policy = { staleTime: 60000, gcTime: 60000, retry: false }
  try {
    const data = await cache.fetchQuery({
      ...policy,
      queryKey: catalogKey,
      queryFn: async () =>
        (await ConnectorsService.readCatalogSchemas({ path, ...request })).data,
    })
    for (const schema of data.schemas) {
      if (controller.signal.aborted) return
      const data = await cache.fetchQuery({
        ...policy,
        queryKey: [...catalogKey, schema],
        queryFn: async () =>
          (
            await ConnectorsService.readCatalogTables({
              path,
              query: { schema },
              ...request,
            })
          ).data,
      })
      items.value = items.value.concat(
        data.tables.map((table) => ({
          id: source.id,
          name: table.name,
          detail: source.name + " · " + schema,
          query: { schema, table: table.name },
        })),
      )
    }
  } catch {
    if (!controller.signal.aborted) failed.value.push(source.name)
  }
}

onMounted(() => {
  dialog.value?.showModal()
  void load()
})
async function load(refresh = false) {
  pending.value = true
  error.value = false
  failed.value = []
  items.value = []
  highlighted.value = undefined
  if (refresh) {
    cache.removeQueries({ queryKey: ["connectors", "search"] })
    dialog.value?.querySelector("input")?.focus()
  }
  try {
    const { data } = await DashboardService.readDashboard(request)
    if (controller.signal.aborted) return
    const names = new Map(data.connections.map((c) => [c.id, c.name]))
    items.value = [
      ...data.connections.map((c) => ({
        id: c.id,
        name: c.name,
        detail: drivers[c.driver].shortLabel,
      })),
      ...data.saved.map((q) => ({
        id: q.connector_id,
        name: q.name,
        detail: names.get(q.connector_id) ?? "",
        query: { saved: q.id },
      })),
    ]
    const queue = data.connections.filter((c) => drivers[c.driver].catalog)
    async function worker() {
      while (!controller.signal.aborted) {
        const source = queue.shift()
        if (!source) return
        await readSource(source)
      }
    }
    await Promise.all(Array.from({ length: 4 }, worker))
  } catch {
    error.value = true
  } finally {
    pending.value = false
  }
}
onBeforeUnmount(() => controller.abort())
watch(term, () => {
  highlighted.value = undefined
  visible.value = 50
})
watch(
  [index, term],
  () =>
    document
      .getElementById("destination-" + index.value)
      ?.scrollIntoView({ block: "nearest" }),
  { flush: "post" },
)
function move(delta: number) {
  const count = results.value.length
  if (!count) return
  const start = index.value < 0 && delta < 0 ? 0 : index.value
  highlighted.value = results.value[(start + delta + count) % count]
}
function closeSearch() {
  dialog.value?.close()
  emit("close")
}
function open(item = results.value[Math.max(0, index.value)]) {
  if (!item) return
  closeSearch()
  void router.push({
    name: "connection",
    params: { id: item.id },
    query: item.query,
    force: true,
  })
}
</script>
<template>
  <dialog
    ref="dialog"
    aria-label="Workspace search"
    class="mx-auto mt-[12vh] w-[min(36rem,94vw)] overflow-hidden rounded-xl border bg-popover text-popover-foreground shadow-xl backdrop:bg-black/45"
    @cancel.prevent="closeSearch"
    @click.self="closeSearch"
    @keydown.esc.stop.prevent="closeSearch"
  >
    <div>
      <div
        class="flex items-center gap-3 border-b px-4 py-3 focus-within:ring-2 focus-within:ring-inset focus-within:ring-ring"
      >
        <Search class="size-4 shrink-0 text-muted-foreground" />
        <input
          autofocus
          v-model="term"
          role="combobox"
          aria-label="Search workspace"
          aria-controls="destinations"
          aria-expanded="true"
          :aria-activedescendant="
            index >= 0 ? 'destination-' + index : undefined
          "
          class="min-w-0 flex-1 text-sm outline-none"
          placeholder="Connections, tables and saved queries"
          @keydown.down.prevent="move(1)"
          @keydown.up.prevent="move(-1)"
          @keydown.enter.prevent="open()"
        />
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Refresh catalogs"
          title="Refresh catalogs"
          :disabled="pending"
          @click="load(true)"
          ><RefreshCw class="size-4"
        /></Button>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Close search"
          @click="closeSearch"
          ><X
        /></Button>
      </div>
      <div
        id="destinations"
        @scroll="revealMore"
        role="listbox"
        aria-label="Destinations"
        class="max-h-[50vh] overflow-auto p-2"
      >
        <div
          v-for="(item, i) in results.slice(0, Math.max(visible, index + 1))"
          :key="i"
          :id="'destination-' + i"
          role="option"
          :aria-setsize="results.length"
          :aria-posinset="i + 1"
          :aria-selected="index === i"
          class="flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-sm hover:bg-muted aria-selected:bg-accent aria-selected:text-accent-foreground"
          @mousedown.prevent
          @click="open(item)"
        >
          <component
            :is="
              !item.query ? Database : 'saved' in item.query ? Bookmark : Table2
            "
            class="size-4 shrink-0"
          />
          <div class="min-w-0 flex-1 break-words font-medium">
            {{ item.name }}
          </div>
          <span
            class="max-w-[55%] break-words text-right text-xs text-muted-foreground"
            >{{ item.detail }}</span
          >
        </div>
      </div>
      <div
        role="status"
        class="space-y-1 border-t px-4 py-3 text-xs text-muted-foreground"
      >
        <p v-if="error">Could not load connections. Refresh to retry.</p>
        <p v-else-if="pending">Searching catalogs…</p>
        <p v-else-if="!results.length">No results. Try another name.</p>
        <p v-else>↑ ↓ Navigate · Enter Open · Esc Close</p>
        <p
          v-if="failed.length"
          class="max-h-16 overflow-auto break-words text-destructive"
        >
          Could not search {{ failed.join(", ") }}. Refresh to retry.
        </p>
      </div>
    </div>
  </dialog>
</template>
