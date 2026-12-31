<script setup lang="ts">
import { Bookmark, Database, Search, Table2, X } from "lucide-vue-next"
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
} from "vue"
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
const index = ref(0)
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
  const words = term.value.toLowerCase().trim().split(/\s+/)
  return items.value.filter((item) => {
    const label = (item.name + " " + item.detail).toLowerCase()
    return words.every((word) => label.includes(word))
  })
})

// Keep source failures independent and never restart catalog reads while typing.
async function readSource(source: ConnectionSummary) {
  const path = { connector_id: source.id }
  try {
    const { data } = await ConnectorsService.readCatalogSchemas({
      path,
      ...request,
    })
    for (const schema of data.schemas) {
      const { data } = await ConnectorsService.readCatalogTables({
        path,
        query: { schema },
        ...request,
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

onMounted(async () => {
  dialog.value?.showModal()
  try {
    const { data } = await DashboardService.readDashboard(request)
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
})
onBeforeUnmount(() => controller.abort())
watch(term, () => {
  index.value = 0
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
  index.value = (index.value + delta + count) % count
  visible.value = Math.max(visible.value, index.value + 1)
}
function open(item = results.value[index.value]) {
  if (!item) return
  dialog.value?.close()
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
    @close="emit('close')"
    @click.self="dialog?.close()"
    @keydown.esc.stop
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
            results.length ? 'destination-' + index : undefined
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
          aria-label="Close search"
          @click="dialog?.close()"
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
          v-for="(item, i) in results.slice(0, visible)"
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
        <p v-if="error">Could not load connections. Reopen search to retry.</p>
        <p v-else-if="pending">Searching catalogs…</p>
        <p v-else-if="!results.length">No results. Try another name.</p>
        <p v-else>↑ ↓ Navigate · Enter Open · Esc Close</p>
        <p
          v-if="failed.length"
          class="max-h-16 overflow-auto break-words text-destructive"
        >
          Could not search {{ failed.join(", ") }}. Reopen to retry.
        </p>
      </div>
    </div>
  </dialog>
</template>
