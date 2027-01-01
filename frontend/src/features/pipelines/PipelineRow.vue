<script setup lang="ts">
import { computed, ref, useId } from "vue"
import {
  ArrowRight,
  Bell,
  ChevronRight,
  Play,
  Trash2,
  RotateCcw,
} from "lucide-vue-next"
import type { PipelinePublic } from "@/client"
import type { PipelineProgress } from "@/features/execution/useProgress"
import Button from "@/components/ui/Button.vue"
import StreamMonitor from "./StreamMonitor.vue"
import PipelineTime from "./PipelineTime.vue"

const { job, progress, names, busy } = defineProps<{
  job: PipelinePublic
  progress?: PipelineProgress
  names: Map<string, string>
  busy: boolean
}>()
const emit = defineEmits<{
  request: [kind: "run" | "offset" | "watermark" | "delete"]
  toggle: []
  history: []
  inspect: []
  edit: [copy: boolean]
}>()
const expanded = ref(false)
const id = useId()
const running = computed(
  () => job.status === "running" || progress?.status === "running",
)
const paused = computed(
  () =>
    !running.value && !job.next_run && !!(job.stream || job.interval_minutes),
)
const status = computed(() =>
  running.value
    ? "running"
    : job.status === "failed"
      ? "failed"
      : paused.value
        ? "paused"
        : job.status === "succeeded"
          ? "succeeded"
          : "never run",
)
const schedule = computed(() =>
  job.stream
    ? "Kafka · 15s"
    : job.interval_minutes === 1440
      ? "Daily"
      : job.interval_minutes === 60
        ? "Hourly"
        : job.interval_minutes
          ? "Every " + job.interval_minutes + " min"
          : "Manual only",
)
const destination = computed(() =>
  [
    names.get(job.destination_id) || "Unavailable",
    (job.bucket ? job.bucket + "/" : "") + job.target,
  ].join(" · "),
)
const source = computed(() => names.get(job.source_id) || "Unavailable")
</script>
<template>
  <article
    :aria-labelledby="id"
    class="min-w-0 text-sm [&_button[aria-disabled=true]]:opacity-50"
  >
    <div
      class="pipeline-columns grid grid-cols-2 items-center gap-y-2 py-3 xl:py-2"
    >
      <div class="col-span-2 min-w-0 xl:col-span-1">
        <h3>
          <button
            :id="id"
            class="flex w-full items-center gap-2 rounded text-left font-semibold hover:text-lavender focus-visible:outline-2 focus-visible:outline-ring"
            :aria-expanded="expanded"
            :aria-controls="expanded ? id + '-details' : undefined"
            @click="expanded = !expanded"
          >
            <ChevronRight
              class="size-4 shrink-0 text-muted-foreground"
              :class="{ 'rotate-90': expanded }"
            />
            <span
              :class="expanded ? 'wrap-anywhere' : 'truncate'"
              :title="job.name"
              >{{ job.name }}</span
            >
          </button>
        </h3>
        <span
          v-if="job.kuma_enabled"
          class="ml-6 flex items-center gap-1 text-xs"
          :class="job.kuma_failed ? 'text-red' : 'text-muted-foreground'"
          :title="
            job.kuma_failed
              ? 'Edit the pipeline to check the Push link and send a test.'
              : 'Uptime Kuma alerts enabled'
          "
          ><Bell class="size-3" /> Kuma{{
            job.kuma_failed ? " · Last alert failed" : ""
          }}</span
        >
      </div>
      <div class="col-span-2 min-w-0 text-xs xl:col-span-1 2xl:text-[13px]">
        <p
          class="text-muted-foreground"
          :class="expanded ? 'wrap-anywhere' : 'truncate'"
          :title="source"
        >
          {{ source }}
        </p>
        <div class="flex items-center gap-1">
          <ArrowRight class="size-3.5 shrink-0 text-muted-foreground" /><span
            class="sr-only"
            >To</span
          ><span
            :class="expanded ? 'wrap-anywhere' : 'truncate'"
            :title="destination"
            >{{ destination }}</span
          >
        </div>
      </div>
      <div class="text-xs">
        <span class="sr-only">Schedule </span>{{ schedule }}
        <div
          v-if="job.next_run && !running"
          class="text-muted-foreground"
          :class="{ 'text-peach': job.retry_count }"
        >
          <template v-if="job.retry_count"
            >Retry {{ job.retry_count }} of 3
          </template>
          <span v-else class="sr-only"
            >{{ job.stream ? "Next poll" : "Next run" }}
          </span>
          <PipelineTime :value="job.next_run" :countdown="!!job.retry_count" />
        </div>
        <div
          v-else-if="paused && status !== 'paused'"
          class="text-muted-foreground"
        >
          Paused
        </div>
      </div>
      <div class="text-xs tabular-nums">
        <span class="text-muted-foreground xl:sr-only">Last run </span>
        <PipelineTime v-if="job.last_run" :value="job.last_run" />
        <span v-else>{{ status === "never run" ? "—" : "Never run" }}</span>
        <p v-if="job.last_rows != null" class="text-muted-foreground">
          {{ job.last_rows.toLocaleString() }}
          {{ job.last_rows === 1 ? "row" : "rows" }}
        </p>
      </div>
      <div>
        <span
          class="inline-flex items-center gap-1.5 text-xs font-medium capitalize"
          :class="{
            'text-green': status === 'succeeded',
            'text-red': status === 'failed',
            'text-lavender': running,
            'text-muted-foreground': status === 'never run',
            'text-peach': status === 'paused',
          }"
          ><span class="size-2 rounded-full bg-current" />{{ status }}</span
        >
        <span
          v-if="status === 'paused' && job.status === 'succeeded'"
          class="block text-xs text-muted-foreground"
          >Last <span>succeeded</span></span
        >
      </div>
      <div class="flex items-center justify-end gap-1">
        <Button
          v-if="job.stream || job.interval_minutes"
          variant="ghost"
          size="sm"
          class="px-2 text-xs"
          :aria-label="
            job.next_run
              ? 'Pause'
              : job.stream
                ? 'Start stream'
                : 'Enable schedule'
          "
          :disabled="busy"
          :aria-disabled="running"
          @click="!running && emit('toggle')"
          >{{
            job.next_run ? "Pause" : job.stream ? "Start" : "Enable"
          }}</Button
        >
        <Button
          variant="outline"
          size="sm"
          class="w-21 text-xs"
          :disabled="busy"
          :aria-disabled="running"
          @click="!running && emit('request', 'run')"
          ><RotateCcw v-if="status === 'failed'" class="size-3" /><Play
            v-else
            class="size-3"
          />{{ status === "failed" ? "Retry" : "Run now" }}</Button
        >
      </div>
    </div>
    <p
      v-if="running && progress?.phase"
      role="status"
      class="px-3 pb-2 text-xs text-lavender xl:pl-9"
    >
      {{ progress.phase }} · {{ progress.seconds }}s elapsed
    </p>
    <p
      v-if="job.last_error && !running"
      class="px-3 pb-2 text-xs wrap-anywhere text-red xl:pl-9"
    >
      {{ job.last_error }}
    </p>
    <div
      :id="id + '-details'"
      v-if="expanded"
      class="space-y-2 border-t bg-muted/30 px-3 py-2 text-xs wrap-anywhere xl:pl-9"
    >
      <div
        v-if="job.stream || job.watermark_column || job.upsert_key"
        class="flex flex-wrap gap-x-5 gap-y-2 text-muted-foreground"
      >
        <span v-if="job.stream"
          >{{ job.stream.topic }} · Partition {{ job.stream.partition }} · Batch
          {{ job.stream.batch_size }} ·
          <span class="text-lavender"
            >Next offset
            {{
              job.next_offset ??
              (job.stream.start === "latest" ? "Latest" : "Earliest")
            }}</span
          ></span
        >
        <span v-if="job.watermark_column"
          >Watermark · {{ job.watermark_column }} ·
          {{ job.watermark ?? "Start" }}</span
        >
        <span v-if="job.upsert_key">Upsert · {{ job.upsert_key }}</span>
      </div>
      <p v-if="job.last_output && job.last_output !== job.target">
        Output · {{ job.last_output }}
      </p>
      <div class="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" @click="emit('history')"
          >History</Button
        >
        <Button
          v-if="!job.stream"
          size="sm"
          variant="outline"
          :disabled="busy"
          @click="emit('inspect')"
          >Review SQL</Button
        >
        <Button
          size="sm"
          variant="ghost"
          :disabled="busy"
          :aria-disabled="running"
          @click="!running && emit('edit', false)"
          >Edit</Button
        >
        <Button
          size="sm"
          variant="ghost"
          :disabled="busy"
          @click="emit('edit', true)"
          >Duplicate</Button
        >
        <Button
          v-if="job.next_offset != null"
          size="sm"
          variant="ghost"
          :disabled="busy"
          :aria-disabled="running"
          @click="!running && emit('request', 'offset')"
          >Reset offset</Button
        >
        <Button
          v-if="job.watermark != null"
          size="sm"
          variant="ghost"
          :disabled="busy"
          :aria-disabled="running"
          @click="!running && emit('request', 'watermark')"
          >Reset watermark</Button
        >
        <StreamMonitor v-if="job.stream" :job="job" />
        <Button
          class="ml-auto text-red"
          size="sm"
          variant="ghost"
          :aria-label="'Delete ' + job.name"
          :disabled="busy"
          @click="emit('request', 'delete')"
          ><Trash2 />Delete</Button
        >
      </div>
    </div>
  </article>
</template>
