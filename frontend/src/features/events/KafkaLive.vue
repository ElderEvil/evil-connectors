<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from "vue"
import { Pause, Play, Radio } from "lucide-vue-next"
import type { Event as KafkaEvent } from "@/client"
import Alert from "@/components/ui/Alert.vue"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import MessageList from "./MessageList.vue"

const props = defineProps<{
  connectorId: string
  topic: string
  partition: number
}>()
type Frame = { next_offset: string; messages: KafkaEvent[] }
const state = ref<
  "Connecting" | "Live" | "Paused" | "Disconnected" | "Expired" | "Denied"
>("Connecting")
const messages = shallowRef<KafkaEvent[]>([])
const filter = ref("")
const cursor = ref<string>()
const rate = ref(0)
const limit = 200
let socket: WebSocket | undefined
let arrivals: { time: number; count: number }[] = []
const visible = computed(() => {
  const needle = filter.value.trim().toLowerCase()
  if (!needle) return messages.value
  return messages.value.filter((item) =>
    [item.key, item.value, ...item.headers.flat()].some((part) =>
      part?.toLowerCase().includes(needle),
    ),
  )
})
function disconnect() {
  const old = socket
  socket = undefined
  old?.close()
  arrivals = []
  rate.value = 0
}
function pause() {
  disconnect()
  state.value = "Paused"
}
function connect() {
  disconnect()
  if (state.value === "Expired") {
    cursor.value = undefined
    messages.value = []
  }
  const token = localStorage.getItem("access_token")
  if (!token) {
    messages.value = []
    state.value = "Denied"
    return
  }
  state.value = "Connecting"
  const url = new URL(
    `/api/v1/connectors/${props.connectorId}/kafka/live`,
    new URL(import.meta.env.VITE_API_URL || "/", window.location.origin),
  )
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:"
  const client = new WebSocket(url)
  socket = client
  client.onopen = () => {
    if (socket !== client) return
    client.send(token)
    client.send(
      JSON.stringify({
        topic: props.topic,
        partition: props.partition,
        offset: cursor.value,
      }),
    )
  }
  client.onmessage = ({ data }) => {
    if (socket !== client) return
    const frame: Frame = JSON.parse(data)
    state.value = "Live"
    cursor.value = frame.next_offset
    if (frame.messages.length)
      messages.value = [...frame.messages.reverse(), ...messages.value].slice(
        0,
        limit,
      )
    const time = performance.now()
    arrivals = arrivals.filter((t) => t.time > time - 5000)
    arrivals.push({ time, count: frame.messages.length })
    rate.value = arrivals.reduce((sum, t) => sum + t.count, 0) / 5
    if (client.readyState === WebSocket.OPEN) client.send("next")
  }
  client.onclose = ({ code }) => {
    if (socket !== client) return
    disconnect()
    if (code === 1008) {
      messages.value = []
      state.value = "Denied"
    } else state.value = code === 4009 ? "Expired" : "Disconnected"
  }
}
onMounted(connect)
onUnmounted(disconnect)
</script>
<template>
  <div class="grid min-w-0 gap-4">
    <div class="grid min-w-0 gap-3 rounded-xl border bg-card p-4">
      <div class="flex flex-wrap items-center gap-3 text-sm">
        <span class="flex items-center gap-2 font-semibold" role="status"
          ><Radio
            class="size-4"
            :class="state === 'Live' ? 'text-green' : 'text-muted-foreground'"
          />{{ state }}</span
        >
        <span
          class="font-mono text-lavender"
          title="Messages received in the last five seconds, divided by five"
          >{{ rate.toFixed(1) }} msg/s</span
        >
        <span
          v-if="cursor"
          class="order-last basis-full text-xs text-muted-foreground sm:order-none sm:basis-auto"
          >Next offset {{ cursor }}</span
        >
        <Button
          v-if="state === 'Live' || state === 'Connecting'"
          size="sm"
          variant="outline"
          class="ml-auto"
          :disabled="state === 'Connecting'"
          @click="pause"
          ><Pause class="size-4" />Pause</Button
        >
        <Button
          v-else-if="state !== 'Denied'"
          size="sm"
          variant="outline"
          class="ml-auto"
          @click="connect"
          ><Play class="size-4" />{{
            state === "Expired"
              ? "Start at end"
              : state === "Paused"
                ? "Resume"
                : "Reconnect"
          }}</Button
        >
      </div>
      <Input
        v-model="filter"
        aria-label="Filter messages"
        placeholder="Filter by key, header or value…"
      />
      <div
        class="flex flex-wrap justify-between gap-1 text-xs text-muted-foreground"
      >
        <span>{{ visible.length }} of {{ messages.length }} messages</span
        ><span>Newest {{ limit }} · 5s average before filtering</span>
      </div>
    </div>
    <Alert v-if="state === 'Denied'" variant="destructive"
      >Live access ended. Check your session and connector permissions.</Alert
    >
    <Alert v-else-if="state === 'Expired'"
      >The saved offset is no longer available. Start at the end to follow new
      messages.</Alert
    >
    <Alert v-else-if="state === 'Disconnected'" variant="destructive"
      >Connection lost. Reconnect to continue from the last received
      offset.</Alert
    >
    <MessageList v-if="visible.length" :messages="visible" live />
    <p v-else-if="messages.length" class="text-sm text-muted-foreground">
      No matching messages.
    </p>
    <p v-else-if="state === 'Live'" class="text-sm text-muted-foreground">
      Waiting for new messages on {{ topic }}, partition {{ partition }}…
    </p>
  </div>
</template>
