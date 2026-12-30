<script setup lang="ts">
import { useProgress } from "@/features/execution/useProgress"
import RedisBrowser from "@/features/keyvalue/RedisBrowser.vue"
import SchemaExplorer from "@/features/workspace/components/SchemaExplorer.vue"
import StorageBrowser from "@/features/storage/StorageBrowser.vue"
import AccessDialog from "@/features/permissions/AccessDialog.vue"
import { useCatalog } from "@/features/workspace/queries"
import { useQuery } from "@tanstack/vue-query"
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Eye,
  Loader2,
  Pencil,
  Play,
  Table2,
  Trash2,
} from "lucide-vue-next"
import { computed, ref, watch } from "vue"
import { RouterLink, useRoute, useRouter } from "vue-router"

import {
  type ConnectorPublic,
  ConnectorsService,
  DashboardService,
  type QueryResult,
  type StatementResult,
} from "@/client"
import DeleteConnectionDialog from "@/features/connections/components/DeleteConnectionDialog.vue"
import ConnectionFormDialog from "@/features/connections/components/ConnectionFormDialog.vue"
import SchemaAssistant from "@/features/workspace/components/SchemaAssistant.vue"
import ResultGrid from "@/features/workspace/components/ResultGrid.vue"
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import Label from "@/components/ui/Label.vue"
import Skeleton from "@/components/ui/Skeleton.vue"
import Tabs from "@/components/ui/Tabs.vue"
import TabsContent from "@/components/ui/TabsContent.vue"
import TabsList from "@/components/ui/TabsList.vue"
import TabsTrigger from "@/components/ui/TabsTrigger.vue"
import Textarea from "@/components/ui/Textarea.vue"
import useCustomToast from "@/composables/useCustomToast"
import { extractErrorMessage, handleError } from "@/utils"

const route = useRoute()
const router = useRouter()
const connectorId = route.params.id as string
const { showSuccessToast, showErrorToast } = useCustomToast()

const connectorQuery = useQuery({
  queryKey: ["connector", connectorId],
  queryFn: async () =>
    (
      await ConnectorsService.readConnector({
        path: { connector_id: connectorId },
      })
    ).data,
})
const connector = computed(() => connectorQuery.data.value ?? null)

const storage = computed(() => connector.value?.driver === "s3")
const accessOpen = ref(false)
const formOpen = ref(false)
const deleteOpen = ref(false)
const testing = ref(false)

const {
  selectedSchema,
  selectedTable,
  tableSearch,
  offset,
  activeTab,
  schemasQuery,
  schemas,
  tables,
  tablesPending,
  tablesError,
  filteredTables,
  columnsData,
  columnsError,
  rowsData,
  rowsPending,
  rowsError,
  selectTable,
  previousPage,
  nextPage,
  invalidateCatalog,
} = useCatalog(connectorId, () =>
  Boolean(
    connector.value &&
    !["s3", "redis"].includes(connector.value.driver ?? "postgres"),
  ),
)

const sql = ref("")
const writeMode = ref(false)
const queryResult = ref<QueryResult | null>(null)
const statementResult = ref<StatementResult | null>(null)
const queryError = ref<string | null>(null)
const progress = useProgress(
  () =>
    activeTab.value === "sql" &&
    !!connector.value &&
    connector.value.driver !== "redis",
  connectorId,
)
const queryRunning = ref(false)

const saveOpen = ref(false)
const saveName = ref("")
const saving = ref(false)
const path = { connector_id: connectorId }
const savedId = route.query.saved
if (route.query.tab === "sql" || typeof savedId === "string")
  activeTab.value = "sql"
watch(
  connector,
  async (value) => {
    if (!value) return
    if (route.query.tab === "assistant" && value.assistant_enabled)
      activeTab.value = "assistant"
    void DashboardService.visitConnection({ path }).catch(() =>
      showErrorToast("Could not update recent connections"),
    )
    if (typeof savedId === "string" && value.driver !== "redis") {
      try {
        const response = await DashboardService.loadQuery({
          path: { ...path, query_id: savedId },
        })
        reviewDraft(response.data.sql)
      } catch (err) {
        handleError(showErrorToast, err)
      }
    }
  },
  { once: true, immediate: !!connector.value },
)

async function saveQuery() {
  if (saving.value || !saveName.value.trim() || !sql.value.trim()) return
  saving.value = true
  try {
    await DashboardService.saveQuery({
      path,
      body: { name: saveName.value.trim(), sql: sql.value },
    })
    saveOpen.value = false
    saveName.value = ""
    showSuccessToast("Query saved to dashboard favorites")
  } catch (err) {
    handleError(showErrorToast, err)
  } finally {
    saving.value = false
  }
}

async function testConnection() {
  if (testing.value) return
  testing.value = true
  try {
    const response = await ConnectorsService.testSavedConnector({
      path: { connector_id: connectorId },
    })
    if (response.data.ok) {
      showSuccessToast(
        response.data.latency_ms != null
          ? `Connected in ${response.data.latency_ms} ms`
          : "Connection successful",
      )
    } else {
      showErrorToast(response.data.message)
    }
  } catch (err) {
    handleError(showErrorToast, err)
  } finally {
    testing.value = false
  }
}

watch(
  () => connector.value?.can_write,
  (allowed) => {
    if (!allowed) writeMode.value = false
  },
)
watch(writeMode, () => {
  queryError.value = null
  queryResult.value = null
  statementResult.value = null
})

function reviewDraft(draft: string) {
  if (queryRunning.value) return
  if (
    sql.value.trim() &&
    !window.confirm("Replace the current SQL with this draft?")
  )
    return
  writeMode.value = false
  queryError.value = null
  queryResult.value = null
  statementResult.value = null
  sql.value = draft
  activeTab.value = "sql"
}

async function runQuery() {
  if (queryRunning.value || !sql.value.trim()) return
  queryRunning.value = true
  queryError.value = null
  try {
    if (!storage.value && writeMode.value) {
      const response = await ConnectorsService.executeConnectorStatement({
        path: { connector_id: connectorId },
        body: { sql: sql.value },
      })
      statementResult.value = response.data
      queryResult.value = null
      invalidateCatalog()
    } else {
      const response = await ConnectorsService.executeConnectorQuery({
        path: { connector_id: connectorId },
        body: { sql: sql.value, max_rows: 500 },
      })
      queryResult.value = response.data
      statementResult.value = null
    }
  } catch (err) {
    queryResult.value = null
    statementResult.value = null
    queryError.value = extractErrorMessage(err)
  } finally {
    queryRunning.value = false
  }
}

function connectionSummary(connector: ConnectorPublic): string {
  if (connector.driver === "s3")
    return [connector.endpoint, connector.region].join(" · ")
  if (connector.driver === "turso") return connector.endpoint ?? "Turso"
  if (connector.driver === "redis")
    return `${connector.host}:${connector.port} · DB ${connector.database}`
  if (connector.host) {
    return `${connector.username}@${connector.host}:${connector.port}/${connector.database}`
  }
  return connector.path ?? "—"
}

function onSqlKeydown(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
    event.preventDefault()
    void runQuery()
  }
}

function onDeleted() {
  void router.push("/connections")
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div class="flex min-w-0 flex-col gap-1">
        <RouterLink
          to="/connections"
          class="inline-flex items-center gap-1 text-sm text-muted-foreground transition-colors hover:text-foreground"
        >
          <ArrowLeft class="size-4" />
          Connections
        </RouterLink>
        <div class="flex items-center gap-3">
          <h1 class="truncate text-2xl font-bold tracking-tight">
            {{ connector?.name ?? "Connection" }}
          </h1>
          <Badge v-if="connector" variant="secondary" class="font-mono">
            {{ connector.driver }}
          </Badge>
        </div>
        <p
          v-if="connector"
          class="truncate font-mono text-sm text-muted-foreground"
        >
          {{ connectionSummary(connector) }}
        </p>
      </div>
      <div
        v-if="connector?.can_manage"
        class="grid w-full grid-cols-2 gap-2 sm:flex sm:w-auto sm:flex-wrap sm:items-center"
      >
        <Button variant="outline" size="sm" @click="accessOpen = true"
          >Manage access</Button
        >
        <Button
          variant="outline"
          size="sm"
          :disabled="testing"
          @click="testConnection"
        >
          <Loader2 v-if="testing" class="size-4 animate-spin" />
          Test
        </Button>
        <Button variant="outline" size="sm" @click="formOpen = true">
          <Pencil class="size-4" />
          Edit
        </Button>
        <Button variant="outline" size="sm" @click="deleteOpen = true">
          <Trash2 class="size-4" />
          Delete
        </Button>
      </div>
    </div>

    <Alert v-if="connectorQuery.isError.value" variant="destructive">
      Failed to load this connection.
    </Alert>

    <div
      v-else-if="connectorQuery.isPending.value"
      class="grid gap-6 lg:grid-cols-[260px_1fr]"
    >
      <Skeleton class="h-96 rounded-xl" />
      <Skeleton class="h-96 rounded-xl" />
    </div>

    <RedisBrowser
      v-else-if="connector?.driver === 'redis'"
      :key="connector.updated_at ?? connector.id"
      :connector="connector"
    />
    <div
      v-else-if="connector"
      :class="
        storage
          ? 'min-w-0'
          : 'grid items-start gap-6 lg:grid-cols-[260px_minmax(0,1fr)]'
      "
    >
      <aside
        v-if="!storage"
        class="flex min-w-0 flex-col gap-3 rounded-xl border bg-card p-4"
      >
        <div class="flex items-center justify-between gap-2">
          <h2 class="text-sm font-semibold">Catalog</h2>
          <Badge v-if="tables.length" variant="outline">
            {{ tables.length }}
          </Badge>
        </div>

        <div class="grid gap-1.5">
          <Label for="catalog-schema" class="text-xs text-muted-foreground">
            Schema
          </Label>
          <select
            id="catalog-schema"
            v-model="selectedSchema"
            class="h-8 w-full rounded-md border border-input bg-transparent px-2 text-sm text-foreground shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px] dark:bg-input/30"
          >
            <option v-for="schema in schemas" :key="schema" :value="schema">
              {{ schema }}
            </option>
          </select>
        </div>

        <Input
          v-model="tableSearch"
          placeholder="Filter tables…"
          class="h-8 text-xs"
          aria-label="Filter tables"
        />

        <div class="flex max-h-[55vh] min-h-40 flex-col gap-0.5 overflow-auto">
          <p
            v-if="schemasQuery.isPending.value"
            class="p-2 text-xs text-muted-foreground"
          >
            Loading schemas…
          </p>
          <Alert v-else-if="schemasQuery.isError.value" variant="destructive">
            Failed to load schemas.
          </Alert>
          <p
            v-else-if="tablesPending"
            class="p-2 text-xs text-muted-foreground"
          >
            Loading tables…
          </p>
          <Alert v-else-if="tablesError" variant="destructive">
            Failed to load tables.
          </Alert>
          <p
            v-else-if="filteredTables.length === 0"
            class="p-2 text-xs text-muted-foreground"
          >
            No tables found.
          </p>
          <button
            v-for="table in filteredTables"
            :key="table.name"
            type="button"
            :class="[
              'flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm outline-none transition-colors',
              selectedTable?.table.name === table.name &&
              selectedTable?.schema === selectedSchema
                ? 'bg-sidebar-accent font-medium text-sidebar-accent-foreground'
                : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
            ]"
            @click="selectTable(table)"
          >
            <component
              :is="table.kind === 'view' ? Eye : Table2"
              class="size-4 shrink-0 text-muted-foreground"
            />
            <span class="truncate">{{ table.name }}</span>
          </button>
        </div>
      </aside>

      <section class="min-w-0">
        <Tabs v-model="activeTab">
          <div
            :class="{
              'grid grid-cols-[auto_minmax(0,1fr)] items-center gap-2 lg:grid-cols-[230px_minmax(0,1fr)] lg:gap-5':
                storage,
            }"
          >
            <TabsList class="max-w-full overflow-x-auto justify-start">
              <TabsTrigger value="data">{{
                storage ? "Objects" : "Data"
              }}</TabsTrigger>
              <TabsTrigger v-if="!storage" value="schema">Schema</TabsTrigger
              ><TabsTrigger value="sql">SQL console</TabsTrigger>
              <TabsTrigger v-if="connector?.assistant_enabled" value="assistant"
                >Assistant</TabsTrigger
              >
            </TabsList>
            <div
              v-if="storage"
              v-show="activeTab === 'data'"
              id="storage-path"
              class="min-w-0"
            />
          </div>

          <TabsContent v-if="!storage" value="schema"
            ><SchemaExplorer
              :key="selectedSchema"
              :connector-id="connectorId"
              :schema="selectedSchema"
              :tables="tables"
              :selected="selectedTable?.table.name"
              :columns="columnsData?.columns"
              :column-error="columnsError"
              @focus-table="selectTable"
              @browse="activeTab = 'data'"
          /></TabsContent>
          <div
            v-if="connector?.assistant_enabled"
            v-show="activeTab === 'assistant'"
            role="tabpanel"
          >
            <SchemaAssistant
              v-if="selectedTable"
              :key="
                JSON.stringify([selectedTable.schema, selectedTable.table.name])
              "
              :connector-id="connectorId"
              :schema-name="selectedTable.schema"
              :table="selectedTable.table.name"
              @review="reviewDraft"
            />
            <p v-else class="py-8 text-muted-foreground">
              Select a table to ask about its schema or draft a query.
            </p>
          </div>

          <div v-if="storage" v-show="activeTab === 'data'" role="tabpanel">
            <StorageBrowser
              :key="connector.updated_at ?? connector.id"
              :connector="connector"
              @open-sql="reviewDraft"
            />
          </div>
          <TabsContent v-else value="data">
            <div
              v-if="!selectedTable"
              class="flex flex-col items-center justify-center rounded-xl border border-dashed py-20 text-center"
            >
              <div class="mb-4 rounded-full bg-muted p-4">
                <Table2 class="size-8 text-muted-foreground" />
              </div>
              <h3 class="text-lg font-semibold">Select a table</h3>
              <p class="mt-1 text-sm text-muted-foreground">
                Pick a table or view from the catalog to browse its rows.
              </p>
            </div>

            <div v-else class="flex flex-col gap-3">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex min-w-0 items-center gap-2">
                  <Table2 class="size-4 shrink-0 text-mauve" />
                  <span class="truncate font-mono text-sm font-medium">
                    {{ selectedTable.schema }}.{{ selectedTable.table.name }}
                  </span>
                </div>
                <span v-if="rowsData" class="text-xs text-muted-foreground">
                  {{ rowsData.row_count }} rows · {{ rowsData.duration_ms }} ms
                </span>
              </div>

              <details
                v-if="columnsData && columnsData.columns.length"
                class="rounded-lg border bg-card px-3 py-2 text-sm"
              >
                <summary
                  class="cursor-pointer text-xs font-medium text-muted-foreground"
                >
                  {{ columnsData.columns.length }} columns
                </summary>
                <div class="mt-2 flex flex-wrap gap-1.5">
                  <div
                    v-for="column in columnsData.columns"
                    :key="column.name"
                    class="flex items-center gap-1.5 rounded-md border bg-background px-2 py-1 font-mono text-xs"
                  >
                    <span class="font-semibold">{{ column.name }}</span>
                    <span class="text-muted-foreground">
                      {{ column.data_type }}
                    </span>
                    <Badge
                      v-if="column.is_primary_key"
                      variant="outline"
                      class="px-1 py-0 text-[10px] text-yellow"
                    >
                      PK
                    </Badge>
                  </div>
                </div>
              </details>

              <Alert v-if="rowsError" variant="destructive">
                Failed to load rows for this table.
              </Alert>

              <div v-else-if="rowsPending" class="grid gap-2">
                <Skeleton class="h-10 rounded-lg" />
                <Skeleton class="h-64 rounded-lg" />
              </div>

              <template v-else-if="rowsData">
                <ResultGrid
                  :columns="rowsData.columns"
                  :rows="rowsData.rows"
                  empty-message="This table is empty."
                />

                <div class="flex flex-wrap items-center justify-between gap-2">
                  <p class="text-xs text-muted-foreground">
                    Showing
                    {{ rowsData.row_count === 0 ? 0 : offset + 1 }}–{{
                      offset + rowsData.row_count
                    }}
                    rows
                  </p>
                  <div class="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      :disabled="offset === 0 || rowsPending"
                      @click="previousPage"
                    >
                      <ChevronLeft class="size-4" />
                      Previous
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      :disabled="!rowsData.truncated || rowsPending"
                      @click="nextPage"
                    >
                      Next
                      <ChevronRight class="size-4" />
                    </Button>
                  </div>
                </div>
              </template>
            </div>
          </TabsContent>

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
                  Write mode is on — statements are committed to the database.
                  DDL and DML are allowed.
                </Alert>
                <p v-if="storage" class="text-xs text-muted-foreground">
                  DuckDB · Up to 32 files and 32 MiB total per query. Use a
                  filename pattern like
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
                  <Button
                    :disabled="queryRunning || !sql.trim()"
                    @click="runQuery"
                  >
                    <Loader2 v-if="queryRunning" class="size-4 animate-spin" />
                    <Play v-else class="size-4" />
                    {{ writeMode ? "Execute statement" : "Run query" }}
                  </Button>
                </div>
              </div>

              <Alert
                v-if="queryError"
                variant="destructive"
                class="break-words"
              >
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
                  v-if="
                    statementResult.columns && statementResult.columns.length
                  "
                  :columns="statementResult.columns"
                  :rows="statementResult.rows ?? []"
                  empty-message="Statement returned no rows."
                />
              </div>
            </div>
          </TabsContent>
        </Tabs>
      </section>
    </div>

    <Dialog v-model:open="saveOpen">
      <DialogContent>
        <DialogTitle>Save query</DialogTitle>
        <form class="grid gap-3" @submit.prevent="saveQuery">
          <Label for="saved-name">Query name</Label>
          <Input id="saved-name" v-model="saveName" maxlength="80" required />
          <p class="text-sm text-muted-foreground">
            Only you can open this query from Favorites. Remove any secrets
            before saving.
          </p>
          <Button type="submit" :disabled="saving || !saveName.trim()"
            >Save to favorites</Button
          >
        </form>
      </DialogContent>
    </Dialog>
    <AccessDialog
      v-if="accessOpen && connector?.can_manage"
      v-model:open="accessOpen"
      :connector-id="connectorId"
      :name="connector.name"
    />
    <ConnectionFormDialog v-model:open="formOpen" :connector="connector" />
    <DeleteConnectionDialog
      v-if="connector"
      v-model:open="deleteOpen"
      :connector-id="connector.id"
      :name="connector.name"
      @deleted="onDeleted"
    />
  </div>
</template>
