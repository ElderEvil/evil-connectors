<script setup lang="ts">
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Button from "@/components/ui/Button.vue"
import Label from "@/components/ui/Label.vue"
import Input from "@/components/ui/Input.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import { SqlEditor } from "../editor"
import type { useCatalog } from "../queries"
import { inject, ref, watch, computed } from "vue"
import { TABS_KEY } from "@/components/ui/tabs-context"
import { Loader2, Play, Plus, Pencil, X } from "lucide-vue-next"
import type { ConnectorPublic } from "@/client"
import type { useSqlConsole } from "../useSqlConsole"
import ResultGrid from "./ResultGrid.vue"

const { active } = inject(TABS_KEY)!
const { state, connector, storage, catalog } = defineProps<{
  state: ReturnType<typeof useSqlConsole>
  connector: ConnectorPublic
  storage: boolean
  catalog: ReturnType<typeof useCatalog>
}>()
const {
  book,
  current,
  open,
  close,
  target,
  progress,
  saveOpen,
  saveName,
  saving,
  saveQuery,
  runQuery,
} = state
const tabList = ref<HTMLElement>()
watch(
  current,
  () =>
    tabList.value
      ?.querySelector('[aria-pressed="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" }),
  { flush: "post" },
)
const mounted = ref(false)
watch(
  active,
  (value) => {
    if (value === "sql") mounted.value = true
  },
  { immediate: true },
)
const queryResult = computed(() => current.value.result)
const statementResult = computed(() => current.value.statement)
function rename() {
  const name = window.prompt("Query tab name", current.value.name)?.trim()
  if (name) current.value.name = name
}
</script>

<template>
  <!-- Keep the result grid's sort, filter and scroll window when browsing a table. -->
  <div v-show="active === 'sql'" role="tabpanel" data-slot="tabs-content">
    <div class="flex min-w-0 flex-col gap-4">
      <div class="grid min-w-0 grid-cols-1 gap-2">
        <div class="grid grid-cols-1 gap-2">
          <div class="flex min-w-0 flex-wrap items-center gap-1">
            <div
              class="flex min-w-0 flex-1 gap-1 overflow-x-auto"
              ref="tabList"
              role="group"
              aria-label="Query tabs"
            >
              <button
                v-for="tab in book.tabs"
                :key="tab.id"
                type="button"
                :aria-pressed="current === tab"
                class="flex max-w-52 shrink-0 items-center gap-2 rounded-md px-3 py-1.5 text-sm outline-offset-[-2px] hover:bg-muted aria-pressed:bg-muted aria-pressed:font-semibold"
                :class="
                  tab.writeMode
                    ? 'text-destructive'
                    : current === tab
                      ? 'text-foreground'
                      : 'text-muted-foreground'
                "
                @click="book.current = tab"
              >
                <Loader2
                  v-if="tab.running"
                  aria-label="Running"
                  class="size-3 animate-spin"
                />
                <span class="truncate">{{ tab.name }}</span
                ><span v-if="tab.sql !== tab.saved" aria-label="Unsaved"
                  >•</span
                >
              </button>
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="New query tab"
              title="New query tab"
              @click="open()"
              ><Plus
            /></Button>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Rename query tab"
              title="Rename query tab"
              @click="rename"
              ><Pencil
            /></Button>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Close query tab"
              title="Close query tab"
              :disabled="current.running"
              @click="close"
              ><X
            /></Button>
          </div>
          <div class="flex w-full flex-wrap items-center justify-between gap-2">
            <Button
              size="sm"
              variant="outline"
              :disabled="!current.sql.trim()"
              @click="saveOpen = true"
              >Save query</Button
            >
            <div
              class="inline-flex items-center rounded-lg bg-muted p-0.5 text-xs"
            >
              <button
                type="button"
                :class="[
                  'rounded-md px-2 py-1 font-medium transition-colors',
                  !current.writeMode
                    ? 'bg-background text-foreground shadow-sm'
                    : 'text-muted-foreground hover:text-foreground',
                ]"
                :disabled="current.running"
                :aria-pressed="!current.writeMode"
                @click="current.writeMode = false"
              >
                Read-only
              </button>
              <button
                v-if="!storage && connector?.can_write"
                type="button"
                :class="[
                  'rounded-md px-2 py-1 font-medium transition-colors',
                  current.writeMode
                    ? 'bg-background text-destructive shadow-sm'
                    : 'text-muted-foreground hover:text-foreground',
                ]"
                :disabled="current.running"
                :aria-pressed="current.writeMode"
                @click="current.writeMode = true"
              >
                Read / Write
              </button>
            </div>
          </div>
        </div>
        <Alert v-if="current.writeMode" variant="destructive">
          Write mode is on — statements are committed to the database. DDL and
          DML are allowed.
        </Alert>
        <p v-if="storage" class="text-xs text-muted-foreground">
          DuckDB · Up to 32 files and 32 MiB total per query. Use a filename
          pattern like
          <code>sales-*.parquet</code> to combine files in one folder.
        </p>
        <SqlEditor
          v-if="mounted"
          :key="current.id"
          v-model="current.sql"
          v-model:selection="current.selection"
          :undo="current.undo"
          label="SQL editor"
          :driver="connector.driver"
          :connection="connector.id"
          :catalog="catalog"
          :hint="
            storage
              ? 'Open a file from Objects to start a query'
              : 'SELECT * FROM your_table LIMIT 100'
          "
          @run="runQuery"
        />
        <pre
          v-if="
            target.text &&
            target.label !== 'Entire query' &&
            (current.writeMode || target.label !== 'Selection')
          "
          :class="
            current.writeMode ? 'border-destructive' : 'text-muted-foreground'
          "
          class="max-h-28 overflow-auto rounded border p-2 text-xs"
          >{{ target.text }}</pre>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <p class="text-xs text-muted-foreground">
            <span
              v-if="progress?.queries?.length"
              class="text-lavender"
              role="status"
              >{{ progress.queries.length }} active ·
              {{ progress.queries[0]?.seconds }}s elapsed ·
            </span>
            <strong class="text-foreground">{{ target.label }}</strong> ·
            {{ current.writeMode ? "writes committed" : "read-only" }}
            <template v-if="connector?.driver === 'postgres'">
              · 15s timeout</template
            >
            · 500 rows max · Ctrl/⌘ + Enter
          </p>
          <Button :disabled="current.running || !target.text" @click="runQuery">
            <Loader2 v-if="current.running" class="size-4 animate-spin" />
            <Play v-else class="size-4" />
            {{ current.writeMode ? "Execute statement" : "Run query" }}
          </Button>
        </div>
      </div>

      <Alert v-if="current.error" variant="destructive" class="break-words">
        {{ current.error }}
      </Alert>

      <Button
        v-if="queryResult"
        size="sm"
        variant="outline"
        class="self-start"
        @click="
          $router.push({
            name: 'compare',
            query: { connection: connector.id, result: current.id },
          })
        "
        >Compare result</Button
      >
      <ResultGrid
        v-model:filter="current.filter"
        v-model:sort="current.sort"
        :key="current.id"
        v-if="queryResult"
        :columns="queryResult.columns"
        :rows="queryResult.rows"
        :duration="queryResult.duration_ms"
        :partial="queryResult.truncated ? 'limit' : undefined"
        empty-message="Query returned no rows."
      />

      <div :key="current.id" v-if="statementResult" class="flex flex-col gap-2">
        <div
          class="flex flex-wrap items-center gap-3 text-xs text-muted-foreground"
        >
          <Badge variant="secondary" class="font-mono">
            {{ statementResult.command }}
          </Badge>
          <span
            v-if="
              statementResult.affected_rows !== null &&
              statementResult.affected_rows !== undefined
            "
          >
            {{ statementResult.affected_rows }}
            {{ statementResult.affected_rows === 1 ? "row" : "rows" }}
            affected
          </span>
          <span v-if="statementResult.row_count">
            {{ statementResult.row_count }} rows returned
          </span>
          <span>{{ statementResult.duration_ms }} ms</span>
        </div>
        <ResultGrid
          v-model:filter="current.filter"
          v-model:sort="current.sort"
          v-if="statementResult.columns && statementResult.columns.length"
          :columns="statementResult.columns"
          :rows="statementResult.rows ?? []"
          :partial="statementResult.truncated ? 'limit' : undefined"
          empty-message="Statement returned no rows."
        />
      </div>
    </div>
  </div>
  <Dialog v-model:open="saveOpen">
    <DialogContent>
      <DialogTitle>Save query</DialogTitle>
      <form class="grid gap-3" @submit.prevent="saveQuery">
        <Label for="saved-name">Query name</Label>
        <Input id="saved-name" v-model="saveName" maxlength="80" required />
        <p class="text-sm text-muted-foreground">
          Only you can open this query from Favorites. Remove any secrets before
          saving.
        </p>
        <Button type="submit" :disabled="saving || !saveName.trim()"
          >Save to favorites</Button
        >
      </form>
    </DialogContent>
  </Dialog>
</template>
