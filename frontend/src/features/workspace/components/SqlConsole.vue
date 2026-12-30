<script setup lang="ts">
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Button from "@/components/ui/Button.vue"
import Label from "@/components/ui/Label.vue"
import Input from "@/components/ui/Input.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import Textarea from "@/components/ui/Textarea.vue"
import TabsContent from "@/components/ui/TabsContent.vue"
import { Loader2, Play } from "lucide-vue-next"
import type { ConnectorPublic } from "@/client"
import type { useSqlConsole } from "../useSqlConsole"
import ResultGrid from "./ResultGrid.vue"

const { state, connector, storage } = defineProps<{
  state: ReturnType<typeof useSqlConsole>
  connector: ConnectorPublic
  storage: boolean
}>()
const {
  sql,
  writeMode,
  queryResult,
  statementResult,
  queryError,
  progress,
  queryRunning,
  saveOpen,
  saveName,
  saving,
  saveQuery,
  runQuery,
  onSqlKeydown,
} = state
</script>

<template>
  <TabsContent value="sql">
    <div class="flex flex-col gap-4">
      <div class="grid gap-2">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-3">
            <Label for="sql-editor">SQL</Label>
            <Button
              size="sm"
              variant="outline"
              :disabled="!sql.trim()"
              @click="saveOpen = true"
              >Save query</Button
            >
          </div>
          <div
            class="inline-flex items-center rounded-lg bg-muted p-0.5 text-xs"
          >
            <button
              type="button"
              :class="[
                'rounded-md px-2 py-1 font-medium transition-colors',
                !writeMode
                  ? 'bg-background text-foreground shadow-sm'
                  : 'text-muted-foreground hover:text-foreground',
              ]"
              @click="writeMode = false"
            >
              Read-only
            </button>
            <button
              v-if="!storage && connector?.can_write"
              type="button"
              :class="[
                'rounded-md px-2 py-1 font-medium transition-colors',
                writeMode
                  ? 'bg-background text-destructive shadow-sm'
                  : 'text-muted-foreground hover:text-foreground',
              ]"
              @click="writeMode = true"
            >
              Read / Write
            </button>
          </div>
        </div>
        <Alert v-if="writeMode" variant="destructive">
          Write mode is on — statements are committed to the database. DDL and
          DML are allowed.
        </Alert>
        <p v-if="storage" class="text-xs text-muted-foreground">
          DuckDB · Up to 32 files and 32 MiB total per query. Use a filename
          pattern like
          <code>sales-*.parquet</code> to combine files in one folder.
        </p>
        <Textarea
          id="sql-editor"
          v-model="sql"
          :rows="7"
          :placeholder="
            storage
              ? 'Open a CSV, JSON or Parquet file from Objects to start a query'
              : 'SELECT * FROM public.your_table LIMIT 100'
          "
          class="font-mono text-xs"
          @keydown="onSqlKeydown"
        />
        <div class="flex flex-wrap items-center justify-between gap-3">
          <p class="text-xs text-muted-foreground">
            <span
              v-if="progress?.queries?.length"
              class="text-lavender"
              role="status"
              >{{ progress.queries.length }} active ·
              {{ progress.queries[0]?.seconds }}s elapsed ·
            </span>
            Single statement ·
            {{ writeMode ? "writes committed" : "read-only" }}
            <template v-if="connector?.driver === 'postgres'">
              · 15s timeout</template
            >
            · up to 500 rows. Ctrl/⌘ + Enter to run.
          </p>
          <Button :disabled="queryRunning || !sql.trim()" @click="runQuery">
            <Loader2 v-if="queryRunning" class="size-4 animate-spin" />
            <Play v-else class="size-4" />
            {{ writeMode ? "Execute statement" : "Run query" }}
          </Button>
        </div>
      </div>

      <Alert v-if="queryError" variant="destructive" class="break-words">
        {{ queryError }}
      </Alert>

      <div v-if="queryResult" class="flex flex-col gap-2">
        <div
          class="flex flex-wrap items-center gap-3 text-xs text-muted-foreground"
        >
          <span>{{ queryResult.row_count }} rows</span>
          <span>{{ queryResult.duration_ms }} ms</span>
          <span v-if="queryResult.truncated" class="text-peach">
            Truncated at 500 rows
          </span>
        </div>
        <ResultGrid
          :columns="queryResult.columns"
          :rows="queryResult.rows"
          empty-message="Query returned no rows."
        />
      </div>

      <div v-if="statementResult" class="flex flex-col gap-2">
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
          <span v-if="statementResult.truncated" class="text-peach">
            Truncated at 500 rows
          </span>
        </div>
        <ResultGrid
          v-if="statementResult.columns && statementResult.columns.length"
          :columns="statementResult.columns"
          :rows="statementResult.rows ?? []"
          empty-message="Statement returned no rows."
        />
      </div>
    </div>
  </TabsContent>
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
