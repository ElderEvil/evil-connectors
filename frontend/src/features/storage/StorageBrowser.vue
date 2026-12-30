<script setup lang="ts">
import { useQuery, useQueryClient } from "@tanstack/vue-query"
import {
  ChevronRight,
  Cloud,
  Download,
  FileText,
  Folder,
  RefreshCw,
  Upload,
} from "lucide-vue-next"
import { computed, ref, watch } from "vue"
import { type ConnectorPublic, type ObjectInfo, StorageService } from "@/client"
import Alert from "@/components/ui/Alert.vue"
import Button from "@/components/ui/Button.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogDescription from "@/components/ui/DialogDescription.vue"
import DialogFooter from "@/components/ui/DialogFooter.vue"
import DialogHeader from "@/components/ui/DialogHeader.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"
import ResultGrid from "@/features/workspace/components/ResultGrid.vue"
import useCustomToast from "@/composables/useCustomToast"
import { extractErrorMessage } from "@/utils"

const emit = defineEmits<{ openSql: [draft: string] }>()
const props = defineProps<{ connector: ConnectorPublic }>()
const path = { connector_id: props.connector.id }
const root = ["storage", path.connector_id, props.connector.updated_at]
const client = useQueryClient()
const { showSuccessToast, showErrorToast } = useCustomToast()
const bucket = ref("")
const folder = ref("")
const search = ref("")
const filter = ref("")
const pages = ref<string[]>([])
const selected = ref<ObjectInfo>()
const file = ref<File>()
const destination = ref("")
const action = ref<"Rename" | "Delete" | "Upload">()
const busy = ref(false)
const modal = computed({
  get: () => !!action.value,
  set: (open) => {
    if (!open) action.value = undefined
  },
})
const prefix = computed(() => folder.value + filter.value)
const crumbs = computed(() => folder.value.split("/").slice(0, -1))
const buckets = useQuery({
  queryKey: [...root, "buckets"],
  queryFn: async () => (await StorageService.listBuckets({ path })).data,
  retry: false,
})
watch(
  buckets.data,
  (names) => {
    if (names && !names.includes(bucket.value)) navigate("", names[0] ?? "")
  },
  { immediate: true },
)
const listing = useQuery({
  queryKey: computed(() => [
    ...root,
    "list",
    bucket.value,
    prefix.value,
    pages.value.at(-1),
  ]),
  enabled: computed(() => !!bucket.value),
  retry: false,
  queryFn: async () =>
    (
      await StorageService.listObjects({
        path,
        query: {
          bucket: bucket.value,
          prefix: prefix.value,
          token: pages.value.at(-1),
        },
      })
    ).data,
})
const itemQuery = computed(() => ({
  bucket: bucket.value,
  key: selected.value?.key ?? "",
}))
const details = useQuery({
  queryKey: computed(() => [
    ...root,
    "metadata",
    itemQuery.value,
    selected.value?.etag,
  ]),
  enabled: computed(() => !!selected.value),
  retry: false,
  queryFn: async () =>
    (await StorageService.objectMetadata({ path, query: itemQuery.value }))
      .data,
})
const preview = useQuery({
  queryKey: computed(() => [
    ...root,
    "preview",
    itemQuery.value,
    selected.value?.etag,
  ]),
  enabled: computed(
    () =>
      !!selected.value &&
      selected.value.size <= 4194304 &&
      /\.(csv|json|parquet)$/i.test(selected.value.key),
  ),
  retry: false,
  queryFn: async () =>
    (await StorageService.preview({ path, query: itemQuery.value })).data,
})
function navigate(to: string, name = bucket.value) {
  bucket.value = name
  folder.value = to
  search.value = ""
  applySearch()
}
function applySearch() {
  filter.value = search.value
  pages.value = []
  selected.value = undefined
}
function page(next?: string) {
  selected.value = undefined
  if (next) pages.value.push(next)
  else pages.value.pop()
}
function refresh() {
  selected.value = undefined
  pages.value = []
  void client.invalidateQueries({ queryKey: root })
}
function formatSize(n: number) {
  return n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KiB"
      : (n / 1048576).toFixed(1) + " MiB"
}
function start(kind: NonNullable<typeof action.value>) {
  file.value = undefined
  destination.value =
    kind === "Upload" ? folder.value : (selected.value?.key ?? "")
  action.value = kind
}
function choose(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0]
  if (file.value) destination.value = folder.value + file.value.name
}
async function submit() {
  if (busy.value) return
  const operation = action.value
  const item = selected.value
  const query = { bucket: bucket.value }
  busy.value = true
  try {
    if (operation === "Upload" && file.value) {
      await StorageService.uploadObject({
        path,
        query: { ...query, key: destination.value },
        body: { file: file.value },
      })
    } else if (operation === "Rename" && item) {
      await StorageService.renameObject({
        path,
        query,
        body: {
          key: item.key,
          destination: destination.value,
          etag: item.etag,
        },
      })
    } else if (operation === "Delete" && item) {
      await StorageService.deleteObject({
        path,
        query: { ...query, key: item.key, etag: item.etag },
      })
    } else return
    action.value = undefined
    showSuccessToast(
      operation === "Upload"
        ? "Object uploaded"
        : operation === "Rename"
          ? "Object renamed"
          : "Object deleted",
    )
    refresh()
  } catch (err) {
    showErrorToast(extractErrorMessage(err))
    void listing.refetch()
  } finally {
    busy.value = false
  }
}
const sqlDraft = computed(() => {
  const key = selected.value?.key
  const format = key?.match(/\.(csv|json|parquet)$/i)?.[1]?.toLowerCase()
  if (!key || !format || key.includes("*")) return ""
  const uri = ("s3://" + bucket.value + "/" + key).replaceAll("'", "''")
  return `SELECT *
FROM read_${format}('${uri}')
LIMIT 100;`
})

async function download() {
  const query = itemQuery.value
  try {
    const { data } = await StorageService.downloadObject({
      path,
      query,
      responseType: "blob",
    })
    const a = document.createElement("a")
    a.href = URL.createObjectURL(data)
    a.download = query.key.split("/").at(-1) || "object"
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 30000)
  } catch {
    showErrorToast("Download failed. Refresh and try again.")
  }
}
</script>
<template>
  <div class="grid items-start gap-5 lg:grid-cols-[230px_minmax(0,1fr)]">
    <aside class="rounded-xl border bg-card p-3">
      <div class="mb-2 flex items-center justify-between px-2">
        <h2 class="font-semibold">Buckets</h2>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Refresh storage"
          @click="refresh"
          ><RefreshCw class="size-4"
        /></Button>
      </div>
      <p v-if="buckets.isPending.value" class="p-2 text-sm">Loading buckets…</p>
      <Alert v-else-if="buckets.error.value" variant="destructive">{{
        extractErrorMessage(buckets.error.value)
      }}</Alert>
      <p
        v-else-if="!buckets.data.value?.length"
        class="p-2 text-sm text-muted-foreground"
      >
        Create a bucket in your storage console, then refresh.
      </p>
      <button
        v-for="name in buckets.data.value"
        :key="name"
        type="button"
        class="flex w-full items-center gap-2 rounded-md p-2 text-sm hover:bg-muted"
        :class="{ 'bg-muted text-mauve': bucket === name }"
        @click="navigate('', name)"
      >
        <Cloud class="size-4 shrink-0" /><span class="truncate">{{
          name
        }}</span>
      </button>
    </aside>
    <section v-if="bucket" class="min-w-0 space-y-4">
      <div class="space-y-2 lg:pt-[13px]">
        <nav
          aria-label="Storage path"
          class="flex min-h-8 flex-wrap items-center gap-1 text-sm"
        >
          <button
            class="break-all font-semibold text-mauve hover:underline"
            @click="navigate('')"
          >
            {{ bucket }}
          </button>
          <template v-for="(part, i) in crumbs" :key="i">
            <ChevronRight class="size-4 text-muted-foreground" />
            <button
              class="break-all hover:underline"
              @click="navigate(crumbs.slice(0, i + 1).join('/') + '/')"
            >
              {{ part }}
            </button>
          </template>
        </nav>
        <form
          class="flex flex-col gap-2 sm:flex-row"
          @submit.prevent="applySearch"
        >
          <Input
            v-model="search"
            aria-label="Search by prefix"
            placeholder="Search by prefix in this folder"
          />
          <div class="flex gap-2">
            <Button
              v-if="filter"
              type="button"
              variant="ghost"
              @click="navigate(folder)"
              >Clear</Button
            >
            <Button class="flex-1" type="submit" variant="secondary"
              >Search</Button
            >
            <Button
              v-if="connector.can_write"
              class="flex-1"
              type="button"
              @click="start('Upload')"
            >
              <Upload class="size-4" />Upload
            </Button>
          </div>
        </form>
      </div>
      <Alert v-if="listing.error.value" variant="destructive">{{
        extractErrorMessage(listing.error.value)
      }}</Alert>
      <div v-else class="overflow-hidden rounded-xl border bg-card text-sm">
        <div
          class="grid grid-cols-[1fr_auto] gap-3 bg-muted px-4 py-2 text-xs text-muted-foreground sm:grid-cols-[1fr_6rem_11rem]"
        >
          <span>Name</span><span>Size</span
          ><span class="hidden sm:block">Modified</span>
        </div>
        <p v-if="listing.isPending.value" class="p-6 text-center">
          Loading objects…
        </p>
        <p
          v-else-if="
            !listing.data.value?.objects.length &&
            !listing.data.value?.folders.length
          "
          class="p-8 text-center text-muted-foreground"
        >
          {{ filter ? "No matches for this prefix." : "This folder is empty." }}
        </p>
        <button
          v-for="dir in listing.data.value?.folders"
          :key="dir"
          class="flex w-full items-center gap-2 border-t px-4 py-3 text-left hover:bg-muted"
          @click="navigate(dir)"
        >
          <Folder class="size-4 shrink-0 text-mauve" /><span class="truncate">{{
            dir.slice(folder.length)
          }}</span>
        </button>
        <button
          v-for="obj in listing.data.value?.objects"
          :key="obj.key"
          class="grid w-full grid-cols-[1fr_auto] items-center gap-3 border-t px-4 py-3 text-left hover:bg-muted sm:grid-cols-[1fr_6rem_11rem]"
          :class="{ 'bg-muted text-mauve': selected?.key === obj.key }"
          @click="selected = obj"
        >
          <span class="flex min-w-0 items-center gap-2"
            ><FileText class="size-4 shrink-0" /><span class="truncate">{{
              obj.key.slice(folder.length) || "Folder marker"
            }}</span></span
          >
          <span class="text-xs text-muted-foreground">{{
            formatSize(obj.size)
          }}</span>
          <span class="hidden text-xs text-muted-foreground sm:block">{{
            new Date(obj.modified).toLocaleString()
          }}</span>
        </button>
      </div>
      <div
        v-if="pages.length || listing.data.value?.next_token"
        class="flex items-center justify-end gap-2"
      >
        <Button
          size="sm"
          variant="outline"
          :disabled="!pages.length"
          @click="page()"
          >Previous</Button
        >
        <span class="text-xs">Page {{ pages.length + 1 }}</span>
        <Button
          size="sm"
          variant="outline"
          :disabled="!listing.data.value?.next_token"
          @click="page(listing.data.value?.next_token ?? undefined)"
          >Next</Button
        >
      </div>
      <article v-if="selected" class="space-y-4 rounded-xl border bg-card p-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <h3 class="break-all font-mono text-sm">{{ selected.key }}</h3>
          <div
            class="grid w-full grid-cols-2 gap-2 sm:flex sm:w-auto sm:flex-wrap"
          >
            <Button v-if="sqlDraft" size="sm" @click="emit('openSql', sqlDraft)"
              >Open in SQL</Button
            >
            <Button size="sm" variant="outline" @click="download"
              ><Download class="size-4" />Download</Button
            >
            <template v-if="connector.can_write">
              <Button size="sm" variant="outline" @click="start('Rename')"
                >Rename</Button
              >
              <Button size="sm" variant="destructive" @click="start('Delete')"
                >Delete object</Button
              >
            </template>
          </div>
        </div>
        <Alert v-if="details.error.value" variant="destructive">{{
          extractErrorMessage(details.error.value)
        }}</Alert>
        <div
          v-if="details.data.value"
          class="space-y-1 break-all text-xs text-muted-foreground"
        >
          <p>
            {{ details.data.value.content_type }} ·
            {{ formatSize(details.data.value.size) }} · ETag
            {{ details.data.value.etag }}
          </p>
          <p v-for="(value, key) in details.data.value.metadata" :key="key">
            {{ key }} · {{ value }}
          </p>
        </div>
        <Alert v-if="preview.error.value" variant="destructive">{{
          extractErrorMessage(preview.error.value)
        }}</Alert>
        <p v-else-if="preview.isFetching.value">Loading preview…</p>
        <template v-else-if="preview.data.value">
          <ResultGrid
            :columns="preview.data.value.columns"
            :rows="preview.data.value.rows"
          />
          <p
            v-if="preview.data.value.truncated"
            class="text-xs text-muted-foreground"
          >
            Showing the first 50 rows.
          </p>
        </template>
        <p v-else class="text-sm text-muted-foreground">
          Previews support CSV, JSON and Parquet files up to 4 MiB.
        </p>
      </article>
    </section>
    <Dialog v-model:open="modal">
      <DialogContent>
        <form class="space-y-4" @submit.prevent="submit">
          <DialogHeader>
            <DialogTitle>{{ action }} object</DialogTitle>
            <DialogDescription class="break-all">{{
              action === "Delete"
                ? "Delete " + selected?.key + " from " + bucket + "?"
                : action === "Rename"
                  ? "Copy to a new key in this bucket, then delete the original. Existing objects are never replaced."
                  : "Upload a file up to 32 MiB. Include a folder prefix in the key to group objects."
            }}</DialogDescription>
          </DialogHeader>
          <input
            v-if="action === 'Upload'"
            required
            type="file"
            aria-label="Choose file"
            class="w-full text-sm"
            @change="choose"
          />
          <template v-if="action !== 'Delete'">
            <Label for="object-key">Object key</Label>
            <Input id="object-key" v-model="destination" required />
          </template>
          <DialogFooter>
            <Button variant="outline" type="button" @click="modal = false"
              >Cancel</Button
            >
            <Button
              :variant="action === 'Delete' ? 'destructive' : 'default'"
              type="submit"
              :disabled="busy"
              >{{ action }}</Button
            >
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  </div>
</template>
