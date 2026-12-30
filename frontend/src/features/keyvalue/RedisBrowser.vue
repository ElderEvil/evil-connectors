<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue"
import { useQuery } from "@tanstack/vue-query"
import {
  ChevronLeft,
  ChevronRight,
  Clock3,
  KeyRound,
  RefreshCw,
  Search,
} from "lucide-vue-next"
import {
  RedisService as api,
  type ConnectorPublic,
  type KeyInfo,
} from "@/client"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import Badge from "@/components/ui/Badge.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"

const props = defineProps<{ connector: ConnectorPublic }>()
const path = { connector_id: props.connector.id }
const { showErrorToast, showSuccessToast } = useCustomToast()
const search = ref(""),
  pattern = ref("*"),
  cursor = ref("0"),
  previous = ref<string[]>([])
const selected = ref<string | null>(null),
  seconds = ref("3600"),
  saving = ref(false)
const now = ref(Date.now())
const tick = window.setInterval(() => {
  now.value = Date.now()
}, 1000)
onUnmounted(() => window.clearInterval(tick))

const page = useQuery({
  queryKey: computed(() => [
    "redis-keys",
    path.connector_id,
    pattern.value,
    cursor.value,
  ]),
  queryFn: async () =>
    (
      await api.scanKeys({
        path,
        query: { cursor: cursor.value, pattern: pattern.value },
      })
    ).data,
  gcTime: 0,
  retry: false,
})
const detail = useQuery({
  queryKey: computed(() => [
    "redis-preview",
    path.connector_id,
    selected.value,
  ]),
  enabled: computed(() => selected.value !== null),
  queryFn: async () =>
    (await api.previewKey({ path, body: { key: selected.value! } })).data,
  gcTime: 0,
  retry: false,
})
const preview = computed(() => detail.data.value)
const groups = computed(() => {
  const grouped = new Map<string, KeyInfo[]>()
  for (const key of page.data.value?.keys ?? []) {
    const split = key.name.indexOf(":")
    const prefix = !key.binary && split > 0 ? key.name.slice(0, split + 1) : ""
    const bucket = grouped.get(prefix) ?? []
    bucket.push(key)
    grouped.set(prefix, bucket)
  }
  return Array.from(grouped, ([prefix, keys]) => ({
    prefix,
    keys: keys.sort((a, b) => a.name.localeCompare(b.name)),
  })).sort((a, b) => a.prefix.localeCompare(b.prefix))
})
function ttl(ms: number | null, at: number) {
  if (ms === null) return "Persistent"
  const left = Math.ceil((ms + at - now.value) / 1000)
  if (left <= 0) return "Expired"
  const days = Math.floor(left / 86400)
  return (
    (days ? days + "d " : "") +
    [Math.floor(left / 3600) % 24, Math.floor(left / 60) % 60, left % 60]
      .map((v) => String(v).padStart(2, "0"))
      .join(":")
  )
}
const remaining = computed(() =>
  preview.value ? ttl(preview.value.ttl_ms, detail.dataUpdatedAt.value) : "",
)
watch(remaining, (s) => {
  if (s === "Expired") void detail.refetch()
})
function scan() {
  previous.value = []
  selected.value = null
  const next = search.value || "*"
  if (cursor.value === "0" && pattern.value === next) void page.refetch()
  pattern.value = next
  cursor.value = "0"
}
function move(forward: boolean) {
  if (forward) {
    const next = page.data.value?.cursor
    if (!next) return
    previous.value.push(cursor.value)
    cursor.value = next
  } else cursor.value = previous.value.pop() ?? "0"
  selected.value = null
}
function refresh() {
  void page.refetch()
  if (selected.value !== null) void detail.refetch()
}
async function changeExpiry(duration: number | null) {
  const target = preview.value
  if (!target || saving.value || !props.connector.can_write) return
  const action =
    duration === null
      ? "Remove expiry from"
      : `Expire after ${duration} seconds and automatically delete`
  if (!window.confirm(`${action} “${target.name}”?`)) return
  saving.value = true
  try {
    await api.setExpiry({ path, body: { key: target.key, seconds: duration } })
    showSuccessToast(duration === null ? "Expiry removed" : "Expiry updated")
  } catch (e) {
    handleError(showErrorToast, e)
  } finally {
    saving.value = false
    refresh()
  }
}
</script>
<template>
  <div
    class="grid min-w-0 items-start gap-5 lg:grid-cols-[minmax(310px,2fr)_minmax(0,3fr)]"
  >
    <section class="min-w-0 overflow-hidden rounded-xl border bg-card">
      <header class="space-y-3 p-4">
        <div class="flex items-center justify-between">
          <h2 class="flex items-center gap-2 font-semibold">
            <KeyRound class="size-4 text-lavender" />Keys
            <Badge variant="outline">{{
              page.data.value?.keys.length ?? 0
            }}</Badge>
          </h2>
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label="Refresh keys"
            :disabled="page.isFetching.value"
            @click="refresh"
            ><RefreshCw
              class="size-4"
              :class="{ 'animate-spin': page.isFetching.value }"
          /></Button>
        </div>
        <form class="flex items-center gap-2" @submit.prevent="scan">
          <Input
            v-model="search"
            type="search"
            maxlength="256"
            aria-label="Key pattern"
            placeholder="Match keys, e.g. orders:*"
          /><Button type="submit" size="icon-sm" aria-label="Search keys"
            ><Search
          /></Button>
        </form>
        <p class="text-xs text-muted-foreground">
          Use * for any text and ? for one character.
        </p>
      </header>
      <div class="max-h-[45vh] overflow-auto border-y lg:max-h-[58vh]">
        <p v-if="page.isPending.value" class="p-4 text-sm">Scanning…</p>
        <p
          v-else-if="page.isError.value"
          role="alert"
          class="p-4 text-sm text-red"
        >
          Could not scan keys. Check access or narrow the pattern.
        </p>
        <p v-else-if="!groups.length" class="p-4 text-sm text-muted-foreground">
          No matching keys on this page.
          {{
            page.data.value?.cursor
              ? "Continue to the next page."
              : "Scan complete."
          }}
        </p>
        <details v-for="group in groups" :key="group.prefix" open>
          <summary
            class="cursor-pointer truncate bg-muted/50 px-4 py-2 font-mono text-xs text-lavender"
          >
            {{ group.prefix || "Ungrouped" }} · {{ group.keys.length }}
          </summary>
          <button
            v-for="entry in group.keys"
            :key="entry.key"
            type="button"
            :aria-pressed="entry.key === selected"
            :title="entry.name"
            class="flex w-full items-center gap-2 px-4 py-3 text-left hover:bg-muted aria-pressed:bg-accent"
            @click="selected = entry.key"
          >
            <span class="min-w-0 flex-1 truncate font-mono text-sm">{{
              entry.name || "(empty key)"
            }}</span>
            <span class="text-xs text-teal">{{ entry.kind }}</span>
            <span class="text-xs tabular-nums text-muted-foreground">{{
              ttl(entry.ttl_ms, page.dataUpdatedAt.value)
            }}</span>
          </button>
        </details>
      </div>
      <footer
        class="flex items-center justify-between p-3 text-xs text-muted-foreground"
      >
        <Button
          size="sm"
          variant="ghost"
          :disabled="!previous.length || page.isFetching.value"
          @click="move(false)"
          ><ChevronLeft />Previous</Button
        >
        Page {{ previous.length + 1 }}
        <Button
          size="sm"
          variant="ghost"
          :disabled="!page.data.value?.cursor || page.isFetching.value"
          @click="move(true)"
          >Next<ChevronRight
        /></Button>
      </footer>
    </section>
    <section class="min-w-0 space-y-5 rounded-xl border bg-card p-5">
      <div v-if="selected === null" class="py-10 text-center">
        <KeyRound class="mx-auto mb-3 size-7 text-lavender" />
        <h2 class="font-semibold">Select a key</h2>
        <p class="mt-2 text-sm text-muted-foreground">
          Inspect its value, type and time to live.
        </p>
      </div>
      <p v-else-if="detail.isPending.value">Loading preview…</p>
      <p
        v-else-if="detail.isError.value || remaining === 'Expired'"
        role="alert"
        class="text-sm text-peach"
      >
        Key unavailable. It may have expired. Refresh keys to check again.
      </p>
      <template v-else-if="preview">
        <header class="space-y-2">
          <h2 class="font-mono font-semibold break-all">
            {{ preview.name || "(empty key)" }}
          </h2>
          <div class="flex flex-wrap items-center gap-2">
            <Badge variant="outline">{{ preview.kind }}</Badge
            ><Badge v-if="preview.binary" variant="outline">Binary key</Badge
            ><Clock3 class="size-4 text-muted-foreground" /><span
              class="text-sm tabular-nums"
              >{{ remaining }}</span
            >
          </div>
        </header>
        <div class="max-h-[48vh] overflow-auto rounded-lg border">
          <table class="w-full table-fixed text-left text-sm">
            <thead class="sticky top-0 bg-muted">
              <tr>
                <th
                  v-for="c in preview.columns"
                  :key="c"
                  class="px-3 py-2 font-medium"
                >
                  {{ c }}
                </th>
              </tr>
            </thead>
            <tbody class="divide-y">
              <tr v-for="(row, i) in preview.rows" :key="i">
                <td
                  v-for="(v, j) in row"
                  :key="j"
                  class="p-3 align-top font-mono text-xs whitespace-pre-wrap break-all"
                >
                  {{ v }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="preview.truncated" class="text-xs text-peach">
          Partial preview · up to 32 rows and 1,024 bytes per cell.
        </p>
        <form
          v-if="connector.can_write"
          class="flex flex-wrap items-end gap-2 border-t pt-4"
          @submit.prevent="changeExpiry(Number(seconds))"
        >
          <label class="grid gap-2 text-xs"
            >TTL in seconds<Input
              v-model="seconds"
              type="number"
              required
              min="1"
              max="2147483647"
              step="1"
              class="w-36"
          /></label>
          <Button type="submit" :disabled="saving">Set expiry</Button>
          <Button
            v-if="preview.ttl_ms !== null"
            type="button"
            variant="outline"
            :disabled="saving"
            @click="changeExpiry(null)"
            >Remove expiry</Button
          >
        </form>
        <p v-else class="text-xs text-muted-foreground">Read-only access</p>
      </template>
    </section>
  </div>
</template>
