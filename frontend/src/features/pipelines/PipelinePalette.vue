<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Plus, GripVertical, X, ArrowRight, ChevronDown } from "lucide-vue-next"
import type { ConnectorPublic, PipelinePublic } from "@/client"
import { drivers } from "@/features/connections/drivers.gen"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import { canSource, linkProblem, type Link } from "./pipelineLinks"

const props = defineProps<{
  connections: ConnectorPublic[]
  jobs: PipelinePublic[]
  drafts: string[]
}>()
const emit = defineEmits<{
  add: [id: string]
  remove: [id: string]
  connect: [link: Link]
}>()
const summary = ref<HTMLElement>()
const expanded = ref(window.matchMedia("(max-width: 767px)").matches)
const search = ref("")
const pipeline = ref("")
const source = ref("")
const destination = ref("")
const filtered = computed(() =>
  props.connections.filter((c) =>
    (c.name + " " + drivers[c.driver ?? "postgres"].label)
      .toLowerCase()
      .includes(search.value.trim().toLowerCase()),
  ),
)
const problem = computed(
  () =>
    source.value &&
    destination.value &&
    linkProblem(
      props.connections.find((c) => c.id === source.value),
      props.connections.find((c) => c.id === destination.value),
    ),
)
watch(pipeline, (id) => {
  const job = props.jobs.find((j) => j.id === id)
  source.value = job?.source_id ?? ""
  destination.value = job?.destination_id ?? ""
})
watch(
  () => props.drafts,
  (next, prev) => {
    if (pipeline.value) return
    if (!next.includes(source.value) && prev.includes(source.value))
      source.value = ""
    if (!next.includes(destination.value) && prev.includes(destination.value))
      destination.value = ""
    const added = next.find((id) => !prev.includes(id))
    if (!added) return
    if (!source.value) source.value = added
    else if (!destination.value) destination.value = added
  },
)
function drag(event: DragEvent, id: string) {
  event.dataTransfer?.setData("application/x-connector-id", id)
}
</script>

<template>
  <aside
    aria-label="Connection palette"
    class="flex min-w-0 flex-col gap-3 border-b bg-muted/20 p-3 md:h-[clamp(36rem,66vh,52rem)] md:border-r md:border-b-0"
  >
    <div class="flex items-center justify-between gap-2">
      <strong class="text-sm">Connections</strong>
      <span class="text-xs text-muted-foreground"
        >{{ drafts.length }} draft{{ drafts.length === 1 ? "" : "s" }}</span
      >
    </div>
    <Input
      v-model="search"
      type="search"
      aria-label="Search connections"
      placeholder="Search connections…"
    />
    <ul
      class="min-h-0 max-h-[134px] space-y-1 overflow-y-auto overscroll-contain md:max-h-none md:flex-1"
    >
      <li
        v-for="c in filtered"
        :key="c.id"
        :draggable="canSource(c) && !drafts.includes(c.id)"
        class="flex items-center gap-1 rounded-md border bg-card p-1 text-xs"
        :class="canSource(c) ? 'cursor-grab' : 'opacity-65'"
        @dragstart="drag($event, c.id)"
      >
        <GripVertical class="size-4 shrink-0 text-muted-foreground" />
        <div class="min-w-0 flex-1">
          <strong class="block truncate" :title="c.name">{{ c.name }}</strong>
          <span class="text-muted-foreground"
            >{{ drivers[c.driver ?? "postgres"].shortLabel
            }}{{
              !canSource(c)
                ? " · Unsupported"
                : !c.can_write || c.driver === "kafka"
                  ? " · Source only"
                  : ""
            }}</span
          >
        </div>
        <Button
          v-if="drafts.includes(c.id)"
          size="icon-sm"
          variant="ghost"
          :aria-label="'Remove draft ' + c.name"
          @click="emit('remove', c.id)"
          ><X
        /></Button>
        <Button
          v-else
          size="icon-sm"
          variant="ghost"
          :disabled="!canSource(c)"
          :aria-label="'Add ' + c.name"
          @click="emit('add', c.id)"
          ><Plus
        /></Button>
      </li>
      <li v-if="!filtered.length" class="p-2 text-xs text-muted-foreground">
        No matching connections
      </li>
    </ul>
    <details
      class="group border-t pt-2 text-sm"
      :open="expanded"
      @toggle="expanded = ($event.target as HTMLDetailsElement).open"
      @keydown.esc="
        expanded = false;
        summary?.focus()
      "
    >
      <summary
        ref="summary"
        class="flex cursor-pointer list-none items-center justify-between rounded-md px-1 py-1 font-medium focus-visible:ring-2 focus-visible:ring-ring"
      >
        Link without dragging<ChevronDown
          class="size-4 group-open:rotate-180"
        />
      </summary>
      <form
        class="mt-2 grid min-w-0 grid-cols-2 gap-2 text-xs md:grid-cols-1"
        @submit.prevent="
          emit('connect', {
            source_id: source,
            destination_id: destination,
            pipeline: pipeline || undefined,
          })
        "
      >
        <label v-if="jobs.length" class="col-span-full grid gap-1"
          >Pipeline
          <select v-model="pipeline">
            <option value="">New pipeline</option>
            <option v-for="job in jobs" :key="job.id" :value="job.id">
              {{ job.name }}
            </option>
          </select></label
        >
        <label class="grid min-w-0 gap-1"
          >Source<select v-model="source" required>
            <option value="" disabled>Choose source</option>
            <option
              v-for="c in connections.filter(canSource)"
              :key="c.id"
              :value="c.id"
            >
              {{ c.name }}
            </option>
          </select></label
        >
        <label class="grid min-w-0 gap-1"
          >Destination<select v-model="destination" required>
            <option value="" disabled>Choose target</option>
            <option
              v-for="c in connections.filter(canSource)"
              :key="c.id"
              :value="c.id"
            >
              {{ c.name }}
            </option>
          </select></label
        >
        <p v-if="problem" role="alert" class="col-span-full text-red">
          {{ problem }}
        </p>
        <Button
          type="submit"
          size="sm"
          class="col-span-full"
          :disabled="!source || !destination || !!problem"
          >{{ pipeline ? "Edit pipeline" : "Link connections" }}<ArrowRight
        /></Button>
      </form>
    </details>
  </aside>
</template>
<style scoped>
select {
  min-width: 0;
  width: 100%;
  height: 2.25rem;
  border: 1px solid var(--border);
  border-radius: 0.375rem;
  padding: 0 0.5rem;
  background: var(--background);
}
</style>
