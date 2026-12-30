<script setup lang="ts">
import { computed } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { EventsService, type StreamSource } from "@/client"
import Button from "@/components/ui/Button.vue"

const props = defineProps<{ source: string }>()
const stream = defineModel<StreamSource>({ required: true })
const topics = useQuery({
  queryKey: computed(() => ["pipeline-topics", props.source]),
  queryFn: async () =>
    (await EventsService.listTopics({ path: { connector_id: props.source } }))
      .data,
  retry: false,
  gcTime: 0,
})
const partitions = computed(
  () =>
    topics.data.value?.find((t) => t.name === stream.value.topic)?.partitions ??
    [],
)
function selectTopic() {
  stream.value.partition = partitions.value[0] ?? 0
}
</script>
<template>
  <section class="grid min-w-0 gap-3 rounded-lg border bg-muted/30 p-3">
    <div class="flex items-center justify-between">
      <strong>Kafka source</strong
      ><Button type="button" size="sm" variant="ghost" @click="topics.refetch()"
        >Refresh topics</Button
      >
    </div>
    <p v-if="topics.isError.value" role="alert" class="text-red">
      Unable to load topics. Check the connection and read permissions.
    </p>
    <p v-else-if="topics.isPending.value">Loading topics…</p>
    <p v-else-if="!topics.data.value?.length">No readable topics.</p>
    <div class="grid min-w-0 gap-3 sm:grid-cols-2">
      <label class="grid min-w-0 gap-1"
        >Topic<select
          required
          v-model="stream.topic"
          class="h-9 min-w-0 rounded-md border bg-background px-2"
          @change="selectTopic"
        >
          <option value="" disabled>Select topic</option>
          <option
            v-for="topic in topics.data.value"
            :key="topic.name"
            :value="topic.name"
          >
            {{ topic.name }}
          </option>
        </select></label
      >
      <label class="grid gap-1"
        >Partition<select
          required
          v-model="stream.partition"
          class="h-9 rounded-md border bg-background px-2"
        >
          <option v-for="id in partitions" :key="id" :value="id">
            {{ id }}
          </option>
        </select></label
      >
      <label class="grid gap-1"
        >First run<select
          v-model="stream.start"
          class="h-9 rounded-md border bg-background px-2"
        >
          <option value="earliest">Earliest retained</option>
          <option value="latest">New events only</option>
        </select></label
      >
      <label class="grid gap-1"
        >Batch size<input
          type="number"
          required
          min="1"
          max="500"
          v-model.number="stream.batch_size"
          class="h-9 min-w-0 rounded-md border bg-background px-2"
      /></label>
    </div>
    <p class="text-xs text-muted-foreground">
      Up to 500 events or 8 MiB per batch. Use a separate pipeline for each
      partition.
    </p>
    <details class="min-w-0 text-xs">
      <summary class="cursor-pointer text-lavender">
        Destination table schema
      </summary>
      <pre class="mt-2 overflow-auto rounded-md bg-background p-3">
CREATE TABLE kafka_events (
  event_id TEXT PRIMARY KEY,
  topic TEXT, partition_id INTEGER,
  message_offset BIGINT, timestamp_ms BIGINT,
  message_key TEXT, headers TEXT, payload TEXT
);</pre>
    </details>
  </section>
</template>
