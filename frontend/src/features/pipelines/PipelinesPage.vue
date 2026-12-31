<script setup lang="ts">
import { drivers } from "@/features/connections/drivers.gen"
import { useProgress } from "@/features/execution/useProgress"
import { defineAsyncComponent, computed, ref, shallowRef, watch } from "vue"
import StreamOptions from "./StreamOptions.vue"
import TransferOptions from "./TransferOptions.vue"
import PipelineConfirmation from "./PipelineConfirmation.vue"
import FailureTriage from "./FailureTriage.vue"
import PipelineMetrics from "./PipelineMetrics.vue"
import StreamMonitor from "./StreamMonitor.vue"
import PipelineHealth from "./PipelineHealth.vue"
import { type PipelinePublic, type StreamSource } from "@/client"
import { useQuery, useQueryClient } from "@tanstack/vue-query"
import {
  List,
  Network,
  ChevronDown,
  ArrowRight,
  Play,
  Plus,
  Trash2,
  Workflow,
} from "lucide-vue-next"
import { ConnectorsService, PipelinesService as api } from "@/client"
import { useAuth } from "@/stores/auth"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import Textarea from "@/components/ui/Textarea.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"
const PipelineCanvas = defineAsyncComponent(
  () => import("./PipelineCanvas.vue"),
)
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
      all.push(
        ...data.data.filter(
          (c) => c.driver === "kafka" || drivers[c.driver ?? "postgres"].query,
        ),
      )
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
const editing = ref("")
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
function edit(job: PipelinePublic, copy = false) {
  void act(async () => {
    const sql = job.stream
      ? ""
      : (await api.reviewPipeline({ path: { pid: job.id } })).data
    editing.value = copy ? "" : job.id
    draft.value = {
      stream: job.stream ? { ...job.stream } : emptyStream(),
      name: copy ? job.name.slice(0, 73) + " (copy)" : job.name,
      watermark_column: job.watermark_column ?? null,
      upsert_key: job.upsert_key ?? null,
      source_id: job.source_id,
      destination_id: job.destination_id,
      target: job.target,
      bucket: job.bucket ?? "",
      minutes: job.interval_minutes ?? 0,
      sql,
    }
    creating.value = true
  })
}
const busy = ref(false),
  creating = ref(false)
function emptyStream(): StreamSource {
  return { topic: "", partition: 0, batch_size: 100, start: "earliest" }
}
function blank() {
  return {
    stream: emptyStream(),
    name: "",
    watermark_column: null as string | null,
    upsert_key: null as string | null,
    source_id: "",
    destination_id: "",
    sql: "",
    bucket: "",
    target: "",
    minutes: 0,
  }
}
const draft = ref(blank())
const kafka = computed(() => driverOf(draft.value.source_id)?.form === "kafka")
function changeSource() {
  draft.value.stream = emptyStream()
  if (kafka.value && !driverOf(draft.value.destination_id)?.upsert)
    draft.value.destination_id = ""
}
const destinations = computed(() =>
  connections.value?.filter(
    (c) =>
      c.can_write &&
      c.driver !== "kafka" &&
      (!kafka.value || driverOf(c.id)?.upsert),
  ),
)
function driverOf(id: string) {
  const connection = connections.value?.find((c) => c.id === id)
  return connection && drivers[connection.driver ?? "postgres"]
}
const storage = computed(
  () => driverOf(draft.value.destination_id)?.form === "storage",
)
const incremental = computed(() => !!driverOf(draft.value.source_id)?.catalog)
const upsert = computed(() => !!driverOf(draft.value.destination_id)?.upsert)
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
function create() {
  void act(async () => {
    const { minutes, bucket, ...fields } = draft.value
    const body = {
      ...fields,
      stream: kafka.value ? fields.stream : null,
      sql: kafka.value ? null : fields.sql,
      watermark_column: incremental.value ? fields.watermark_column : null,
      upsert_key: !kafka.value && upsert.value ? fields.upsert_key : null,
      interval_minutes: kafka.value ? null : minutes || null,
      bucket: storage.value ? bucket : null,
    }
    if (editing.value)
      await api.updatePipeline({ path: { pid: editing.value }, body })
    else await api.createPipeline({ body })
    creating.value = false
    draft.value = blank()
  })
}
const review = ref("")
function inspect(pid: string) {
  void act(async () => {
    review.value = (await api.reviewPipeline({ path: { pid } })).data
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
  <section class="mx-auto max-w-5xl space-y-5">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-semibold">Pipelines</h1>
        <p class="mt-1 text-sm text-muted-foreground">
          Transfer query results or stream Kafka events into a table.
        </p>
      </div>
      <Button
        @click="
          editing = '';
          draft = blank();
          creating = true
        "
        ><Plus />New pipeline</Button
      >
    </header>
    <PipelineHealth />
    <div v-if="data?.length" class="flex items-center justify-between gap-2">
      <h2 class="text-sm font-semibold">
        {{ data.length }} {{ data.length === 1 ? "pipeline" : "pipelines" }}
      </h2>
      <div class="flex gap-1 rounded-lg border bg-card p-1">
        <Button
          size="sm"
          :variant="canvas ? 'ghost' : 'secondary'"
          :aria-pressed="!canvas"
          @click="canvas = false"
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
    </div>
    <PipelineMetrics v-if="data?.length && !canvas" />
    <p v-if="isError || unavailable" role="alert" class="text-red">
      Could not load pipelines or connections.
    </p>
    <p v-else-if="isPending">Loading…</p>
    <div
      v-else-if="!data?.length"
      class="rounded-xl border bg-card px-6 py-12 text-center"
    >
      <Workflow class="mx-auto mb-3 size-8 text-lavender" />
      <h2 class="font-semibold">No pipelines yet</h2>
      <p class="mt-2 text-sm text-muted-foreground">
        Append rows to an existing table or export JSON Lines to RustFS or S3.
      </p>
    </div>
    <PipelineCanvas
      v-if="canvas && data?.length && connections"
      :jobs="data"
      :connections="connections"
      :live="live"
      @inspect="history = $event"
    />
    <article
      v-for="job in canvas ? [] : data"
      :key="job.id"
      class="space-y-3 rounded-xl border bg-card p-5"
    >
      <header class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="break-all font-semibold">{{ job.name }}</h2>
        <span
          class="rounded-full bg-muted px-3 py-1 text-xs capitalize"
          :class="{
            'text-green': job.status === 'succeeded',
            'text-red': job.status === 'failed',
          }"
          >{{ job.status }}</span
        >
      </header>
      <p
        role="status"
        v-if="live.get(job.id)?.status === 'running'"
        class="text-sm text-lavender"
      >
        {{ live.get(job.id)?.phase }} · {{ live.get(job.id)?.seconds }}s elapsed
      </p>
      <div class="flex flex-wrap items-center gap-2 break-all text-sm">
        <span>{{ names.get(job.source_id) || "Unavailable" }}</span
        ><ArrowRight class="size-4 text-lavender" /><span
          >{{ names.get(job.destination_id) || "Unavailable" }} ·
          {{ job.bucket ? job.bucket + "/" : "" }}{{ job.target }}</span
        >
      </div>
      <div
        v-if="job.stream"
        class="grid gap-1 break-all text-sm text-muted-foreground"
      >
        <p>
          {{ job.stream.topic }} · Partition {{ job.stream.partition }} · Batch
          {{ job.stream.batch_size }} ·
          <span class="text-lavender"
            >Next offset
            {{
              job.next_offset ??
              (job.stream.start === "latest" ? "Latest" : "Earliest")
            }}</span
          >
        </p>
        <StreamMonitor :job="job" />
      </div>
      <p v-else class="text-sm text-muted-foreground">
        {{
          job.interval_minutes
            ? "Every " +
              job.interval_minutes +
              " min · " +
              (job.next_run
                ? "Next run " + new Date(job.next_run).toLocaleString()
                : "Paused")
            : "Manual only"
        }}
      </p>
      <div
        v-if="job.watermark_column || job.upsert_key"
        class="flex flex-wrap gap-2 text-xs"
      >
        <span v-if="job.watermark_column" class="rounded-md bg-muted px-2 py-1"
          >Watermark · {{ job.watermark_column }} ·
          {{ job.watermark ?? "Start" }}</span
        >
        <span v-if="job.upsert_key" class="rounded-md bg-muted px-2 py-1"
          >Upsert · {{ job.upsert_key }}</span
        >
      </div>
      <p v-if="job.last_run" class="break-all text-sm text-muted-foreground">
        Last run {{ new Date(job.last_run).toLocaleString()
        }}<template v-if="job.last_rows != null">
          · {{ job.last_rows }} rows
          <span v-if="job.last_output">· {{ job.last_output }}</span></template
        >
      </p>
      <p v-if="job.last_error" class="text-sm text-red">
        {{ job.last_error }}
      </p>
      <div class="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          :disabled="busy || job.status === 'running'"
          @click="pending = { job, kind: 'run' }"
          ><Play />{{ job.status === "failed" ? "Retry" : "Run now" }}</Button
        >
        <Button
          size="sm"
          variant="outline"
          :disabled="busy"
          v-if="!job.stream"
          @click="inspect(job.id)"
          >Review SQL</Button
        ><Button
          v-if="job.stream || job.interval_minutes"
          size="sm"
          variant="outline"
          :disabled="busy || job.status === 'running'"
          @click="toggle(job)"
          >{{
            job.next_run
              ? "Pause"
              : job.stream
                ? "Start stream"
                : "Enable schedule"
          }}</Button
        >
        <Button
          v-if="job.next_offset != null"
          variant="outline"
          size="sm"
          :disabled="busy"
          @click="pending = { job, kind: 'offset' }"
          >Reset offset</Button
        >
        <Button
          v-if="job.watermark != null"
          variant="outline"
          size="sm"
          :disabled="busy || job.status === 'running'"
          @click="pending = { job, kind: 'watermark' }"
          >Reset watermark</Button
        >
        <Button variant="outline" size="sm" @click="history = job.id"
          >History</Button
        >
        <Button
          variant="ghost"
          size="sm"
          :disabled="busy || job.status === 'running'"
          @click="edit(job)"
          >Edit</Button
        >
        <Button
          variant="ghost"
          size="sm"
          :disabled="busy"
          @click="edit(job, true)"
          >Duplicate</Button
        >
        <Button
          class="ml-auto"
          size="icon-sm"
          variant="ghost"
          :aria-label="'Delete ' + job.name"
          :disabled="busy"
          @click="pending = { job, kind: 'delete' }"
          ><Trash2
        /></Button>
      </div>
    </article>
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
    <Dialog :open="!!review" @update:open="review = ''"
      ><DialogContent
        ><DialogTitle>Source SQL</DialogTitle>
        <pre
          class="max-h-[60vh] overflow-auto rounded-md bg-muted p-4 text-sm whitespace-pre-wrap break-all"
          >{{ review }}</pre>
      </DialogContent></Dialog
    >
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
              />
              <p v-if="r.output">Output · {{ r.output }}</p>
              <p class="text-xs text-muted-foreground">Run ID · {{ r.id }}</p>
            </div>
          </details>
        </div>
      </DialogContent></Dialog
    >
    <Dialog v-model:open="creating"
      ><DialogContent class="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogTitle>{{
          editing ? "Edit pipeline" : "New pipeline"
        }}</DialogTitle>
        <form class="grid min-w-0 gap-3 text-sm" @submit.prevent="create">
          <div class="grid gap-3 sm:grid-cols-2 items-end">
            <label
              >Pipeline name<Input v-model="draft.name" maxlength="80" required
            /></label>
            <label v-if="!kafka" class="grid gap-1"
              >Schedule<select
                v-model="draft.minutes"
                class="h-9 rounded-md border bg-background px-2"
              >
                <option :value="0">Manual only</option>
                <option :value="15">Every 15 minutes</option>
                <option :value="60">Hourly</option>
                <option :value="1440">Daily</option>
              </select></label
            >

            <label class="grid gap-1"
              >Source connection<select
                v-model="draft.source_id"
                @change="changeSource"
                required
                class="h-9 min-w-0 rounded-md border bg-background px-2"
              >
                <option value="" disabled>Select connection</option>
                <option v-for="c in connections" :key="c.id" :value="c.id">
                  {{ c.name }}
                </option>
              </select></label
            >
            <label class="grid gap-1"
              >Destination connection<select
                v-model="draft.destination_id"
                required
                class="h-9 min-w-0 rounded-md border bg-background px-2"
              >
                <option value="" disabled>Select writable connection</option>
                <option v-for="c in destinations" :key="c.id" :value="c.id">
                  {{ c.name }}
                </option>
              </select></label
            >
          </div>
          <StreamOptions
            v-if="kafka"
            v-model="draft.stream"
            :source="draft.source_id"
          />
          <label v-else
            >Read-only SQL<Textarea
              v-model="draft.sql"
              required
              :rows="4"
              class="font-mono text-xs"
              placeholder="SELECT id, total FROM orders"
          /></label>
          <div class="grid gap-3" :class="{ 'sm:grid-cols-2': storage }">
            <label v-if="storage"
              >Bucket<Input v-model="draft.bucket" required
            /></label>
            <label
              >{{ storage ? "Folder prefix" : "Existing table"
              }}<Input
                v-model="draft.target"
                maxlength="127"
                required
                :placeholder="storage ? 'reports/orders' : 'orders_archive'"
            /></label>
          </div>
          <TransferOptions
            v-if="!kafka"
            :incremental="incremental"
            :upsert="upsert"
            v-model:watermark="draft.watermark_column"
            v-model:key-column="draft.upsert_key"
          />
          <p
            v-if="
              editing &&
              data?.some((j) => j.id === editing && j.watermark != null)
            "
            class="text-xs text-yellow"
          >
            Changing SQL, connections, target or transfer options resets the
            watermark. Renaming and schedule changes preserve it.
          </p>
          <p v-if="kafka" class="text-xs text-muted-foreground">
            Use PostgreSQL, DuckDB, SQLite or Turso with event_id as the primary
            key. Streams start paused. Start the worker for polling every 15
            seconds. Changing the source, partition, starting position or target
            resets the offset.
          </p>
          <p v-else class="text-xs text-muted-foreground">
            {{
              incremental && draft.watermark_column !== null
                ? "Incremental batches"
                : "Up to 2,000 rows"
            }}
            · 8 MiB maximum.
            {{
              storage
                ? "Exports create new JSON Lines files."
                : upsert && draft.upsert_key !== null
                  ? "New keys insert rows."
                  : "Each run appends rows by column name. Use compatible target columns."
            }}
            New and edited schedules start paused.
          </p>
          <Button type="submit" :disabled="busy">{{
            editing ? "Save changes" : "Create pipeline"
          }}</Button>
        </form></DialogContent
      ></Dialog
    >
  </section>
</template>
