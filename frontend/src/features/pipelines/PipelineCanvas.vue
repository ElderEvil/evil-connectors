<script setup lang="ts">
import { computed, nextTick, shallowRef, ref, watch, onUnmounted } from "vue"
import {
  VueFlow,
  Background,
  Controls,
  Handle,
  Position,
  MarkerType,
  type VueFlowInstance,
  type Edge,
} from "@xyflow/vue"
import "@xyflow/vue/style.css"
import {
  ArrowRight,
  Database,
  HardDrive,
  Radio,
  LayoutGrid,
  Activity,
  History,
} from "lucide-vue-next"
import type { ConnectorPublic, PipelinePublic } from "@/client"
import type { PipelineProgress } from "@/features/execution/useProgress"
import { drivers } from "@/features/connections/drivers.gen"
import PipelinePalette from "./PipelinePalette.vue"
import { usePipelineLayout, roles } from "./usePipelineLayout"
import { canSource, linkProblem, type Link } from "./pipelineLinks"
import Button from "@/components/ui/Button.vue"

const props = defineProps<{
  jobs: PipelinePublic[]
  connections: ConnectorPublic[]
  pending?: Link
  confirmLeave: () => boolean | Promise<boolean>
  live: Map<string, PipelineProgress>
}>()
const emit = defineEmits<{ inspect: [id: string]; connect: [link: Link] }>()
const connectors = computed(
  () => new Map(props.connections.map((c) => [c.id, c])),
)
const jobs = computed(() => new Map(props.jobs.map((job) => [job.id, job])))
const { cards, drafts, layout, add, remove, saved, reset } = usePipelineLayout(
  () => props.jobs,
)
const editing = ref(false)
const flow = shallowRef<VueFlowInstance>()
const canvas = ref<HTMLElement>()
const reason = ref("")
let dismissal: number | undefined
function clearReason() {
  window.clearTimeout(dismissal)
  reason.value = ""
}
onUnmounted(clearReason)

// Keep the current scale and move only the clipped axes of a newly added card.
async function reveal(id: string) {
  await nextTick()
  const card = cards.value.find((node) => node.id === id)
  const api = flow.value
  const pane = canvas.value
  if (!card || !api || !pane) return
  const { x, y, zoom } = api.getViewport()
  function shift(start: number, size: number, limit: number) {
    const end = start + size * zoom
    if (start >= 0 && end <= limit) return 0
    if (size * zoom + 48 > limit) return (limit - size * zoom) / 2 - start
    return start < 0 ? 24 - start : limit - 24 - end
  }
  const dx = shift(x + card.position.x * zoom, 252, pane.clientWidth)
  const dy = shift(y + card.position.y * zoom, 76, pane.clientHeight)
  if (dx || dy) await api.setViewport({ x: x + dx, y: y + dy, zoom })
}
const fitOptions = { padding: "24px", maxZoom: 1.1, minZoom: 0.27 } as const
function init(api: VueFlowInstance) {
  flow.value = api
  if (cards.value.length) {
    void api.fitView(fitOptions)
    return
  }
  // Leave room for the first pair on an empty desktop canvas.
  if (canvas.value && canvas.value.clientWidth >= 600) {
    const zoom = Math.min(1.1, (canvas.value.clientWidth - 48) / 912)
    void api.setViewport({
      x: 24,
      y: (canvas.value.clientHeight - 76 * zoom) / 2,
      zoom,
    })
  }
}
async function toggle() {
  if (editing.value && drafts.value.length) {
    if (!(await props.confirmLeave())) return
    cards.value = cards.value.filter((card) => card.data.role !== "draft")
  }
  editing.value = !editing.value
  clearReason()
  // Mount with the new pane width after the palette opens or closes.
  layout.value++
}
function addCard(id: string) {
  add(id)
  void reveal("draft" + id)
}
function drop(event: DragEvent) {
  const id = event.dataTransfer?.getData("application/x-connector-id")
  const c = id && connectors.value.get(id)
  if (!editing.value || !flow.value || !c || !canSource(c)) return
  const { x, y } = flow.value.screenToFlowPosition({
    x: event.clientX,
    y: event.clientY,
  })
  add(c.id, { x: x - 126, y: y - 38 })
}
defineExpose({
  dirty: computed(() => drafts.value.length > 0),
  saved(job: PipelinePublic) {
    const added = [
      job.id,
      "source" + job.source_id,
      "destination" + job.destination_id,
    ].find((id) => !cards.value.some((card) => card.id === id))
    saved(job)
    if (added) void reveal(added)
  },
})

type Pair = { source: string; target: string }
function resolve({ source, target }: Pair): Link | undefined {
  const from = cards.value.find((n) => n.id === source)?.data
  const to = cards.value.find((n) => n.id === target)?.data
  if (!from || !to || (from.role === "transfer" && to.role === "transfer"))
    return
  const transfer = [from, to].find((card) => card.role === "transfer")
  const job = transfer && jobs.value.get(transfer.key)
  if (transfer && !job) return
  return {
    pipeline: job?.id,
    source_id: from.role === "transfer" && job ? job.source_id : from.key,
    destination_id: to.role === "transfer" && job ? job.destination_id : to.key,
  }
}
function valid(pair: Pair) {
  // Vue Flow also validates persisted edges, including unavailable endpoints.
  if ("id" in pair) return true
  clearReason()
  const link = resolve(pair)
  reason.value = link
    ? linkProblem(
        connectors.value.get(link.source_id),
        connectors.value.get(link.destination_id),
      )
    : "Link a connection to a pipeline or another connection."
  if (reason.value) dismissal = window.setTimeout(clearReason, 5000)
  return !reason.value
}
function connect(pair: Pair) {
  const link = resolve(pair)
  if (editing.value && link && valid(pair)) emit("connect", link)
}

function status(id: string) {
  return props.live.get(id)?.status ?? jobs.value.get(id)?.status ?? "ready"
}
function tone(id: string) {
  switch (status(id)) {
    case "running":
      return "blue"
    case "failed":
      return "red"
    case "succeeded":
      return "green"
    default:
      return "lavender"
  }
}
function detail(id: string) {
  const job = jobs.value.get(id)
  const frame = props.live.get(id)
  if (status(id) === "running")
    return (
      [frame?.phase, frame?.seconds != null ? frame.seconds + "s" : null]
        .filter(Boolean)
        .join(" · ") || "Running"
    )
  if (status(id) === "failed") return "Failed · Inspect run"
  if (job?.last_rows != null)
    return (
      job.last_rows.toLocaleString() +
      (job.last_rows === 1 ? " row" : " rows") +
      " · Last run"
    )
  return job?.next_run ? "Scheduled" : "Ready"
}
// Short transfers may finish between two live snapshots.
const completed = ref(new Map<string, number>())
watch(jobs, (next, previous) => {
  for (const [id, job] of next) {
    const last = previous.get(id)
    if (
      !last ||
      !job.last_run ||
      job.status !== "succeeded" ||
      (last.last_run === job.last_run && last.status === job.status)
    )
      continue
    window.clearTimeout(completed.value.get(id))
    completed.value.set(
      id,
      window.setTimeout(() => completed.value.delete(id), 1500),
    )
  }
})
onUnmounted(() =>
  completed.value.forEach((timer) => window.clearTimeout(timer)),
)
// Render the proposed path only while the shared form is open.
const preview = computed<Edge[]>(() => {
  const link = props.pending
  if (!link) return []
  const endpoint = (role: (typeof roles)[number], id: string) =>
    drafts.value.includes(id) ? "draft" + id : role + id
  const source = endpoint("source", link.source_id)
  const target = endpoint("destination", link.destination_id)
  if (
    ![source, target].every((id) => cards.value.some((card) => card.id === id))
  )
    return []
  return [
    {
      id: "pending",
      source,
      target,
      selectable: false,
      reconnectable: false,
      style: {
        stroke: "var(--ctp-lavender)",
        strokeDasharray: "6 4",
        strokeWidth: 2,
      },
    },
  ]
})
const edges = computed<Edge[]>(() =>
  props.jobs
    .flatMap<Edge>((job) =>
      roles.map((role) => {
        const input = role === "source"
        const color = "var(--ctp-" + tone(job.id) + ")"
        return {
          id: role + job.id,
          reconnectable: editing.value ? (input ? "source" : "target") : false,
          source: input ? "source" + job.source_id : job.id,
          target: input ? job.id : "destination" + job.destination_id,
          data: { job: job.id },
          class:
            status(job.id) === "running"
              ? "flowing"
              : status(job.id) === "succeeded" && completed.value.has(job.id)
                ? "completed"
                : "",
          style: { stroke: color, strokeWidth: 2 },
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color,
            width: 16,
            height: 16,
          },
          ariaLabel: job.name + " " + role,
        }
      }),
    )
    .concat(preview.value),
)
function openHistory(event: Event) {
  const select = event.target as HTMLSelectElement
  if (select.value) emit("inspect", select.value)
  select.value = ""
}
function driver(id: string) {
  return connectors.value.get(id)?.driver ?? "postgres"
}
</script>
<template>
  <section
    aria-label="Pipeline canvas"
    @pointerdown.capture="clearReason"
    @keydown.capture="clearReason"
    @wheel.capture.passive="clearReason"
    @input.capture="clearReason"
    class="overflow-hidden rounded-xl border bg-card"
  >
    <header
      class="flex flex-wrap items-center gap-2 border-b px-3 py-2 sm:gap-3 sm:px-4 sm:py-2 text-xs text-muted-foreground"
    >
      <div class="flex rounded-lg border p-1">
        <Button
          size="sm"
          :variant="editing ? 'ghost' : 'secondary'"
          :aria-pressed="!editing"
          @click="editing && toggle()"
          >View</Button
        >
        <Button
          size="sm"
          :variant="editing ? 'secondary' : 'ghost'"
          :aria-pressed="editing"
          @click="!editing && toggle()"
          >Edit</Button
        >
      </div>
      <div
        class="order-last flex w-full flex-wrap justify-between gap-2 sm:order-none sm:w-auto sm:gap-3"
      >
        <span
          v-for="(color, label) in {
            Running: 'bg-blue',
            Succeeded: 'bg-green',
            Failed: 'bg-red',
            Ready: 'bg-lavender',
          }"
          :key="label"
          class="flex items-center gap-1.5"
          ><span class="size-2 rounded-full" :class="color" />{{ label }}</span
        >
      </div>
      <select
        aria-label="Inspect pipeline"
        class="order-2 w-full min-w-0 sm:order-none sm:ml-auto sm:w-auto sm:max-w-44 rounded-md border bg-background px-2 py-1.5 text-foreground"
        @change="openHistory"
      >
        <option value="">Inspect pipeline…</option>
        <option v-for="job in jobs.values()" :key="job.id" :value="job.id">
          {{ job.name }}
        </option>
      </select>
      <Button class="ml-auto sm:ml-0" size="sm" variant="outline" @click="reset"
        ><LayoutGrid />Reset layout</Button
      >
    </header>
    <div :class="editing ? 'grid md:grid-cols-[15rem_minmax(0,1fr)]' : ''">
      <PipelinePalette
        v-if="editing"
        :connections="connections"
        :jobs="props.jobs"
        :drafts="drafts"
        @add="addCard"
        @remove="remove"
        @connect="emit('connect', $event)"
      />
      <div
        ref="canvas"
        class="canvas relative min-w-0"
        :class="
          editing
            ? 'editing h-[22rem] md:h-auto md:min-h-[36rem]'
            : 'h-[22rem] sm:h-[clamp(26rem,66vh,52rem)]'
        "
        @dragover.prevent
        @drop.prevent="drop"
      >
        <div class="absolute inset-0">
          <VueFlow
            :key="layout"
            v-model:nodes="cards"
            :edges="edges"
            :min-zoom="0.18"
            :max-zoom="2"
            :nodes-connectable="editing"
            @init="init"
            :is-valid-connection="valid"
            @connect="connect"
            @reconnect="connect($event.connection)"
            :edges-reconnectable="editing"
            :delete-key-code="null"
            :zoom-on-double-click="false"
            :edges-focusable="false"
            @edge-click="({ edge }) => emit('inspect', String(edge.data?.job))"
          >
            <Background :gap="20" color="var(--border)" />
            <Controls :show-interactive="false" />
            <template #node-card="{ data }">
              <Handle
                v-if="data.role !== 'source'"
                type="target"
                :position="Position.Left"
              />
              <div
                :class="
                  data.role === 'draft'
                    ? 'border-dashed border-primary bg-primary/5'
                    : ''
                "
                class="flex h-[76px] w-[252px] items-center gap-3 rounded-xl border bg-background px-3 shadow-md"
              >
                <template v-if="data.role === 'transfer'">
                  <span
                    class="grid size-9 shrink-0 place-items-center rounded-lg bg-muted"
                    :style="{ color: 'var(--ctp-' + tone(data.key) + ')' }"
                    ><Activity class="size-5"
                  /></span>
                  <button
                    class="nodrag min-w-0 flex-1 cursor-pointer text-left hover:text-lavender"
                    type="button"
                    :aria-label="'Inspect ' + jobs.get(data.key)?.name"
                    @click="emit('inspect', data.key)"
                  >
                    <span
                      class="flex items-center gap-1 text-[11px] font-medium capitalize"
                      :style="{ color: 'var(--ctp-' + tone(data.key) + ')' }"
                      >{{ status(data.key) }}<History class="ml-auto size-3.5"
                    /></span>
                    <strong
                      class="block truncate text-sm"
                      :title="jobs.get(data.key)?.name"
                      >{{ jobs.get(data.key)?.name }}</strong
                    >
                    <span
                      class="block truncate text-xs text-muted-foreground"
                      >{{ detail(data.key) }}</span
                    >
                  </button>
                </template>
                <template v-else>
                  <span
                    class="grid size-9 shrink-0 place-items-center rounded-lg bg-muted"
                    :class="data.role === 'source' ? 'text-teal' : 'text-mauve'"
                  >
                    <component
                      :is="
                        driver(data.key) === 'kafka'
                          ? Radio
                          : driver(data.key) === 's3'
                            ? HardDrive
                            : Database
                      "
                      class="size-5"
                    />
                  </span>
                  <div class="min-w-0 flex-1">
                    <span
                      class="flex items-center gap-1 text-[11px] font-medium capitalize"
                      :class="
                        data.role === 'source' ? 'text-teal' : 'text-mauve'
                      "
                      >{{ data.role }}<ArrowRight class="size-3"
                    /></span>
                    <RouterLink
                      v-if="connectors.has(data.key)"
                      :to="'/connections/' + data.key"
                      class="nodrag block truncate text-sm font-semibold hover:text-lavender"
                      :title="connectors.get(data.key)?.name"
                      >{{ connectors.get(data.key)?.name }}</RouterLink
                    >
                    <strong v-else>Unavailable</strong>
                    <span class="block text-xs text-muted-foreground">{{
                      connectors.has(data.key)
                        ? drivers[driver(data.key)].label
                        : "Check access"
                    }}</span>
                  </div>
                </template>
              </div>
              <Handle
                v-if="data.role !== 'destination'"
                type="source"
                :position="Position.Right"
              />
            </template>
          </VueFlow>
        </div>
        <div
          v-if="!cards.length"
          class="pointer-events-none absolute inset-0 grid place-content-center gap-2 p-8 text-center text-sm text-muted-foreground"
        >
          <strong class="text-base text-foreground">{{
            editing ? "Add a connection" : "No pipelines yet"
          }}</strong>
          {{
            editing
              ? "Drag a connection here or use the + button."
              : "Choose Edit to build your first pipeline."
          }}
        </div>
        <p
          v-if="editing && reason"
          role="alert"
          class="pointer-events-none absolute inset-x-3 top-3 z-10 mx-auto w-fit rounded-lg border bg-background px-3 py-2 text-sm text-red shadow"
        >
          {{ reason }}
        </p>
      </div>
    </div>
    <footer class="border-t px-4 py-2 text-xs text-muted-foreground">
      <template v-if="editing"
        >Drag from the right dot to a left dot. Link to a pipeline to change one
        end, or use the menus.</template
      >
      <template v-else
        >Drag cards to arrange · Select a pipeline or path for run history ·
        Select a connector name to open it</template
      >
    </footer>
  </section>
</template>
<style scoped>
.canvas {
  --xy-background-color: var(--card);
  --xy-attribution-background-color: var(--card);
  --xy-controls-button-background-color: var(--background);
  --xy-controls-button-background-color-hover: var(--muted);
  --xy-controls-button-color: var(--foreground);
  --xy-controls-button-border-color: var(--border);
  --xy-handle-background-color: var(--ctp-lavender);
  --xy-handle-border-color: var(--background);
}
.canvas :deep(.vue-flow__edge-path) {
  opacity: 0.75;
  stroke-linecap: round;
}
.canvas :deep(.vue-flow__edge:hover .vue-flow__edge-path) {
  opacity: 1;
  filter: drop-shadow(0 0 3px var(--ctp-lavender));
}
.editing :deep(.vue-flow__handle) {
  width: 18px;
  height: 18px;
  border-width: 3px;
  cursor: crosshair;
}
.editing :deep(.vue-flow__handle.source) {
  background: var(--ctp-teal);
}
.editing :deep(.vue-flow__handle.target) {
  background: var(--ctp-mauve);
}
.editing :deep(.vue-flow__handle.connectingto) {
  outline: 3px solid var(--ctp-red);
}
.editing :deep(.vue-flow__handle.valid) {
  outline-color: var(--ctp-green);
}
@media (prefers-reduced-motion: no-preference) {
  .canvas :deep(.completed .vue-flow__edge-path) {
    stroke-dasharray: 3 10;
    animation: transfer 1.5s linear;
  }
  .canvas :deep(.flowing .vue-flow__edge-path) {
    stroke-dasharray: 2 9;
    animation: transfer 1s linear infinite;
    opacity: 1;
  }
}
@keyframes transfer {
  to {
    stroke-dashoffset: -33;
  }
}
</style>
