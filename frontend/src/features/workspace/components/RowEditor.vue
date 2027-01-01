<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
} from "vue"
import { isAxiosError } from "axios"
import {
  ConnectorsService,
  type ConnectorPublic,
  type EditPage,
  type OriginalRow,
  type RowChange,
} from "@/client"
import Button from "@/components/ui/Button.vue"
import Alert from "@/components/ui/Alert.vue"
import useCustomToast from "@/composables/useCustomToast"
import ResultGrid from "./ResultGrid.vue"
import { display } from "./resultValues"

type Value = string | null | undefined
type Draft = { original: OriginalRow | null; cells: Value[]; deleted: boolean }
const { connector, schema, table, offset } = defineProps<{
  connector: ConnectorPublic
  schema: string
  table: string
  offset: number
}>()
const emit = defineEmits<{ saved: []; page: [back: boolean] }>()
const { showSuccessToast } = useCustomToast()
const page = shallowRef<EditPage>()
const columns = computed(() => page.value?.columns ?? [])
const names = computed(() => ["Row", ...columns.value.map((c) => c.name)])
const drafts = ref<Draft[]>([])
const panel = ref<HTMLDialogElement>()
const active = ref<Draft>()
const confirmed = ref(false)
const saving = ref(false)
const error = ref("")
const filter = ref("")
const path = { connector_id: connector.id }
const query = { schema, table }
function message(e: unknown, fallback: string) {
  const detail = isAxiosError(e) ? e.response?.data?.detail : null
  return typeof detail === "string" ? detail : fallback
}
async function load() {
  error.value = ""
  try {
    const { data } = await ConnectorsService.readEditPage({
      path,
      query: { ...query, offset },
    })
    page.value = data
    reset()
  } catch (e) {
    error.value = message(e, "Could not load rows for editing. Try again.")
  }
}
function reset() {
  drafts.value = page.value!.rows.map((original) => ({
    original,
    cells: [...original.cells],
    deleted: false,
  }))
  error.value = ""
}
function changed(d: Draft, i: number) {
  return d.cells[i] !== d.original?.cells[i]
}
function kind(d: Draft): RowChange["kind"] | undefined {
  if (!d.original) return "insert"
  if (d.deleted) return "delete"
  if (d.cells.some((_, i) => changed(d, i))) return "update"
}
const pending = computed(() => drafts.value.filter((d) => kind(d)))
const rows = computed(() =>
  drafts.value.map((d) => [kind(d) ?? "Edit", ...d.cells]),
)
const deletes = computed(() => pending.value.filter((d) => d.deleted).length)
const warnings = computed(() => {
  const messages = new Set<string>()
  let linkedDelete = false
  for (const link of page.value?.links ?? []) {
    const keys = link.columns.map((name) =>
      columns.value.findIndex((c) => c.name === name),
    )
    for (const d of pending.value) {
      if (!d.original || keys.some((i) => d.original?.cells[i] === null))
        continue
      const action = d.deleted ? link.on_delete : link.on_update
      if (!action || (!d.deleted && !keys.some((i) => changed(d, i)))) continue
      if (d.deleted) linkedDelete = true
      const effect =
        action === "cascade"
          ? d.deleted
            ? "deletes linked rows"
            : "updates linked keys"
          : action === "set null"
            ? "sets linked columns to NULL"
            : "resets linked columns to their defaults"
      messages.add(
        (d.deleted ? "Deleting" : "Changing " + link.columns.join(", ")) +
          " also " +
          effect +
          " in " +
          link.table +
          " and possibly further tables.",
      )
    }
  }
  return { messages: [...messages], linkedDelete }
})
function protectedText(d: Draft, i: number) {
  return d.original?.cells[i]?.includes("\r")
}
const counts = computed(() =>
  ["insert", "update", "delete"]
    .map((k) => {
      const count = pending.value.filter((d) => kind(d) === k).length
      return count + " " + k + (count === 1 ? "" : "s")
    })
    .join(" · "),
)
function exact(value: Value) {
  return value === undefined
    ? "DEFAULT"
    : value === null
      ? "NULL"
      : JSON.stringify(value)
}
function key(d: Draft) {
  return columns.value
    .flatMap((c, i) =>
      c.primary
        ? [
            c.name +
              " = " +
              exact(d.original ? d.original.cells[i] : d.cells[i]),
          ]
        : [],
    )
    .join(", ")
}
function undo(d: Draft) {
  if (d.original) {
    d.cells = [...d.original.cells]
    d.deleted = false
  } else drafts.value.splice(drafts.value.indexOf(d), 1)
  if (!pending.value.length) panel.value?.close()
  error.value = ""
  confirmed.value = false
}
async function open(row?: number, col = 0) {
  active.value = row === undefined ? undefined : drafts.value[row]
  error.value = ""
  confirmed.value = false
  await nextTick()
  panel.value?.showModal()
  const field = panel.value?.querySelector<HTMLTextAreaElement>(
    `textarea[data-index="${col - 1}"]:not(:disabled)`,
  )
  field?.focus()
  field?.select()
}
function add() {
  filter.value = ""
  drafts.value.unshift({
    original: null,
    cells: columns.value.map(() => undefined),
    deleted: false,
  })
  void open(0)
}
function canLeave() {
  return (
    !saving.value &&
    (!pending.value.length || window.confirm("Discard pending row changes?"))
  )
}
function beforeSort() {
  return (
    !pending.value.length ||
    window.confirm(
      "Sort these rows? Pending changes will stay with their rows.",
    )
  )
}
function unload(event: BeforeUnloadEvent) {
  if (pending.value.length) {
    event.preventDefault()
    event.returnValue = true
  }
}
defineExpose({ canLeave })
onMounted(() => {
  window.addEventListener("beforeunload", unload)
  void load()
})
onBeforeUnmount(() => window.removeEventListener("beforeunload", unload))
async function save() {
  if (
    saving.value ||
    !page.value ||
    !pending.value.length ||
    (deletes.value && !confirmed.value)
  )
    return
  const changes: RowChange[] = pending.value.map((d) => ({
    kind: kind(d)!,
    original: d.original,
    values: Object.fromEntries(
      columns.value.flatMap((c, i) =>
        !d.deleted && changed(d, i) && d.cells[i] !== undefined
          ? [[c.name, d.cells[i]]]
          : [],
      ),
    ),
  }))
  const body = { revision: page.value.revision, changes }
  if (new Blob([JSON.stringify(body)]).size > 1048576) {
    error.value = "Changes exceed 1 MiB. Undo some rows before saving."
    return
  }
  saving.value = true
  error.value = ""
  try {
    await ConnectorsService.saveRows({ path, query, body })
    panel.value?.close()
    showSuccessToast("Row changes saved")
    emit("saved")
  } catch (e) {
    error.value = message(
      e,
      "Save could not be confirmed. Check the table before retrying.",
    )
    confirmed.value = false
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <div v-if="!page" class="text-sm" role="status">
    {{ error || "Loading exact values…" }}
    <Button v-if="error" @click="load" variant="outline" size="sm"
      >Retry</Button
    >
  </div>
  <template v-else>
    <div
      class="flex flex-wrap items-center gap-2 rounded-lg border border-peach/50 bg-peach/5 p-3 text-sm"
    >
      <strong class="text-peach">Editing rows</strong>
      <span class="text-muted-foreground"
        >Double-click or press Enter to edit a cell.</span
      >
      <div class="ml-auto flex flex-wrap gap-2">
        <Button size="sm" variant="outline" @click="add">Add row</Button>
        <Button
          size="sm"
          variant="ghost"
          :disabled="!pending.length"
          @click="reset"
          >Undo all</Button
        >
        <Button size="sm" :disabled="!pending.length" @click="open()"
          >Review changes ({{ pending.length }})</Button
        >
      </div>
    </div>
    <ResultGrid
      :columns="names"
      :rows="rows"
      :edit-cell="open"
      :before-sort="beforeSort"
      v-model:filter="filter"
      :partial="offset || page.more ? 'page' : undefined"
      empty-message="Add the first row."
    >
      <template #cell="{ row, column, value }">
        <button
          v-if="!column"
          class="cursor-pointer font-medium capitalize text-primary hover:underline"
          :class="{
            'text-red': drafts[row].deleted,
            'text-peach': kind(drafts[row]) && !drafts[row].deleted,
          }"
          tabindex="-1"
          :aria-label="'Edit row ' + (row + 1)"
          @click.stop="open(row)"
        >
          {{ value }}
        </button>
        <span
          v-else
          :class="
            drafts[row].deleted
              ? 'line-through text-red'
              : changed(drafts[row], column - 1)
                ? 'font-bold text-peach'
                : ''
          "
          >{{ value === undefined ? "DEFAULT" : display(value) }}</span
        >
      </template>
    </ResultGrid>
    <div class="flex items-center justify-end gap-2">
      <Button
        size="sm"
        variant="outline"
        :disabled="!offset"
        @click="emit('page', true)"
        >Previous</Button
      >
      <Button
        size="sm"
        variant="outline"
        :disabled="!page.more"
        @click="emit('page', false)"
        >Next</Button
      >
    </div>
    <dialog
      ref="panel"
      class="fixed m-auto w-[min(94vw,52rem)] rounded-xl border bg-background text-foreground shadow-xl backdrop:bg-black/50"
      aria-labelledby="row-dialog-title"
      @cancel="saving && $event.preventDefault()"
    >
      <div class="flex max-h-[85vh] flex-col text-sm">
        <header class="space-y-1 border-b p-5">
          <p class="font-mono text-xs text-muted-foreground wrap-anywhere">
            {{ connector.name }} · {{ schema }}.{{ table }}
          </p>
          <h2 id="row-dialog-title" class="text-lg font-semibold">
            {{
              active
                ? active.original
                  ? "Edit row"
                  : "Add row"
                : "Review changes"
            }}
          </h2>
          <p class="max-h-24 overflow-auto wrap-anywhere text-peach">
            {{ active ? key(active) : counts }}
          </p>
          <div
            v-if="!active && warnings.messages.length"
            id="linked-rows"
            class="mt-3 max-h-32 overflow-auto rounded-md border border-peach/50 bg-peach/5 px-3 py-2 wrap-anywhere"
          >
            <strong class="text-peach">Linked rows</strong>
            <p v-for="message in warnings.messages" :key="message">
              {{ message }}
            </p>
          </div>
        </header>
        <div v-if="active" class="overflow-y-auto px-5">
          <p class="py-3 text-xs text-muted-foreground">
            Use PostgreSQL text format. Timestamps with time zones use UTC.
            {{
              active.original ? "" : "Leave fields untouched to use defaults."
            }}
          </p>
          <div
            v-for="(c, i) in columns"
            :key="i"
            class="grid items-center gap-2 border-t py-2 sm:grid-cols-[10rem_1fr_9rem]"
          >
            <label :for="'input-' + i" class="font-medium wrap-anywhere"
              >{{ c.name }}
              <span v-if="c.primary" class="text-xs text-peach">PK</span>
              <span class="block text-xs text-muted-foreground">{{
                c.data_type
              }}</span></label
            >
            <div v-if="c.read_only || active.deleted" class="wrap-anywhere">
              <code>{{ exact(active.cells[i]) }}</code>
              <p class="text-xs text-muted-foreground">
                {{ c.read_only || "Marked for deletion" }}
              </p>
            </div>
            <template v-else>
              <div v-if="protectedText(active, i)" class="wrap-anywhere">
                <code>{{ exact(active.cells[i]) }}</code>
                <p class="text-xs text-muted-foreground">
                  Text editing would change carriage return line endings.
                </p>
              </div>
              <textarea
                v-else
                :id="'input-' + i"
                :data-index="i"
                rows="1"
                class="min-h-9 resize-y rounded-md border bg-background px-3 py-2 font-mono text-xs focus-visible:ring-2 focus-visible:ring-primary"
                :class="{ 'border-peach': changed(active, i) }"
                :placeholder="
                  active.cells[i] === undefined
                    ? 'DEFAULT'
                    : active.cells[i] === null
                      ? 'NULL'
                      : 'Empty text'
                "
                :value="active.cells[i] ?? ''"
                @input="
                  active.cells[i] = ($event.target as HTMLTextAreaElement).value
                "
              />
              <div class="flex flex-wrap items-center gap-1">
                <Button
                  variant="outline"
                  size="sm"
                  :disabled="!c.nullable"
                  :aria-pressed="active.cells[i] === null"
                  @click="
                    active.cells[i] =
                      active.cells[i] === null
                        ? protectedText(active, i)
                          ? active.original?.cells[i]
                          : ''
                        : null
                  "
                  >NULL</Button
                >
                <Button
                  v-if="changed(active, i)"
                  variant="ghost"
                  size="sm"
                  @click="active.cells[i] = active.original?.cells[i]"
                  >{{ active.original ? "Undo" : "Default" }}</Button
                >
                <Button
                  v-else-if="active.cells[i] === undefined"
                  variant="ghost"
                  size="sm"
                  @click="active.cells[i] = ''"
                  >Empty</Button
                >
              </div>
            </template>
          </div>
        </div>
        <div v-else class="overflow-y-auto px-5">
          <div
            class="sticky top-0 grid grid-cols-[1fr_2fr_1rem_2fr] gap-2 border-b bg-background py-2 text-xs font-medium text-muted-foreground"
          >
            <span>Column</span><span>Before</span
            ><span class="col-start-4">After</span>
          </div>
          <section
            v-for="(draft, n) in pending"
            :key="n"
            class="space-y-2 border-b py-3 last:border-none"
          >
            <header class="flex items-center gap-3">
              <strong
                class="capitalize"
                :class="draft.deleted ? 'text-red' : 'text-peach'"
                >{{ n + 1 }}. {{ kind(draft) }}</strong
              ><code class="flex-1 wrap-anywhere">{{ key(draft) }}</code
              ><Button
                variant="ghost"
                size="sm"
                :disabled="saving"
                @click="undo(draft)"
                >Undo</Button
              >
            </header>
            <template v-for="(c, i) in columns" :key="i">
              <div
                v-if="!draft.original || draft.deleted || changed(draft, i)"
                class="grid grid-cols-[1fr_2fr_1rem_2fr] gap-2 font-mono text-xs wrap-anywhere"
              >
                <span class="text-muted-foreground">{{ c.name }}</span
                ><span>{{
                  draft.original ? exact(draft.original.cells[i]) : "—"
                }}</span><span>→</span
                ><span :class="draft.deleted ? 'text-red' : 'text-green'">{{
                  draft.deleted ? "Deleted" : exact(draft.cells[i])
                }}</span>
              </div>
            </template>
          </section>
        </div>
        <Alert v-if="error" variant="destructive" role="alert">{{
          error
        }}</Alert>
        <footer class="flex flex-wrap items-center gap-2 border-t p-4">
          <template v-if="active">
            <Button
              v-if="active.original"
              variant="outline"
              size="sm"
              class="text-red"
              @click="active.deleted = !active.deleted"
              >{{
                active.deleted ? "Undo delete" : "Mark for deletion"
              }}</Button
            >
            <Button
              v-if="kind(active)"
              variant="ghost"
              size="sm"
              @click="
                undo(active);
                panel?.close()
              "
              >Undo row</Button
            >
            <Button class="ml-auto" @click="panel?.close()">Done</Button>
          </template>
          <template v-else>
            <label v-if="deletes" class="flex items-center gap-2 text-red"
              ><input
                v-model="confirmed"
                type="checkbox"
                :aria-describedby="
                  warnings.linkedDelete ? 'linked-rows' : undefined
                "
                :disabled="saving"
              />Confirm deletion of {{ deletes }}
              {{ deletes === 1 ? "row" : "rows" }}
              {{ warnings.linkedDelete ? "and linked changes" : "" }}</label
            >
            <span v-if="pending.length > 50" class="text-red"
              >Save at most 50 changes.</span
            >
            <Button
              class="ml-auto"
              variant="outline"
              :disabled="saving"
              @click="panel?.close()"
              >Back to rows</Button
            >
            <Button
              :disabled="
                saving || pending.length > 50 || (!!deletes && !confirmed)
              "
              @click="save"
              >{{ saving ? "Saving…" : "Save changes" }}</Button
            >
          </template>
        </footer>
      </div>
    </dialog>
  </template>
</template>
