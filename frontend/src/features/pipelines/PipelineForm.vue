<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue"
import {
  PipelinesService as api,
  type PipelinePublic,
  type ConnectorPublic,
  type StreamSource,
} from "@/client"
import {
  canSource,
  destinationProblem,
  editEffects,
  linkProblem,
  type Link,
} from "./pipelineLinks"
import { drivers } from "@/features/connections/drivers.gen"
import KumaAlerts from "./KumaAlerts.vue"
import StreamOptions from "./StreamOptions.vue"
import TransferOptions from "./TransferOptions.vue"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import { SqlEditor } from "@/features/workspace/editor"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"

const props = defineProps<{
  kumaAvailable: boolean
  connections: ConnectorPublic[]
  job?: PipelinePublic
  link?: Link
  copy?: boolean
  sql?: string
}>()
const emit = defineEmits<{ close: []; saved: [job: PipelinePublic] }>()
const { showErrorToast } = useCustomToast()
const kumaUrl = ref<string | null>()
const busy = ref(false)
const form = ref<HTMLFormElement>()
const opener = document.activeElement
onMounted(() => form.value?.querySelector("input")?.focus())
onUnmounted(() => {
  if (opener instanceof HTMLElement) opener.focus({ preventScroll: true })
})
const editing = computed(() => !props.copy && props.job)
function emptyStream(): StreamSource {
  return { topic: "", partition: 0, batch_size: 100, start: "earliest" }
}

const draft = ref({
  stream: props.job?.stream ? { ...props.job.stream } : emptyStream(),
  name: props.copy
    ? props.job!.name.slice(0, 73) + " (copy)"
    : (props.job?.name ?? ""),
  watermark_column: props.job?.watermark_column ?? null,
  upsert_key: props.job?.upsert_key ?? null,
  source_id: props.link?.source_id ?? props.job?.source_id ?? "",
  destination_id: props.link?.destination_id ?? props.job?.destination_id ?? "",
  sql: props.sql ?? "",
  bucket: props.job?.bucket ?? "",
  target: props.job?.target ?? "",
  minutes: props.job?.interval_minutes ?? 0,
})
const sources = computed(() => props.connections.filter(canSource))
const source = computed(() =>
  sources.value.find((c) => c.id === draft.value.source_id),
)
const destinations = computed(() =>
  props.connections.filter((c) => !destinationProblem(c, source.value)),
)
const problem = computed(
  () =>
    draft.value.source_id &&
    draft.value.destination_id &&
    linkProblem(
      source.value,
      props.connections.find((c) => c.id === draft.value.destination_id),
    ),
)
const kafka = computed(() => driverOf(draft.value.source_id)?.form === "kafka")
function changeSource() {
  draft.value.stream = emptyStream()
  if (problem.value) draft.value.destination_id = ""
}
function driverOf(id: string) {
  const connection = props.connections.find((c) => c.id === id)
  return connection && drivers[connection.driver ?? "postgres"]
}
const storage = computed(
  () => driverOf(draft.value.destination_id)?.form === "storage",
)
const incremental = computed(() => !!driverOf(draft.value.source_id)?.catalog)
const upsert = computed(() => !!driverOf(draft.value.destination_id)?.upsert)

const payload = computed(() => {
  const { minutes, bucket, ...fields } = draft.value
  return {
    ...fields,
    stream: kafka.value ? fields.stream : null,
    sql: kafka.value ? null : fields.sql,
    watermark_column: incremental.value ? fields.watermark_column : null,
    upsert_key: !kafka.value && upsert.value ? fields.upsert_key : null,
    interval_minutes: kafka.value ? null : minutes || null,
    bucket: storage.value ? bucket : null,
  }
})
const warning = computed(
  () =>
    editing.value && editEffects(editing.value, props.sql ?? "", payload.value),
)
async function create() {
  if (!kafka.value && !draft.value.sql.trim()) {
    showErrorToast("Enter read-only SQL")
    return
  }
  if (busy.value || problem.value) return
  busy.value = true
  try {
    const body = {
      ...payload.value,
      kuma_url: props.kumaAvailable ? kumaUrl.value : undefined,
    }
    const response = editing.value
      ? await api.updatePipeline({ path: { pid: editing.value.id }, body })
      : await api.createPipeline({ body })
    emit("saved", response.data)
  } catch (e) {
    handleError(showErrorToast, e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Dialog open @update:open="emit('close')">
    <DialogContent class="max-h-[90vh] max-w-2xl overflow-y-auto">
      <DialogTitle>{{
        editing ? "Edit pipeline" : "New pipeline"
      }}</DialogTitle>
      <form
        ref="form"
        class="grid min-w-0 gap-3 text-sm"
        @submit.prevent="create"
      >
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
              <option v-for="c in sources" :key="c.id" :value="c.id">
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
          :driver="
            connections.find((c) => c.id === draft.destination_id)?.driver
          "
          v-if="kafka"
          v-model="draft.stream"
          :source="draft.source_id"
        />
        <div v-else class="grid min-w-0 grid-cols-1 gap-1">
          Read-only SQL<SqlEditor
            label="Read-only SQL"
            v-model="draft.sql"
            :disabled="busy"
            :driver="source?.driver"
            hint="SELECT id, total FROM orders"
          />
        </div>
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

        <KumaAlerts
          v-if="kumaAvailable"
          v-model="kumaUrl"
          :saved="!!(editing && editing.kuma_enabled)"
          :pid="editing ? editing.id : undefined"
          :name="draft.name"
          :seconds="kafka ? 15 : draft.minutes * 60"
        />
        <p v-if="problem" role="alert" class="text-red">{{ problem }}</p>
        <p
          v-if="warning"
          role="status"
          class="rounded-md border border-peach/50 bg-peach/10 p-3 font-medium"
        >
          {{ warning }}
        </p>
        <div class="flex justify-end gap-2">
          <Button type="button" variant="outline" @click="emit('close')"
            >Cancel</Button
          >
          <Button type="submit" :disabled="busy || !!problem">{{
            editing ? "Save changes" : "Create pipeline"
          }}</Button>
        </div>
      </form></DialogContent
    ></Dialog
  >
</template>
