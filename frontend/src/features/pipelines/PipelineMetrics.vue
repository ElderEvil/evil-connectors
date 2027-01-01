<script setup lang="ts">
import { computed, ref } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { PipelinesService, type RunBucket } from "@/client"
import { useAuth } from "@/stores/auth"

const props = defineProps<{ pid?: string; compact?: boolean }>()
const { user } = useAuth()
const windows = ["1h", "24h", "7d"] as const
const period = ref<(typeof windows)[number]>("24h")
const selected = ref<number>()
const { data, isError } = useQuery({
  queryKey: computed(() => [
    "pipeline-metrics",
    user.value?.id,
    props.pid,
    period.value,
  ]),
  queryFn: async () =>
    (
      await PipelinesService.pipelineMetrics({
        query: { pid: props.pid, window: period.value },
      })
    ).data,
  refetchInterval: 15000,
  gcTime: 0,
})
const buckets = computed(() => data.value?.buckets ?? [])
const interval = computed(() => data.value?.interval_minutes ?? 1)
const total = computed(() =>
  buckets.value.reduce(
    (a, b) => ({
      rows: a.rows + (b.rows ?? 0),
      succeeded: a.succeeded + (b.succeeded ?? 0),
      failed: a.failed + (b.failed ?? 0),
      duration_ms: a.duration_ms + (b.duration_ms ?? 0),
      timed_runs: a.timed_runs + (b.timed_runs ?? 0),
    }),
    { rows: 0, succeeded: 0, failed: 0, duration_ms: 0, timed_runs: 0 },
  ),
)
const current = computed(() =>
  selected.value == null ? undefined : buckets.value[selected.value],
)
const range = computed(() => {
  const b = current.value
  if (!b) return "Last " + period.value
  const start = new Date(b.started_at)
  const end = new Date(+start + interval.value * 60000)
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).formatRange(start, end)
})
function measures(b: Omit<RunBucket, "started_at">, minutes: number) {
  const runs = (b.succeeded ?? 0) + (b.failed ?? 0)
  return [
    (b.rows ?? 0) / minutes,
    b.timed_runs ? (b.duration_ms ?? 0) / b.timed_runs : null,
    runs ? (100 * (b.succeeded ?? 0)) / runs : null,
    b.failed ?? 0,
  ]
}
const labels = [
  ["Rows / min", "text-teal"],
  ["Avg duration", "text-lavender"],
  ["Success rate", "text-green"],
  ["Failures", "text-red"],
] as const
function format(n: number | null | undefined, i: number) {
  if (n == null) return "—"
  if (i === 1)
    return n >= 1000 ? (n / 1000).toFixed(2) + " s" : Math.round(n) + " ms"
  if (i === 2)
    return n > 99.9 && n < 100 ? ">99.9%" : Number(n.toFixed(1)) + "%"
  if (n > 0 && n < 0.01) return "<0.01"
  return n.toLocaleString(undefined, { maximumFractionDigits: 2 })
}
const count = computed(
  () =>
    (current.value?.succeeded ?? total.value.succeeded) +
    (current.value?.failed ?? total.value.failed),
)
const charts = computed(() => {
  const values = measures(
    current.value ?? total.value,
    interval.value * (current.value ? 1 : buckets.value.length),
  )
  const series = buckets.value.map((b) => measures(b, interval.value))
  return labels.map(([label, color], i) => {
    const bars = series.map((row) => row[i] ?? 0)
    const max = i === 2 ? 100 : Math.max(...bars) || 1
    return {
      label,
      color,
      value: format(values[i], i),
      bars: bars.map((v) => (v / max) * 100),
    }
  })
})
function inspect(event: PointerEvent) {
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  selected.value = Math.max(
    0,
    Math.min(
      buckets.value.length - 1,
      Math.floor(
        ((event.clientX - rect.left) / rect.width) * buckets.value.length,
      ),
    ),
  )
}
</script>
<template>
  <section
    v-if="data && (!compact || total.succeeded + total.failed)"
    aria-label="Pipeline activity"
    class="min-w-0 text-sm tabular-nums"
    :class="
      total.succeeded + total.failed
        ? 'rounded-xl border bg-card px-3 py-2'
        : 'border-t pt-2'
    "
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <span
        v-if="total.succeeded + total.failed"
        class="text-xs text-muted-foreground"
        >{{ range }} · {{ count }} {{ count === 1 ? "run" : "runs" }} ·
        {{ (current?.rows ?? total.rows).toLocaleString() }} rows</span
      >
      <span v-else class="text-xs text-muted-foreground"
        >No completed runs in the last {{ period }}.</span
      >
      <div v-if="!compact" class="flex gap-1 rounded-lg bg-muted p-1">
        <button
          v-for="w in windows"
          :key="w"
          type="button"
          class="rounded-md px-3 py-1 text-xs font-medium hover:text-lavender"
          :class="{ 'bg-background text-lavender shadow-sm': period === w }"
          :aria-pressed="period === w"
          @click="
            period = w;
            selected = undefined
          "
        >
          {{ w }}
        </button>
      </div>
    </div>
    <div
      v-if="total.succeeded + total.failed"
      class="mt-2 grid grid-cols-2 gap-4 sm:grid-cols-4 lg:gap-x-8"
    >
      <div
        v-for="chart in charts"
        :key="chart.label"
        class="grid min-w-0 grid-cols-[1fr_auto] items-center gap-x-1"
      >
        <div class="text-xs text-muted-foreground">{{ chart.label }}</div>
        <div
          class="break-all font-semibold"
          :class="[chart.color, compact ? '' : 'text-base']"
        >
          {{ chart.value }}
        </div>
        <div
          class="col-span-2 relative mt-1 focus-within:ring-1 flex items-end gap-px border-b"
          :class="[chart.color, compact ? 'h-5' : 'h-9']"
          @pointermove="inspect"
          @pointerdown="inspect"
          @pointerleave="selected = undefined"
        >
          <span
            v-for="(height, index) in chart.bars"
            :key="index"
            class="flex-1 rounded-t-sm bg-current"
            :class="
              selected === index
                ? 'opacity-100'
                : height
                  ? 'opacity-70'
                  : 'opacity-15'
            "
            :style="{ height: height + '%', minHeight: height ? '3px' : '1px' }"
          />
          <input
            type="range"
            class="absolute inset-0 h-full w-full cursor-crosshair opacity-0"
            min="0"
            :max="buckets.length - 1"
            :value="selected ?? buckets.length - 1"
            :aria-label="'Inspect ' + chart.label"
            :aria-valuetext="range + ' ' + chart.value"
            @input="
              selected = ($event.target as HTMLInputElement).valueAsNumber
            "
            @blur="selected = undefined"
            @keydown.esc.stop="selected = undefined"
          />
        </div>
      </div>
    </div>
  </section>
  <p v-else-if="isError" class="text-sm text-muted-foreground">
    Pipeline metrics unavailable
  </p>
</template>
