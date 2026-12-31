<script setup lang="ts">
import { computed, ref } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { Bookmark, Copy, Pencil, Trash2 } from "lucide-vue-next"
import {
  DashboardService as api,
  type Bookmark as Saved,
  type SaveRequest,
} from "@/client"
import { useAuth } from "@/stores/auth"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import Textarea from "@/components/ui/Textarea.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"

const { user } = useAuth()
const { showErrorToast } = useCustomToast()
const { data, refetch, isError, isPending } = useQuery({
  queryKey: computed(() => ["dashboard", user.value?.id]),
  enabled: computed(() => !!user.value),
  queryFn: async () => (await api.readDashboard()).data,
  gcTime: 0,
})
const search = ref(""),
  connection = ref(""),
  folder = ref("")
const saved = computed(() => data.value?.saved ?? [])
const names = computed(
  () => new Map(data.value?.connections.map((c) => [c.id, c.name])),
)
const folders = computed(() =>
  [...new Set(saved.value.flatMap((q) => (q.folder ? [q.folder] : [])))].sort(),
)
const matches = computed(() =>
  saved.value.filter(
    (q) =>
      (!connection.value || q.connector_id === connection.value) &&
      (!folder.value ||
        folder.value === (q.folder ? "folder/" + q.folder : "none")) &&
      [q.name, q.folder, names.value.get(q.connector_id)].some((s) =>
        s?.toLowerCase().includes(search.value.trim().toLowerCase()),
      ),
  ),
)
const editing = ref<Saved>(),
  draft = ref<SaveRequest & { folder?: string }>({ name: "", sql: "" }),
  busy = ref(false)
async function perform(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  try {
    await action()
  } catch (e) {
    handleError(showErrorToast, e)
  } finally {
    busy.value = false
  }
}
function open(q: Saved, copy = false) {
  void perform(async () => {
    const body = (
      await api.loadQuery({
        path: { connector_id: q.connector_id, query_id: q.id },
      })
    ).data
    if (!body) return
    if (copy) {
      await api.saveQuery({
        path: { connector_id: q.connector_id },
        body: { ...body, name: body.name.slice(0, 73) + " (copy)" },
      })
      await refetch()
    } else {
      draft.value = { ...body, folder: body.folder ?? "" }
      editing.value = q
    }
  })
}
function save() {
  const q = editing.value
  if (!q) return
  void perform(async () => {
    await api.editQuery({ path: { query_id: q.id }, body: draft.value })
    editing.value = undefined
    await refetch()
  })
}
function remove(q: Saved) {
  if (window.confirm("Delete " + q.name + "?"))
    void perform(async () => {
      await api.deleteQuery({ path: { query_id: q.id } })
      await refetch()
    })
}
</script>
<template>
  <section class="space-y-6">
    <header>
      <h1 class="text-2xl font-semibold">Query library</h1>
      <p class="mt-1 max-w-prose text-sm text-muted-foreground">
        Your private drafts. Open a query in the SQL console to review it before
        running.
      </p>
    </header>
    <div class="grid max-w-3xl gap-3 sm:grid-cols-[2fr_1fr_1fr]">
      <Input
        v-model="search"
        type="search"
        placeholder="Search saved queries"
        aria-label="Search saved queries"
      />
      <select
        v-model="connection"
        aria-label="Filter by connection"
        class="min-w-0 rounded-md border bg-background px-3 py-2 text-sm"
      >
        <option value="">All connections</option>
        <option v-for="c in data?.connections" :key="c.id" :value="c.id">
          {{ c.name }}
        </option>
      </select>
      <select
        v-model="folder"
        aria-label="Filter by folder"
        class="min-w-0 rounded-md border bg-background px-3 py-2 text-sm"
      >
        <option value="">All folders</option>
        <option value="none">Unfiled</option>
        <option v-for="f in folders" :key="f" :value="'folder/' + f">
          {{ f }}
        </option>
      </select>
    </div>
    <div class="divide-y rounded-xl border bg-card">
      <p v-if="isPending" class="p-6">Loading…</p>
      <p v-else-if="isError" class="p-6">Could not load your queries.</p>
      <p v-else-if="!matches.length" class="p-6 text-sm text-muted-foreground">
        {{
          saved.length
            ? "No queries match these filters."
            : "Choose Save query in a connection’s SQL console to add your first draft."
        }}
      </p>
      <div v-for="q in matches" :key="q.id" class="flex items-center gap-2 p-3">
        <Bookmark class="size-4 shrink-0 text-blue" />
        <RouterLink
          :to="{
            name: 'connection',
            params: { id: q.connector_id },
            query: { tab: 'sql', saved: q.id },
          }"
          class="min-w-0 flex-1 hover:text-lavender"
          ><span class="block truncate font-medium">{{ q.name }}</span
          ><span class="block truncate text-xs text-muted-foreground"
            >{{ names.get(q.connector_id) }} · {{ q.folder || "Unfiled" }}</span
          ></RouterLink
        >
        <Button
          size="icon-sm"
          variant="ghost"
          :disabled="busy"
          :aria-label="'Edit ' + q.name"
          @click="open(q)"
          ><Pencil
        /></Button>
        <Button
          size="icon-sm"
          variant="ghost"
          :disabled="busy"
          :aria-label="'Duplicate ' + q.name"
          @click="open(q, true)"
          ><Copy
        /></Button>
        <Button
          size="icon-sm"
          variant="ghost"
          :disabled="busy"
          :aria-label="'Delete ' + q.name"
          @click="remove(q)"
          ><Trash2
        /></Button>
      </div>
    </div>
    <Dialog :open="!!editing" @update:open="!$event && (editing = undefined)"
      ><DialogContent>
        <DialogTitle>Edit saved query</DialogTitle>
        <form class="grid gap-4" @submit.prevent="save">
          <label
            >Query name<Input v-model="draft.name" maxlength="80" required
          /></label>
          <label
            >Folder<Input
              v-model="draft.folder"
              list="folders"
              maxlength="64"
              placeholder="Unfiled"
          /></label>
          <datalist id="folders">
            <option v-for="f in folders" :key="f" :value="f" />
          </datalist>
          <label
            >SQL<Textarea
              v-model="draft.sql"
              class="font-mono"
              :rows="8"
              maxlength="100000"
              required
          /></label>
          <Button
            type="submit"
            :disabled="busy || !draft.sql.trim() || !draft.name.trim()"
            >Save changes</Button
          >
        </form></DialogContent
      ></Dialog
    >
  </section>
</template>
