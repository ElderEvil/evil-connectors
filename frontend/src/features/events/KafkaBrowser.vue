<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { Layers, RefreshCw } from "lucide-vue-next"
import { EventsService as api, type ConnectorPublic } from "@/client"
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import { extractErrorMessage } from "@/utils"

const props = defineProps<{ connector: ConnectorPublic }>()
const path = { connector_id: props.connector.id }
const options = { retry: false, gcTime: 0, refetchOnWindowFocus: false }
const root = ["kafka", path.connector_id, props.connector.updated_at]
const search = ref(""),
  name = ref(""),
  partition = ref(0),
  start = ref("latest"),
  draft = ref(""),
  group = ref("")
const history = ref<string[]>([])
const topics = useQuery({
  ...options,
  queryKey: [...root, "topics"],
  queryFn: async () => (await api.listTopics({ path })).data,
})
const visible = computed(() =>
  topics.data.value?.filter((t) =>
    t.name.toLowerCase().includes(search.value.toLowerCase()),
  ),
)
const current = computed(() =>
  topics.data.value?.find((t) => t.name === name.value),
)
function reset() {
  history.value = []
  draft.value = ""
  start.value = "latest"
}
watch(
  topics.data,
  (list) => {
    if (!list?.some((t) => t.name === name.value))
      name.value = list?.[0]?.name ?? ""
  },
  { immediate: true },
)
watch(
  current,
  (topic, old) => {
    if (
      topic?.name !== old?.name ||
      !topic?.partitions.includes(partition.value)
    ) {
      partition.value = topic?.partitions[0] ?? 0
      reset()
    }
  },
  { immediate: true },
)
const selection = computed(() => ({
  topic: name.value,
  partition: partition.value,
}))
const enabled = computed(
  () => !!current.value?.partitions.includes(partition.value),
)
const page = useQuery({
  ...options,
  queryKey: computed(() => [...root, "messages", selection.value, start.value]),
  enabled,
  queryFn: async () =>
    (
      await api.browseMessages({
        path,
        query: { ...selection.value, start: start.value },
      })
    ).data,
})
const data = page.data
const groups = useQuery({
  ...options,
  queryKey: [...root, "groups"],
  queryFn: async () => (await api.listConsumerGroups({ path })).data,
})
watch(groups.data, (list) => {
  if (!list?.includes(group.value)) group.value = ""
})
const lag = useQuery({
  ...options,
  queryKey: computed(() => [...root, "lag", selection.value, group.value]),
  enabled: computed(() => enabled.value && !!group.value),
  queryFn: async () =>
    (
      await api.consumerLag({
        path,
        query: { ...selection.value, group: group.value },
      })
    ).data,
})
function go(value: string) {
  if (value === start.value) void page.refetch()
  history.value = []
  start.value = value
}
function next() {
  if (!data.value?.next_offset) return
  history.value.push(start.value)
  start.value = data.value.next_offset
}
function refresh() {
  void topics.refetch()
  void groups.refetch()
  if (enabled.value) void page.refetch()
  if (enabled.value && group.value) void lag.refetch()
}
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
  <div
    class="grid min-w-0 items-start gap-5 lg:grid-cols-[260px_minmax(0,1fr)]"
  >
    <aside class="grid min-w-0 gap-3 rounded-xl border bg-card p-4">
      <div class="flex items-center gap-2">
        <Layers class="size-4 text-lavender" />
        <h2 class="text-sm font-semibold">Topics</h2>
        <Badge variant="outline">{{ topics.data.value?.length ?? 0 }}</Badge>
        <Button
          variant="ghost"
          size="icon-sm"
          class="ml-auto"
          aria-label="Refresh Kafka"
          @click="refresh"
          ><RefreshCw
            class="size-4"
            :class="{
              'animate-spin': topics.isFetching.value || page.isFetching.value,
            }"
        /></Button>
      </div>
      <Input
        v-model="search"
        placeholder="Filter topics…"
        aria-label="Filter topics"
      />
      <Alert v-if="topics.error.value" variant="destructive">{{
        extractErrorMessage(topics.error.value)
      }}</Alert>
      <p v-else-if="!visible?.length" class="text-sm text-muted-foreground">
        {{
          topics.isPending.value
            ? "Loading topics…"
            : search
              ? "No matching topics"
              : "No topics found"
        }}
      </p>
      <div class="grid max-h-48 min-w-0 gap-1 overflow-auto lg:max-h-[50vh]">
        <button
          v-for="topic in visible"
          :key="topic.name"
          class="flex min-w-0 items-center justify-between gap-2 rounded-md px-2 py-2 text-sm hover:bg-muted"
          :class="{ 'bg-primary/10 text-primary': topic.name === name }"
          :aria-pressed="topic.name === name"
          :aria-label="topic.name"
          @click="name = topic.name"
        >
          <span class="truncate" :title="topic.name">{{ topic.name }}</span
          ><span class="text-xs text-muted-foreground"
            >{{ topic.partitions.length }}P</span
          >
        </button>
      </div>
    </aside>
    <section v-if="current" class="grid min-w-0 gap-4">
      <div class="flex flex-wrap items-center gap-3">
        <h2 class="min-w-0 truncate font-semibold" :title="name">{{ name }}</h2>
        <select
          v-model="partition"
          aria-label="Partition"
          class="h-9 rounded-md border bg-background px-2 text-sm"
          @change="reset"
        >
          <option v-for="id in current.partitions" :key="id" :value="id">
            Partition {{ id }}
          </option>
        </select>
        <Badge variant="outline" class="ml-auto">Read-only</Badge>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <Button
          v-for="mode in ['earliest', 'latest']"
          :key="mode"
          size="sm"
          :variant="start === mode ? 'secondary' : 'outline'"
          class="capitalize"
          @click="go(mode)"
          >{{ mode === "earliest" ? "Earliest" : "Latest" }}</Button
        >
        <form class="flex items-center gap-2" @submit.prevent="go(draft)">
          <Input
            v-model="draft"
            aria-label="Offset"
            placeholder="Offset"
            class="h-8 w-28"
            inputmode="numeric"
            pattern="[0-9]{1,19}"
            required
          /><Button size="sm" variant="outline" type="submit">Go</Button>
        </form>
        <span v-if="data" class="ml-auto text-xs text-muted-foreground"
          >Earliest {{ data.earliest }} · End {{ data.end }}</span
        >
      </div>
      <div
        class="flex min-w-0 flex-wrap items-center gap-3 rounded-lg border bg-card p-3 text-sm"
      >
        <select
          v-model="group"
          aria-label="Consumer group"
          class="h-8 min-w-0 max-w-full rounded-md border bg-background px-2"
        >
          <option value="">Consumer group</option>
          <option v-for="id in groups.data.value" :key="id" :value="id">
            {{ id }}
          </option>
        </select>
        <span
          v-if="groups.error.value || lag.error.value"
          class="text-destructive"
          >{{
            extractErrorMessage(groups.error.value ?? lag.error.value)
          }}</span
        >
        <span v-else-if="group && lag.data.value" class="text-muted-foreground"
          >Committed {{ lag.data.value.committed ?? "—" }} · End
          {{ lag.data.value.end }} ·
          <strong class="text-lavender"
            >Lag {{ lag.data.value.lag ?? "—" }}</strong
          ></span
        >
        <span v-else class="text-xs text-muted-foreground">{{
          groups.isFetching.value || group
            ? "Loading…"
            : groups.data.value?.length
              ? "Select a group to inspect partition lag"
              : "No consumer groups found"
        }}</span>
      </div>
      <Alert v-if="page.error.value" variant="destructive">{{
        extractErrorMessage(page.error.value)
      }}</Alert>
      <p v-else-if="!data" class="text-sm text-muted-foreground">
        Loading messages…
      </p>
      <template v-else>
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="mr-auto text-sm font-semibold">
            Messages ({{ data.messages.length }})
          </h3>
          <Button
            variant="outline"
            size="sm"
            :disabled="!history.length"
            @click="start = history.pop() ?? 'latest'"
            >Previous</Button
          >
          <Button
            variant="outline"
            size="sm"
            :disabled="!data.next_offset"
            @click="next"
            >Next</Button
          >
        </div>
        <p v-if="!data.messages.length" class="text-sm text-muted-foreground">
          No messages at this offset.
        </p>
        <div v-else class="min-w-0 divide-y rounded-xl border bg-card">
          <details
            v-for="(item, i) in data.messages"
            :key="item.offset"
            :open="i === 0"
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
              <Badge v-if="item.truncated" variant="outline"
                >Truncated preview</Badge
              >
              <pre
                class="max-h-96 overflow-auto rounded-lg bg-background p-3 text-xs leading-relaxed"
                >{{ format(item.value) }}</pre>
            </div>
          </details>
        </div>
      </template>
    </section>
  </div>
</template>
