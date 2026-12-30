<script setup lang="ts">
import { computed, ref, watch, onUnmounted } from "vue"
import {
  VueFlow,
  Background,
  Controls,
  Handle,
  Position,
  MarkerType,
  type Node,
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
import Button from "@/components/ui/Button.vue"

const props = defineProps<{
  jobs: PipelinePublic[]
  connections: ConnectorPublic[]
  live: Map<string, PipelineProgress>
}>()
const emit = defineEmits<{ inspect: [id: string] }>()
const connectors = computed(
  () => new Map(props.connections.map((c) => [c.id, c])),
)
const jobs = computed(() => new Map(props.jobs.map((job) => [job.id, job])))
const roles = ["source", "destination"] as const
type Card = Node<
  { key: string; role: (typeof roles)[number] | "transfer" },
  "card"
>
const cards = ref<Card[]>([])
const layout = ref(0)
// Split the two roles so self-transfers and parallel jobs have distinct paths.
function arrange() {
  const groups = new Map<string, Set<string>>()
  for (const job of props.jobs) {
    const group = groups.get(job.source_id) ?? new Set()
    group.add(job.destination_id)
    groups.set(job.source_id, group)
  }
  // Place sources that fan out to multiple destinations between the groups.
  function groupKey(job: PipelinePublic) {
    const targets = groups.get(job.source_id)!
    return [...targets].sort().join("/")
  }
  const ordered = props.jobs
    .slice()
    .sort(
      (a, b) =>
        groupKey(a).localeCompare(groupKey(b)) ||
        a.source_id.localeCompare(b.source_id) ||
        a.destination_id.localeCompare(b.destination_id) ||
        a.id.localeCompare(b.id),
    )
  const nodes: Card[] = ordered.map((job, i) => ({
    id: job.id,
    type: "card",
    position: { x: 330, y: i * 96 },
    data: { key: job.id, role: "transfer" },
  }))
  for (const role of roles) {
    const keys = [
      ...new Set(
        ordered.map(
          (job) => job[role === "source" ? "source_id" : "destination_id"],
        ),
      ),
    ]
    keys.forEach((key, i) =>
      nodes.push({
        id: role + key,
        type: "card",
        position: {
          x: role === "source" ? 0 : 660,
          y: (((i + 0.5) * ordered.length) / keys.length - 0.5) * 96,
        },
        data: { key, role },
      }),
    )
  }
  cards.value = nodes
  layout.value++
}
// Live frames and periodic refreshes must preserve the user's viewport and drags.
watch(
  () =>
    JSON.stringify(
      props.jobs.map((j) => [j.id, j.source_id, j.destination_id]),
    ),
  arrange,
  { immediate: true },
)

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
const edges = computed<Edge[]>(() =>
  props.jobs.flatMap((job) =>
    roles.map((role) => {
      const input = role === "source"
      const color = "var(--ctp-" + tone(job.id) + ")"
      return {
        id: role + job.id,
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
  ),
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
    class="overflow-hidden rounded-xl border bg-card"
  >
    <header
      class="flex flex-wrap items-center gap-3 border-b px-4 py-2 text-xs text-muted-foreground"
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
      <select
        aria-label="Inspect pipeline"
        class="ml-auto min-w-0 max-w-44 rounded-md border bg-background px-2 py-1.5 text-foreground"
        @change="openHistory"
      >
        <option value="">Inspect pipeline…</option>
        <option v-for="job in jobs.values()" :key="job.id" :value="job.id">
          {{ job.name }}
        </option>
      </select>
      <Button size="sm" variant="outline" @click="arrange"
        ><LayoutGrid />Reset layout</Button
      >
    </header>
    <div class="canvas h-[clamp(26rem,66vh,52rem)]">
      <VueFlow
        :key="layout"
        v-model:nodes="cards"
        :edges="edges"
        fit-view
        :fit-view-options="{ padding: '24px', maxZoom: 1.1, minZoom: 0.27 }"
        :min-zoom="0.18"
        :max-zoom="2"
        :nodes-connectable="false"
        :edges-reconnectable="false"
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
                <span class="block truncate text-xs text-muted-foreground">{{
                  detail(data.key)
                }}</span>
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
                  :class="data.role === 'source' ? 'text-teal' : 'text-mauve'"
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
    <footer class="border-t px-4 py-2 text-xs text-muted-foreground">
      Drag cards to arrange · Select a pipeline or path for run history · Select
      a connector name to open it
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
