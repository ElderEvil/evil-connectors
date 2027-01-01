<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue"
import {
  ArrowDown,
  ArrowUp,
  ChevronsUpDown,
  Search,
  Expand,
} from "lucide-vue-next"
import Input from "@/components/ui/Input.vue"
import useCustomToast from "@/composables/useCustomToast"
import GridValue from "./GridValue.vue"
import GridActions from "./GridActions.vue"
import {
  display,
  text,
  sortRows,
  unsafe,
  delimited,
  download,
} from "./resultValues"

const props = withDefaults(
  defineProps<{
    columns: string[]
    rows: unknown[][]
    editCell?: (row: number, column: number) => void
    beforeSort?: () => boolean
    emptyMessage?: string
    duration?: number
    partial?: "page" | "limit"
  }>(),
  { emptyMessage: "No rows." },
)
const filter = defineModel<string>("filter", { default: "" })
const sort = defineModel<{ column: number; direction: 1 | -1 }>("sort")
const selected = ref<{ row: number; column: number }>()
const inspecting = ref(false)
const scroller = ref<HTMLDivElement>()
const { showSuccessToast, showErrorToast } = useCustomToast()
const needle = computed(() => filter.value.toLocaleLowerCase())
const visible = computed(() => {
  const match = needle.value
  const rows = match
    ? props.rows.filter((row) =>
        row.some((v) => text(v).toLocaleLowerCase().includes(match)),
      )
    : props.rows
  return sort.value
    ? sortRows(rows, sort.value.column, sort.value.direction)
    : rows
})
const precisionWarning = computed(() =>
  props.rows.some((row) => row.some(unsafe)),
)
const scope = computed(() =>
  [
    filter.value ? "Filtered rows" : "All rows",
    props.partial === "page"
      ? "this page only"
      : props.partial
        ? "loaded rows only"
        : "",
  ]
    .filter(Boolean)
    .join(" · "),
)
const cell = computed(
  () =>
    selected.value &&
    visible.value[selected.value.row]?.[selected.value.column],
)
function openCell(row: number, column: number) {
  if (props.editCell)
    props.editCell(props.rows.indexOf(visible.value[row]), column)
  else inspecting.value = true
}
function toggleSort(column: number) {
  if (props.beforeSort && !props.beforeSort()) return
  sort.value =
    sort.value?.column !== column
      ? { column, direction: 1 }
      : sort.value.direction === 1
        ? { column, direction: -1 }
        : undefined
}

// Fixed row heights keep a wide, 2,000-row result out of the DOM.
const height = 32
const first = ref(0)
const count = ref(36)
function scroll() {
  const el = scroller.value!
  first.value = Math.max(0, Math.floor(el.scrollTop / height) - 8)
  count.value = Math.ceil(el.clientHeight / height) + 17
}
const last = computed(() =>
  Math.min(visible.value.length, first.value + count.value),
)
const windowRows = computed(() => visible.value.slice(first.value, last.value))
const widths = ref<number[]>([])
const measure = document.createElement("canvas").getContext("2d")!
measure.font = "12px ui-monospace, monospace"
function fit(column: number, initial = false) {
  const max = initial ? 300 : 1200
  let width = measure.measureText(props.columns[column]).width + 48
  const rows = props.rows
  for (
    let i = 0;
    i < (initial ? Math.min(rows.length, 40) : rows.length) && width < max;
    i++
  ) {
    const raw = display(rows[i][column])
    width = Math.max(width, measure.measureText(raw.slice(0, 250)).width + 36)
  }
  widths.value[column] = Math.max(88, Math.min(max, Math.ceil(width)))
}
watch(
  () => [props.columns, props.rows],
  (_, previous) => {
    if (previous && props.editCell) return
    widths.value = []
    props.columns.forEach((_, i) => fit(i, true))
    if (previous) {
      filter.value = ""
      sort.value = undefined
    }
    if (scroller.value) scroller.value.scrollLeft = 0
  },
  { immediate: true },
)
watch(visible, () => {
  if (props.editCell && first.value < visible.value.length) return
  first.value = 0
  if (scroller.value) scroller.value.scrollTop = 0
  selected.value = undefined
  inspecting.value = false
})
const dragging = ref<{ index: number; x: number; width: number }>()
function startResize(e: PointerEvent, index: number) {
  const handle = e.currentTarget as HTMLElement
  handle.setPointerCapture(e.pointerId)
  dragging.value = { index, x: e.clientX, width: widths.value[index] }
}
function resize(e: PointerEvent) {
  const drag = dragging.value
  if (drag)
    widths.value[drag.index] = Math.min(
      1200,
      Math.max(64, drag.width + e.clientX - drag.x),
    )
}

async function copy(kind: "cell" | "row" | "all") {
  const selection = selected.value
  if (kind !== "all" && !selection) return
  const value =
    kind === "cell"
      ? text(cell.value)
      : delimited(
          kind === "row"
            ? [visible.value[selection!.row]]
            : [props.columns, ...visible.value],
          "\t",
        )
  try {
    await navigator.clipboard.writeText(value)
    showSuccessToast(
      kind === "all"
        ? "Copied " + visible.value.length + " rows with headers."
        : "Copied " + kind + ".",
    )
  } catch {
    showErrorToast("Clipboard access blocked. Allow copying in your browser.")
  }
}
function save(format: "csv" | "json") {
  download(
    props.columns,
    visible.value,
    format,
    !!props.partial,
    !!filter.value,
  )
}
async function focusCell(row: number, column: number) {
  const el = scroller.value
  if (
    !el ||
    row < 0 ||
    column < 0 ||
    column >= props.columns.length ||
    row >= visible.value.length
  )
    return
  const top = row * height
  if (top < el.scrollTop) el.scrollTop = top
  else if (top + height * 2 > el.scrollTop + el.clientHeight)
    el.scrollTop = top + height * 2 - el.clientHeight
  scroll()
  await nextTick()
  el.querySelector<HTMLElement>(
    '[data-row="' + row + '"] [data-col="' + column + '"]',
  )?.focus()
}
function key(e: KeyboardEvent, row: number, column: number) {
  const arrows: Record<string, [number, number]> = {
    ArrowDown: [1, 0],
    ArrowUp: [-1, 0],
    ArrowLeft: [0, -1],
    ArrowRight: [0, 1],
  }
  const step = arrows[e.key]
  if (step) void focusCell(row + step[0], column + step[1])
  else if (e.key === "Enter") openCell(row, column)
  else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c")
    void copy("cell")
  else return
  e.preventDefault()
}
function close() {
  inspecting.value = false
  if (selected.value) void focusCell(selected.value.row, selected.value.column)
}
</script>
<template>
  <section aria-label="Results" class="min-w-0 max-w-full space-y-2">
    <div class="flex flex-wrap items-center gap-2">
      <div class="relative min-w-32 flex-1 sm:max-w-64">
        <Search
          class="pointer-events-none absolute top-2 left-2.5 size-4 text-muted-foreground"
        />
        <Input
          v-model="filter"
          type="search"
          @keydown.enter.prevent
          aria-label="Filter rows"
          placeholder="Filter rows…"
          class="h-8 pl-8 text-sm"
        />
      </div>
      <span class="text-xs whitespace-nowrap text-muted-foreground tabular-nums"
        >{{ visible.length }} of {{ rows.length }} rows</span
      >
      <span v-if="duration != null" class="text-xs text-muted-foreground"
        >{{ duration }} ms</span
      >
      <span
        v-if="partial"
        class="order-last w-full text-xs text-muted-foreground sm:order-none sm:w-auto"
        >{{
          partial === "page" ? "This page only" : "Truncated · loaded rows only"
        }}</span
      >
      <div v-if="!editCell" class="ml-auto">
        <GridActions
          :selected="!!selected"
          :scope="scope"
          @copy="copy"
          @inspect="inspecting = true"
          @export="save"
        />
      </div>
    </div>
    <p v-if="precisionWarning" role="status" class="text-xs text-peach">
      Large integers may already be rounded. Query them as text for exact copies
      and exports.
    </p>
    <div
      ref="scroller"
      class="w-fit max-w-full max-h-[60vh] overflow-auto rounded-lg border bg-card"
      @scroll.passive="scroll"
    >
      <table
        class="table-fixed border-separate border-spacing-0 text-left font-mono text-xs whitespace-nowrap"
        :style="{ width: widths.reduce((a, b) => a + b, 0) + 'px' }"
        :aria-rowcount="visible.length + 1"
      >
        <colgroup>
          <col
            v-for="(width, i) in widths"
            :key="i"
            :style="{ width: width + 'px' }"
          />
        </colgroup>
        <thead class="sticky top-0 z-10 bg-muted">
          <tr>
            <th
              v-for="(column, i) in columns"
              :key="i"
              scope="col"
              class="relative h-8 border-b p-0 font-semibold"
              :aria-sort="
                sort?.column === i
                  ? sort.direction === 1
                    ? 'ascending'
                    : 'descending'
                  : 'none'
              "
            >
              <button
                type="button"
                class="flex h-full w-full cursor-pointer items-center gap-2 px-3 text-left hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
                :class="{ 'text-primary': sort?.column === i }"
                :title="column"
                @click="toggleSort(i)"
                @keydown.down.prevent="focusCell(0, i)"
              >
                <span class="truncate">{{ column }}</span>
                <component
                  :is="
                    sort?.column === i
                      ? sort.direction === 1
                        ? ArrowUp
                        : ArrowDown
                      : ChevronsUpDown
                  "
                  class="ml-auto size-3.5 shrink-0 text-muted-foreground"
                />
              </button>
              <span
                role="separator"
                aria-orientation="vertical"
                :aria-label="'Resize ' + column"
                :aria-valuenow="widths[i]"
                :aria-valuemin="64"
                :aria-valuemax="1200"
                tabindex="0"
                class="absolute inset-y-0 right-0 flex w-2 cursor-col-resize touch-none items-center justify-center select-none hover:bg-primary/30 focus-visible:bg-primary/40"
                title="Drag to resize or double-click to fit"
                @pointerdown.prevent="startResize($event, i)"
                @pointermove="resize"
                @lostpointercapture="dragging = undefined"
                @dblclick="fit(i)"
                @keydown.enter.prevent="fit(i)"
                @keydown.left.prevent="widths[i] = Math.max(64, widths[i] - 16)"
                @keydown.right.prevent="
                  widths[i] = Math.min(1200, widths[i] + 16)
                "
                ><span class="h-4 w-px bg-muted-foreground/50"
              /></span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-if="first"
            aria-hidden="true"
            :style="{ height: first * height + 'px' }"
          ></tr>
          <tr
            v-for="(row, index) in windowRows"
            :key="first + index"
            :data-row="first + index"
            :aria-rowindex="first + index + 2"
            class="hover:bg-muted/50"
          >
            <td
              v-for="(_, i) in columns"
              :key="i"
              :data-col="i"
              class="relative h-8 cursor-default truncate border-r border-b px-3 py-0 outline-none last:border-r-0"
              :class="[
                selected?.row === first + index && selected.column === i
                  ? 'bg-primary/10 pr-8 ring-2 ring-primary ring-inset'
                  : '',
                row[i] == null
                  ? 'text-muted-foreground italic'
                  : typeof row[i] === 'number'
                    ? 'text-right tabular-nums'
                    : '',
              ]"
              :tabindex="
                (selected?.row ?? 0) === first + index &&
                (selected?.column ?? 0) === i
                  ? 0
                  : -1
              "
              @focus="selected = { row: first + index, column: i }"
              @click="selected = { row: first + index, column: i }"
              @dblclick="openCell(first + index, i)"
              @keydown="key($event, first + index, i)"
            >
              <slot
                name="cell"
                :row="rows.indexOf(row)"
                :column="i"
                :value="row[i]"
                v-if="$slots.cell"
              />
              <template v-else>{{ display(row[i]) }}</template>
              <button
                v-if="
                  !editCell &&
                  selected?.row === first + index &&
                  selected.column === i
                "
                type="button"
                tabindex="-1"
                aria-label="View value"
                title="View value (Enter)"
                class="absolute inset-y-0 right-1 cursor-pointer rounded p-1 hover:text-primary"
                @click.stop="inspecting = true"
              >
                <Expand class="size-3.5" />
              </button>
            </td>
          </tr>
          <tr
            v-if="last < visible.length"
            aria-hidden="true"
            :style="{ height: (visible.length - last) * height + 'px' }"
          ></tr>
        </tbody>
      </table>
      <p
        v-if="!visible.length"
        class="px-3 py-6 text-center text-sm text-muted-foreground"
      >
        {{ filter ? "No matches. Try another filter." : emptyMessage }}
      </p>
    </div>
    <GridValue
      v-if="inspecting && selected"
      :column="columns[selected.column]"
      :row="selected.row + 1"
      :value="cell"
      @copy="copy('cell')"
      @close="close"
    />
  </section>
</template>
