<script setup lang="ts">
import { computed } from "vue"
import type { ActivityDay } from "@/client"

const props = defineProps<{ activity: ActivityDay[] }>()
const days = computed(() =>
  props.activity.map((d) => {
    const date = new Date(d.day + "T00:00:00Z")
    const good = d.succeeded ?? 0,
      bad = d.failed ?? 0
    return {
      day: d.day,
      label: date.toLocaleDateString(undefined, {
        weekday: "short",
        timeZone: "UTC",
      }),
      good,
      bad,
      total: good + bad,
    }
  }),
)
const peak = computed(() => Math.max(1, ...days.value.map((d) => d.total)))
const total = computed(() => days.value.reduce((sum, d) => sum + d.total, 0))
const failed = computed(() => days.value.reduce((sum, d) => sum + d.bad, 0))
</script>
<template>
  <section class="rounded-xl border bg-card p-5">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h2 class="font-semibold">Query activity</h2>
      <span class="text-xs text-muted-foreground">Last 7 days · UTC</span>
    </div>
    <div class="mt-3 flex items-center gap-4 text-xs text-muted-foreground">
      <span class="flex items-center gap-1.5"
        ><span class="size-2 rounded-full bg-mauve" />{{ total - failed }}
        succeeded</span
      >
      <span class="flex items-center gap-1.5"
        ><span class="size-2 rounded-full bg-red" />{{ failed }} failed</span
      >
    </div>
    <div class="relative mt-5">
      <div
        aria-hidden="true"
        class="absolute inset-x-0 top-0 flex h-28 flex-col justify-between"
      >
        <div
          v-for="n in 4"
          :key="n"
          class="border-t border-dashed border-border"
        />
      </div>
      <div class="relative grid grid-cols-7 gap-1">
        <div
          v-for="d in days"
          :key="d.day"
          class="group flex flex-col items-center"
          :title="d.day + ' · ' + d.good + ' succeeded · ' + d.bad + ' failed'"
          :aria-label="
            d.day + ' · ' + d.good + ' succeeded · ' + d.bad + ' failed'
          "
        >
          <div class="flex h-28 w-full max-w-10 flex-col justify-end">
            <span
              v-if="d.total"
              class="mb-1 text-center text-xs font-medium tabular-nums"
              >{{ d.total }}</span
            >
            <div
              class="flex min-h-0 flex-col overflow-hidden rounded-t-md group-hover:brightness-110"
              :style="{
                height: d.total
                  ? Math.max(5, (78 * d.total) / peak) + '%'
                  : '2px',
              }"
            >
              <div
                v-if="d.bad"
                class="min-h-px bg-red"
                :style="{ flex: d.bad }"
              />
              <div
                v-if="d.good"
                class="min-h-px bg-mauve"
                :style="{ flex: d.good }"
              />
              <div v-if="!d.total" class="h-full bg-muted" />
            </div>
          </div>
          <span class="mt-2 text-xs text-muted-foreground">{{ d.label }}</span>
        </div>
      </div>
      <p
        v-if="!total"
        class="absolute inset-x-0 top-10 mx-auto w-fit rounded-md bg-card px-3 py-1 text-center text-sm text-muted-foreground"
      >
        No queries this week
      </p>
    </div>
  </section>
</template>
