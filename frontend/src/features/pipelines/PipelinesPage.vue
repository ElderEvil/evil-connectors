<script setup lang="ts">
import SqlViewer from "@/features/workspace/components/SqlViewer.vue"
import { useProgress } from "@/features/execution/useProgress"
import { defineAsyncComponent, computed, ref, shallowRef, watch } from "vue"
import { onBeforeRouteLeave } from "vue-router"
import PipelineForm from "./PipelineForm.vue"
import type { Link } from "./pipelineLinks"
import PipelineConfirmation from "./PipelineConfirmation.vue"
import FailureTriage from "./FailureTriage.vue"
import PipelineMetrics from "./PipelineMetrics.vue"
import PipelineRow from "./PipelineRow.vue"
import PipelineHealth from "./PipelineHealth.vue"
import { type PipelinePublic } from "@/client"
import { useQuery, useQueryClient } from "@tanstack/vue-query"
import { List, Network, ChevronDown, Plus, Workflow } from "lucide-vue-next"
import { ConnectorsService, PipelinesService as api } from "@/client"
import { useAuth } from "@/stores/auth"
import Button from "@/components/ui/Button.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"
const PipelineCanvas = defineAsyncComponent(
  () => import("./PipelineCanvas.vue"),
)
const kumaAvailable = ref(false)
const canvas = ref(false)
const { user } = useAuth()
const { showErrorToast } = useCustomToast()
const { data: connections, isError: unavailable } = useQuery({
  queryKey: computed(() => ["pipeline-connections", user.value?.id]),
  queryFn: async () => {
    const all = []
    for (let skip = 0; ; skip += 100) {
      const { data } = await ConnectorsService.readConnectors({
        query: { skip, limit: 100 },
      })
      all.push(...data.data)
      if (skip + data.data.length >= data.count || !data.data.length) return all
    }
  },
  gcTime: 0,
})
const { data, isError, isPending, refetch } = useQuery({
  queryKey: computed(() => ["pipelines", user.value?.id]),
  queryFn: async () => (await api.listPipelines()).data,
  refetchInterval: 15000,
  gcTime: 0,
})
const names = computed(
  () => new Map(connections.value?.map((c) => [c.id, c.name])),
)
const cache = useQueryClient()
const progress = useProgress(() => !!user.value)
const live = computed(
  () => new Map(progress.value?.pipelines?.map((job) => [job.id, job])),
)
watch(
  () =>
    JSON.stringify(
      progress.value?.pipelines?.map((p) => [p.id, p.status, p.started]),
    ),
  (next) => {
    if (!next) return
    void refetch()
    void cache.invalidateQueries({ queryKey: ["pipeline-health"] })
    void cache.invalidateQueries({ queryKey: ["pipeline-history"] })
    void cache.invalidateQueries({ queryKey: ["pipeline-metrics"] })
  },
)
const history = ref("")
const historyJob = computed(() =>
  data.value?.find((job) => job.id === history.value),
)
const runs = useQuery({
  queryKey: computed(() => ["pipeline-history", user.value?.id, history.value]),
  enabled: computed(() => !!history.value),
  queryFn: async () =>
    (await api.pipelineHistory({ path: { pid: history.value } })).data,
  gcTime: 0,
  refetchInterval: 5000,
})

const busy = ref(false)
const form = shallowRef<{
  job?: PipelinePublic
  copy?: boolean
  link?: Link
  sql?: string
}>()
const graph = ref<InstanceType<typeof PipelineCanvas>>()
const leave = shallowRef<(confirmed: boolean) => void>()
function confirmLeave() {
  if (!graph.value?.dirty) return true
  if (leave.value) return false
  return new Promise<boolean>((resolve) => {
    leave.value = resolve
  })
}
function decide(confirmed: boolean) {
  leave.value?.(confirmed)
  leave.value = undefined
}
onBeforeRouteLeave(confirmLeave)
async function showList() {
  if (await confirmLeave()) canvas.value = false
}
function edit(job: PipelinePublic, copy = false, link?: Link) {
  void act(async () => {
    const sql = job.stream
      ? ""
      : (await api.reviewPipeline({ path: { pid: job.id } })).data

    form.value = { job, copy, sql, link }
  })
}
function connect(link: Link) {
  if (!link.pipeline) form.value = { link }
  else {
    const job = data.value?.find((item) => item.id === link.pipeline)
    if (job) edit(job, false, link)
  }
}
function saved(job: PipelinePublic) {
  form.value = undefined
  graph.value?.saved(job)
  cache.setQueryData<PipelinePublic[]>(
    ["pipelines", user.value?.id],
    (rows = []) => [job, ...rows.filter((row) => row.id !== job.id)],
  )
  void refetch()
  void cache.invalidateQueries({ queryKey: ["pipeline-health"] })
  void cache.invalidateQueries({ queryKey: ["pipeline-metrics"] })
}
async function act(fn: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  try {
    await fn()
    await refetch()
    await cache.invalidateQueries({ queryKey: ["pipeline-health"] })
    void cache.invalidateQueries({ queryKey: ["pipeline-metrics"] })
  } catch (e) {
    handleError(showErrorToast, e)
  } finally {
    busy.value = false
  }
}
function driver(id?: string) {
  return connections.value?.find((c) => c.id === id)?.driver
}
const review = ref<{ sql: string; source: string; name: string }>()
let opener: Element | null
function closeReview() {
  review.value = undefined
  if (opener instanceof HTMLElement) opener.focus({ preventScroll: true })
  opener = null
}
function inspect(job: PipelinePublic) {
  opener = document.activeElement
  void act(async () => {
    review.value = {
      sql: (await api.reviewPipeline({ path: { pid: job.id } })).data,
      source: job.source_id,
      name: job.name,
    }
  })
}
type Action = "schedule" | "run" | "offset" | "watermark" | "delete"
type PendingAction = { job: PipelinePublic; kind: Action }
const pending = shallowRef<PendingAction>()
const confirmation = computed(
  () => pending.value && describeAction(pending.value),
)
function describeAction({ job, kind }: PendingAction) {
  const path = { pid: job.id }
  switch (kind) {
    case "schedule":
      return {
        action: job.stream ? "Start stream" : "Enable schedule",
        description: job.stream
          ? "The worker will check for new events every 15 seconds. Matching event IDs will be updated."
          : `The worker will repeat this transfer every ${job.interval_minutes} minutes. ${writeEffect(job)}`,
        submit: () => api.schedulePipeline({ path, query: { enabled: true } }),
      }
    case "run":
      return {
        action: job.status === "failed" ? "Retry" : "Run now",
        description: job.stream
          ? "Transfer one Kafka batch. Matching event IDs will be updated."
          : writeEffect(job),
        submit: () => api.runPipeline({ path }),
      }
    case "offset":
      return {
        action: "Reset offset",
        description:
          "This pauses the stream. The next run will use the original starting position. Existing rows will remain.",
        submit: () => api.resetPipelineOffset({ path }),
      }
    case "watermark":
      return {
        action: "Reset watermark",
        description:
          "This pauses the schedule. The next run will start from the beginning. Existing destination rows will remain.",
        submit: () => api.resetWatermark({ path }),
      }
    case "delete":
      return {
        action: "Delete pipeline",
        description:
          "This permanently deletes the pipeline and its run history. Previously transferred data will remain.",
        submit: () => api.deletePipeline({ path }),
      }
  }
}
function writeEffect(job: PipelinePublic) {
  if (job.bucket) return "Each run creates a new JSON Lines file."
  return job.upsert_key
    ? "Matching destination rows will be updated."
    : "Rows will be appended. Repeating this transfer can create duplicates."
}
function confirmAction() {
  const request = confirmation.value
  pending.value = undefined
  if (request) void act(request.submit)
}
function toggle(job: PipelinePublic) {
  if (job.next_run)
    void act(() =>
      api.schedulePipeline({
        path: { pid: job.id },
        query: { enabled: false },
      }),
    )
  else pending.value = { job, kind: "schedule" }
}
</script>
<template>
  <section class="space-y-3">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-semibold">Pipelines</h1>
      <span
        v-if="data"
        class="mr-auto rounded-full bg-muted px-2 py-0.5 text-xs font-medium tabular-nums"
        >{{ data.length
        }}<span class="sr-only">
          {{ data.length === 1 ? "pipeline" : "pipelines" }}</span
        ></span
      >
      <Button class="order-1 ml-auto sm:order-2 sm:ml-0" @click="form = {}"
        ><Plus />New pipeline</Button
      >
      <div
        v-if="data"
        class="order-2 flex gap-1 rounded-lg border bg-card p-1 sm:order-1"
      >
        <Button
          size="sm"
          :variant="canvas ? 'ghost' : 'secondary'"
          :aria-pressed="!canvas"
          @click="showList"
          ><List />List</Button
        >
        <Button
          size="sm"
          :variant="canvas ? 'secondary' : 'ghost'"
          :aria-pressed="canvas"
          @click="canvas = true"
          ><Network />Canvas</Button
        >
      </div>
    </header>
    <PipelineHealth @kuma="kumaAvailable = $event" />
    <PipelineMetrics v-if="data?.length && !canvas" />
    <p v-if="isError || unavailable" role="alert" class="text-red">
      Could not load pipelines or connections.
    </p>
    <p v-else-if="isPending">Loading…</p>
    <div
      v-else-if="!data?.length && !canvas"
      class="rounded-xl border bg-card px-6 py-12 text-center"
    >
      <Workflow class="mx-auto mb-3 size-8 text-lavender" />
      <h2 class="font-semibold">No pipelines yet</h2>
      <p class="mt-2 text-sm text-muted-foreground">
        Append rows to an existing table or export JSON Lines to RustFS or S3.
      </p>
    </div>
    <PipelineCanvas
      v-if="canvas && data && connections"
      ref="graph"
      :pending="form?.link"
      :confirm-leave="confirmLeave"
      @connect="connect"
      :jobs="data"
      :connections="connections"
      :live="live"
      @inspect="history = $event"
    />
    <div
      v-if="!canvas && data?.length"
      class="divide-y rounded-xl border bg-card"
    >
      <div
        aria-hidden="true"
        class="pipeline-columns hidden rounded-t-xl bg-muted/40 py-2 text-xs font-medium text-muted-foreground xl:grid"
      >
        <span class="pl-6">Pipeline</span><span>Source → Destination</span
        ><span>Schedule</span><span>Last run</span><span>Status</span
        ><span class="text-right">Actions</span>
      </div>
      <PipelineRow
        v-for="job in data"
        :key="job.id"
        :job="job"
        :names="names"
        :progress="live.get(job.id)"
        :busy="busy"
        @request="pending = { job, kind: $event }"
        @toggle="toggle(job)"
        @history="history = job.id"
        @inspect="inspect(job)"
        @edit="edit(job, $event)"
      />
    </div>
    <p class="text-xs text-muted-foreground">
      Scheduled transfers require a running pipeline worker. Full append runs
      can repeat rows.
    </p>
    <PipelineConfirmation
      v-if="pending && confirmation"
      :title="confirmation.action + '?'"
      :action="confirmation.action"
      :description="confirmation.description"
      :destructive="pending.kind === 'delete'"
      @cancel="pending = undefined"
      @confirm="confirmAction"
    >
      <div
        class="grid min-w-0 gap-1 rounded-lg bg-muted px-3 py-2 text-sm [overflow-wrap:anywhere]"
      >
        <strong>{{ pending.job.name }}</strong>
        <span class="text-muted-foreground"
          >{{ names.get(pending.job.source_id) || "Unavailable" }} →
          {{ names.get(pending.job.destination_id) || "Unavailable" }}</span
        >
        <code class="text-xs text-lavender"
          >{{ pending.job.bucket ? pending.job.bucket + "/" : ""
          }}{{ pending.job.target }}</code
        >
      </div>
    </PipelineConfirmation>
    <Dialog :open="!!review" @update:open="closeReview">
      <DialogContent v-if="review" class="max-w-3xl max-h-[90vh] overflow-auto">
        <DialogTitle>Source SQL</DialogTitle>
        <p class="text-sm text-muted-foreground wrap-anywhere">
          {{ review.name }} · {{ names.get(review.source) || "Unavailable" }}
        </p>
        <SqlViewer
          focus-copy
          :sql="review.sql"
          :driver="driver(review.source)"
        />
      </DialogContent>
    </Dialog>
    <Dialog :open="!!history" @update:open="history = ''"
      ><DialogContent class="max-h-[85vh] max-w-3xl overflow-auto">
        <DialogTitle>Run history</DialogTitle>
        <p v-if="canvas" class="break-all text-sm text-muted-foreground">
          {{ historyJob?.name }}
        </p>
        <PipelineMetrics v-if="history" :pid="history" />
        <p v-if="runs.isPending.value">Loading…</p>
        <p v-else-if="runs.isError.value">Unable to load runs.</p>
        <p v-else-if="!runs.data.value?.length">No runs yet.</p>
        <div v-else class="min-w-0">
          <p class="mb-3 text-xs text-muted-foreground">
            Latest runs · Up to 100 attempts
          </p>
          <details
            v-for="r in runs.data.value"
            :key="r.id"
            class="ml-1 border-l pb-4 pl-4 text-sm last:pb-0"
          >
            <summary
              class="relative flex cursor-pointer pr-6 list-none flex-wrap items-center gap-x-3 gap-y-1 hover:text-lavender"
            >
              <span
                class="absolute -left-[21px] size-2.5 rounded-full ring-4 ring-background"
                :class="
                  r.status === 'failed'
                    ? 'bg-red'
                    : r.status === 'running'
                      ? 'bg-peach'
                      : 'bg-green'
                "
              />
              <strong class="capitalize" :class="{ 'text-red': r.error }">{{
                r.status
              }}</strong>
              <span>{{ r.trigger }}</span>
              <span class="text-muted-foreground">{{
                new Date(r.started_at).toLocaleString()
              }}</span>
              <span class="sm:ml-auto"
                >{{ r.duration_ms == null ? r.phase : r.duration_ms + " ms"
                }}<span v-if="r.rows != null"> · {{ r.rows }} rows</span></span
              >
              <ChevronDown
                class="absolute right-0 size-4 [details[open]_&]:rotate-180"
              />
            </summary>
            <div class="mt-2 space-y-1 rounded-lg bg-muted p-3 break-all">
              <p>Phase · {{ r.phase }}</p>
              <p v-if="r.next_offset != null">
                Next offset · {{ r.next_offset }}
              </p>
              <p v-if="r.watermark != null">Watermark · {{ r.watermark }}</p>
              <p v-if="r.error" class="break-normal text-red">{{ r.error }}</p>
              <FailureTriage
                v-if="r.status === 'failed'"
                :run="r"
                :pid="history"
                :job="historyJob"
                :driver="driver(historyJob?.destination_id)"
              />
              <p v-if="r.output">Output · {{ r.output }}</p>
              <p class="text-xs text-muted-foreground">Run ID · {{ r.id }}</p>
            </div>
          </details>
        </div>
      </DialogContent></Dialog
    >

    <PipelineConfirmation
      v-if="leave"
      title="Discard draft cards?"
      description="Leaving the editor removes unsaved cards. Saved pipelines will stay unchanged."
      action="Discard drafts"
      destructive
      @cancel="decide(false)"
      @confirm="decide(true)"
    />
    <PipelineForm
      :kuma-available="kumaAvailable"
      v-if="form"
      v-bind="form"
      :job="data?.find((j) => j.id === form?.job?.id) ?? form.job"
      :connections="connections ?? []"
      @close="form = undefined"
      @saved="saved"
    />
  </section>
</template>

<style>
.pipeline-columns {
  column-gap: 0.75rem;
  padding-inline: 0.75rem;
  @media (min-width: 80rem) {
    grid-template-columns: minmax(0, 1.1fr) minmax(0, 1.55fr) minmax(
        7.5rem,
        0.6fr
      ) minmax(7rem, 0.55fr) minmax(6.25rem, 0.48fr) 10rem;
  }
}
</style>
