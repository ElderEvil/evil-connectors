<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useQuery } from "@tanstack/vue-query"
import {
  Braces,
  ChevronLeft,
  ChevronRight,
  Copy,
  Layers,
  RefreshCw,
  Search,
} from "lucide-vue-next"
import { DocumentsService as api, type ConnectorPublic } from "@/client"
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import Textarea from "@/components/ui/Textarea.vue"
import useCustomToast from "@/composables/useCustomToast"
import { extractErrorMessage } from "@/utils"

const props = defineProps<{ connector: ConnectorPublic }>()
const path = { connector_id: props.connector.id }
const { showSuccessToast, showErrorToast } = useCustomToast()
const search = ref(""),
  collection = ref(""),
  draft = ref(""),
  filter = ref("{}"),
  offset = ref(0)
const limit = 20
const collections = useQuery({
  queryKey: ["mongo-collections", path.connector_id],
  queryFn: async () => (await api.listCollections({ path })).data,
  retry: false,
  gcTime: 0,
})
const names = computed(() => collections.data.value ?? [])
const visible = computed(() =>
  names.value.filter((name) =>
    name.toLowerCase().includes(search.value.trim().toLowerCase()),
  ),
)
watch(
  names,
  (values) => {
    if (!values.includes(collection.value)) select(values[0] ?? "")
  },
  { immediate: true },
)
const page = useQuery({
  queryKey: computed(() => [
    "mongo-documents",
    path.connector_id,
    collection.value,
    filter.value,
    offset.value,
  ]),
  enabled: computed(() => !!collection.value),
  queryFn: async () =>
    (
      await api.findDocuments({
        path,
        body: {
          collection: collection.value,
          filter_json: filter.value,
          offset: offset.value,
          limit,
        },
      })
    ).data,
  retry: false,
  gcTime: 0,
  refetchOnWindowFocus: false,
})
const rows = computed(() => page.data.value?.documents ?? [])
function select(name: string) {
  collection.value = name
  draft.value = ""
  filter.value = "{}"
  offset.value = 0
}
function apply() {
  const value = draft.value.trim() || "{}"
  if (filter.value === value && offset.value === 0) void page.refetch()
  filter.value = value
  offset.value = 0
}
function refresh() {
  void collections.refetch()
  if (collection.value) void page.refetch()
}
function summary(content: string, truncated: boolean) {
  if (truncated) return "Large document · limited preview"
  const data = JSON.parse(content) as Record<string, unknown>
  const fields = Object.entries(data).filter(
    ([key, value]) =>
      key !== "_id" &&
      (typeof value === "string" ||
        typeof value === "boolean" ||
        Number.isSafeInteger(value)),
  )
  const id = data._id
  if (fields.length === 0) return "_id: " + JSON.stringify(id)
  return fields
    .slice(0, 3)
    .map(([key, value]) => key + ": " + String(value))
    .join("  ·  ")
}
async function copy(content: string) {
  try {
    await navigator.clipboard.writeText(content)
    showSuccessToast("Document copied")
  } catch {
    showErrorToast("Could not copy document")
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
        <h2 class="text-sm font-semibold">Collections</h2>
        <Badge variant="outline">{{ names.length }}</Badge>
        <Button
          variant="ghost"
          size="icon-sm"
          class="ml-auto"
          aria-label="Refresh collections and documents"
          @click="refresh"
          ><RefreshCw class="size-4"
        /></Button>
      </div>
      <Input
        v-model="search"
        placeholder="Filter collections…"
        aria-label="Filter collections"
      />
      <p
        v-if="collections.isPending.value"
        class="text-sm text-muted-foreground"
      >
        Loading collections…
      </p>
      <Alert v-else-if="collections.error.value" variant="destructive">{{
        extractErrorMessage(collections.error.value)
      }}</Alert>
      <p v-else-if="!visible.length" class="text-sm text-muted-foreground">
        {{ names.length ? "No matching collections" : "No collections found" }}
      </p>
      <div
        v-else
        class="grid max-h-48 min-w-0 gap-1 overflow-y-auto lg:max-h-[55vh]"
      >
        <button
          v-for="name in visible"
          :key="name"
          :aria-pressed="name === collection"
          class="flex min-w-0 items-center gap-2 rounded-md px-2 py-2 text-sm hover:bg-sidebar-accent"
          :class="{
            'bg-sidebar-accent font-medium text-sidebar-accent-foreground':
              name === collection,
          }"
          @click="select(name)"
        >
          <Braces class="size-4 shrink-0 text-mauve" /><span
            class="truncate"
            :title="name"
            >{{ name }}</span
          >
        </button>
      </div>
    </aside>
    <section v-if="collection" class="min-w-0 space-y-4">
      <div class="flex items-center gap-2">
        <h2 class="truncate font-mono font-semibold" :title="collection">
          {{ collection }}
        </h2>
        <Badge variant="outline">Read-only</Badge>
      </div>
      <form class="grid min-w-0 gap-2" @submit.prevent="apply">
        <label for="mongo-filter" class="text-sm font-medium"
          >JSON filter</label
        >
        <Textarea
          id="mongo-filter"
          v-model="draft"
          maxlength="4096"
          :rows="2"
          class="min-h-16 font-mono text-sm"
          placeholder='{"status": "paid"}'
          @keydown.ctrl.enter.prevent="apply"
          @keydown.meta.enter.prevent="apply"
        />
        <div class="flex flex-wrap items-center gap-2">
          <p class="min-w-0 flex-1 basis-56 text-xs text-muted-foreground">
            Use dotted paths, comparisons, $in, $exists or $oid.
          </p>
          <div class="ml-auto flex gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              @click="
                draft = '';
                apply()
              "
              >Clear</Button
            >
            <Button type="submit" size="sm" :disabled="page.isFetching.value"
              ><Search />Find</Button
            >
          </div>
        </div>
      </form>
      <div
        class="flex flex-wrap items-center justify-between gap-2 border-t pt-3"
      >
        <p class="text-xs text-muted-foreground">
          {{
            rows.length
              ? `Documents ${offset + 1}–${offset + rows.length}`
              : "Documents"
          }}
          · by _id
        </p>
        <div class="flex gap-1">
          <Button
            size="sm"
            variant="ghost"
            :disabled="!offset || page.isFetching.value"
            @click="offset -= limit"
            ><ChevronLeft />Previous</Button
          >
          <Button
            size="sm"
            variant="ghost"
            :disabled="
              !page.data.value?.has_more ||
              page.isFetching.value ||
              offset >= 1000000
            "
            @click="offset += limit"
            >Next<ChevronRight
          /></Button>
        </div>
      </div>
      <Alert v-if="page.error.value" variant="destructive">{{
        extractErrorMessage(page.error.value)
      }}</Alert>
      <p v-else-if="page.isPending.value" class="text-sm text-muted-foreground">
        Loading documents…
      </p>
      <p
        v-else-if="!rows.length"
        class="rounded-xl border border-dashed p-8 text-center text-muted-foreground"
      >
        No matching documents
      </p>
      <div
        v-else
        class="space-y-2"
        :key="JSON.stringify([collection, filter, offset])"
      >
        <details
          v-for="(doc, index) in rows"
          :key="index"
          :open="index === 0"
          class="overflow-hidden rounded-xl border bg-card"
        >
          <summary class="cursor-pointer px-4 py-3 text-sm">
            <span
              class="inline-flex max-w-[90%] items-center gap-3 align-middle"
            >
              <span class="font-medium text-lavender"
                >#{{ offset + index + 1 }}</span
              >
              <span class="truncate font-mono text-xs text-muted-foreground">{{
                summary(doc.content, doc.truncated)
              }}</span>
            </span>
          </summary>
          <div class="relative border-t bg-background">
            <Button
              v-if="!doc.truncated"
              class="absolute top-2 right-2"
              variant="outline"
              size="icon-sm"
              :aria-label="'Copy document ' + (offset + index + 1)"
              @click="copy(doc.content)"
              ><Copy
            /></Button>
            <pre
              class="max-h-[50vh] overflow-auto p-4 font-mono text-xs leading-5 text-foreground"
              >{{ doc.content }}</pre>
            <p v-if="doc.truncated" class="px-4 pb-3 text-xs text-yellow">
              Preview limited to 64 KiB.
            </p>
          </div>
        </details>
      </div>
    </section>
  </div>
</template>
