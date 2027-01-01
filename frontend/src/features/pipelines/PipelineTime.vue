<script lang="ts">
const formatter = new Intl.RelativeTimeFormat("en")
</script>
<script setup lang="ts">
import { computed, onUnmounted, ref } from "vue"
const { value, countdown = false } = defineProps<{
  value: string
  countdown?: boolean
  end?: boolean
}>()
const now = ref(Date.now())
const timer = setInterval(() => (now.value = Date.now()), 1000)
onUnmounted(() => clearInterval(timer))
const exact = computed(() => new Date(value).toLocaleString())
const relative = computed(() => {
  const seconds = (Date.parse(value) - now.value) / 1000
  if (countdown)
    return seconds > 0 ? "in " + Math.ceil(seconds) + "s" : "· Awaiting worker"
  const n = Math.abs(seconds)
  if (n < 1) return "now"
  const [size, unit] =
    n >= 86400
      ? ([86400, "day"] as const)
      : n >= 3600
        ? ([3600, "hour"] as const)
        : n >= 60
          ? ([60, "minute"] as const)
          : ([1, "second"] as const)
  return formatter.format(Math.round(seconds / size), unit)
})
</script>
<template>
  <time
    :aria-label="relative + ', ' + exact"
    :datetime="value"
    tabindex="0"
    class="group relative rounded-sm outline-offset-2 focus-visible:outline-2 focus-visible:outline-ring"
  >
    {{ relative }}
    <span
      :class="end ? 'right-0' : 'left-0'"
      class="absolute bottom-full z-20 mb-1 hidden w-max rounded-md border bg-popover px-2 py-1 text-xs text-popover-foreground shadow-md group-hover:block group-focus:block"
      >{{ exact }}</span
    >
  </time>
</template>
