<script setup lang="ts">
import { computed, ref } from "vue"
import type { ActivityDay, RunBucket } from "@/client"

const props = defineProps<{ activity: ActivityDay[] | RunBucket[] }>()
const active = ref(0)
const hovered = ref<number>()
const focused = ref<number>()
const selected = computed(() => hovered.value ?? focused.value)
const time = (ms: number) => new Date(ms).toISOString().slice(11, 16)
const bars = computed(() =>
  props.activity.map((d) => {
    const daily = "day" in d
    const date = new Date(daily ? d.day + "T00:00:00Z" : d.started_at)
    const label = daily
      ? date.toLocaleDateString(undefined, {
          weekday: "short",
          timeZone: "UTC",
        })
      : ""
    const period = daily
      ? d.day
      : date.toISOString().slice(0, 10) +
        " " +
        time(+date) +
        "–" +
        time(+date + 3600000)
    const good = d.succeeded ?? 0,
      bad = d.failed ?? 0
    return {
      label,
      good,
      bad,
      total: good + bad,
      detail: period + " UTC · " + good + " succeeded · " + bad + " failed",
    }
  }),
)
const peak = computed(() => Math.max(1, ...bars.value.map((d) => d.total)))
const total = computed(() => bars.value.reduce((sum, d) => sum + d.total, 0))
const failed = computed(() => bars.value.reduce((sum, d) => sum + d.bad, 0))
function move(event: KeyboardEvent, step: number) {
  const bar = event.currentTarget as HTMLElement
  const next = step < 0 ? bar.previousElementSibling : bar.nextElementSibling
  if (next instanceof HTMLElement) next.focus()
}
</script>
<template>
  <div
    class="mt-1 flex flex-col gap-y-1 text-xs tabular-nums sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-x-2"
  >
    <slot :total="total" :failed="failed" />
    <div v-if="total" class="flex items-center gap-3">
      <span v-if="!bars[0]?.label" class="text-muted-foreground">Runs</span>
      <span class="flex items-center gap-1.5"
        ><span class="size-2.5 rounded-sm bg-teal" />{{ total - failed }}
        succeeded</span
      >
      <span class="flex items-center gap-1.5"
        ><span class="striped size-2.5 rounded-sm bg-red" />{{ failed }}
        failed</span
      >
    </div>
  </div>
  <div v-if="total" class="relative mt-auto pt-3">
    <div
      aria-hidden="true"
      class="absolute inset-x-0 top-3 flex h-28 flex-col justify-between"
    >
      <div
        v-for="n in 4"
        :key="n"
        class="border-t border-dashed border-border"
      />
    </div>
    <div
      class="relative flex"
      role="group"
      aria-label="Use left and right arrows to inspect activity"
    >
      <div
        v-for="(d, i) in bars"
        :key="i"
        role="img"
        :aria-label="d.detail"
        :tabindex="i === active ? 0 : -1"
        class="flex h-28 min-w-0 flex-1 flex-col items-center justify-end rounded-sm hover:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring"
        @mouseenter="hovered = i"
        @mouseleave="hovered = undefined"
        @focus="
          hovered = undefined;
          active = focused = i
        "
        @blur="focused = undefined"
        @keydown.left.prevent="move($event, -1)"
        @keydown.right.prevent="move($event, 1)"
        @keydown.esc="hovered = focused = undefined"
      >
        <span v-if="d.label && d.total" class="mb-1 text-xs tabular-nums">{{
          d.total.toLocaleString(undefined, { notation: "compact" })
        }}</span>
        <div
          class="flex w-2/3 max-w-10 flex-col overflow-hidden rounded-t-sm"
          :style="{
            height: d.total ? Math.max(7, (78 * d.total) / peak) + '%' : '2px',
          }"
        >
          <div
            v-if="d.bad"
            class="striped min-h-1 bg-red"
            :style="{ flex: d.bad }"
          />
          <div
            v-if="d.good"
            class="min-h-1 bg-teal"
            :style="{ flex: d.good }"
          />
          <div v-if="!d.total" class="h-full bg-border" />
        </div>
      </div>
    </div>
    <div
      class="mt-2 flex justify-between text-xs text-muted-foreground"
      aria-hidden="true"
    >
      <template v-if="bars[0]?.label"
        ><span v-for="(bar, i) in bars" :key="i" class="flex-1 text-center">{{
          bar.label
        }}</span></template
      >
      <template v-else
        ><span>24h ago</span><span>18h</span><span>12h</span><span>6h</span
        ><span>Now</span></template
      >
    </div>
    <div
      v-if="selected != null"
      aria-hidden="true"
      class="pointer-events-none absolute inset-x-0 top-0 mx-auto w-fit rounded-md bg-foreground px-2 py-1 text-center text-xs text-background shadow"
    >
      {{ bars[selected]?.detail }}
    </div>
  </div>
  <slot v-else name="empty" />
</template>
<style scoped>
.striped {
  background-image: repeating-linear-gradient(
    135deg,
    transparent 0 3px,
    var(--card) 3px 4px
  );
}
</style>
