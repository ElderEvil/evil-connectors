<script setup lang="ts">
import type { Event as KafkaEvent } from "@/client"
import Badge from "@/components/ui/Badge.vue"
defineProps<{ messages: KafkaEvent[]; live?: boolean }>()
function format(value: string | null) {
  if (value === null) return "Tombstone"
  if (!/^\s*[[{]/.test(value)) return value
  try {
    return JSON.stringify(
      JSON.parse(value, (_, v) => {
        if (
          typeof v === "number" &&
          Number.isInteger(v) &&
          !Number.isSafeInteger(v)
        )
          throw Error()
        return v
      }),
      null,
      2,
    )
  } catch {
    return value
  }
}
</script>
<template>
  <div class="min-w-0 divide-y rounded-xl border bg-card">
    <details
      v-for="(item, i) in messages"
      :key="item.offset"
      :open="!live && i === 0"
      class="min-w-0"
    >
      <summary
        class="cursor-pointer rounded-lg px-4 py-3 text-sm hover:bg-muted"
      >
        <span class="font-mono text-lavender">#{{ item.offset }}</span>
        <span class="ml-3 break-all font-medium">{{
          item.key ?? "No key"
        }}</span>
        <time
          v-if="item.timestamp_ms !== null"
          class="ml-3 inline-block text-xs text-muted-foreground"
          >{{ new Date(item.timestamp_ms).toLocaleString() }}</time
        >
      </summary>
      <div class="grid min-w-0 gap-2 px-4 pb-4">
        <div class="flex flex-wrap gap-2">
          <span
            v-for="([key, value], index) in item.headers"
            :key="index"
            class="rounded bg-muted px-2 py-1 font-mono text-xs break-all"
            >{{ key }}: {{ value ?? "null" }}</span
          >
        </div>
        <Badge v-if="item.truncated" variant="outline">Truncated preview</Badge>
        <pre
          class="max-h-96 overflow-auto rounded-lg bg-background p-3 text-xs leading-relaxed"
          >{{ format(item.value) }}</pre>
      </div>
    </details>
  </div>
</template>
