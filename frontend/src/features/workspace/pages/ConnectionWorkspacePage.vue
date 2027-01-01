<script setup lang="ts">
import { connectionSummary } from "@/features/connections/connectionSummary"
import { drivers } from "@/features/connections/drivers.gen"
import { useSqlConsole } from "../useSqlConsole"
import SqlConsole from "../components/SqlConsole.vue"
import CatalogSidebar from "../components/CatalogSidebar.vue"
import TableData from "../components/TableData.vue"
import KafkaBrowser from "@/features/events/KafkaBrowser.vue"
import MongoBrowser from "@/features/documents/MongoBrowser.vue"
import RedisBrowser from "@/features/keyvalue/RedisBrowser.vue"
import SchemaExplorer from "@/features/workspace/components/SchemaExplorer.vue"
import StorageBrowser from "@/features/storage/StorageBrowser.vue"
import AccessDialog from "@/features/permissions/AccessDialog.vue"
import { useCatalog } from "@/features/workspace/queries"
import { useQuery } from "@tanstack/vue-query"
import {
  ArrowLeft,
  ChevronsUpDown,
  Loader2,
  Pencil,
  Trash2,
} from "lucide-vue-next"
import { computed, ref, watch } from "vue"
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  RouterLink,
  useRoute,
  useRouter,
} from "vue-router"

import { ConnectorsService, DashboardService } from "@/client"
import DeleteConnectionDialog from "@/features/connections/components/DeleteConnectionDialog.vue"
import ConnectionFormDialog from "@/features/connections/components/ConnectionFormDialog.vue"
import SchemaAssistant from "@/features/workspace/components/SchemaAssistant.vue"
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Button from "@/components/ui/Button.vue"
import Skeleton from "@/components/ui/Skeleton.vue"
import Tabs from "@/components/ui/Tabs.vue"
import TabsContent from "@/components/ui/TabsContent.vue"
import TabsList from "@/components/ui/TabsList.vue"
import TabsTrigger from "@/components/ui/TabsTrigger.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"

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

const spec = computed(() => drivers[connector.value?.driver ?? "postgres"])
const storage = computed(() => spec.value.form === "storage")
const accessOpen = ref(false)
const formOpen = ref(false)
const deleteOpen = ref(false)
const testing = ref(false)

const dataPanel = ref<InstanceType<typeof TableData>>()
function leaveRows() {
  return dataPanel.value?.leave() ?? true
}
const catalog = useCatalog(
  connectorId,
  () => !!connector.value && spec.value.catalog,
  typeof route.query.schema === "string" ? route.query.schema : undefined,
  leaveRows,
)
const {
  selectedSchema,
  selectedTable,
  activeTab,
  tables,
  columnsData,
  columnsError,
  selectTable,
  invalidateCatalog,
} = catalog
const { data: directory } = useQuery({
  queryKey: ["connection-switcher", connectorId],
  queryFn: async () =>
    (await DashboardService.readDashboard()).data.connections,
  gcTime: 0,
})
function switchConnection(event: Event) {
  const selector = event.target as HTMLSelectElement
  const id = selector.value
  selector.value = connectorId
  void router.push({ name: "connection", params: { id } })
}
const consoleState = useSqlConsole(
  connectorId,
  connector,
  activeTab,
  invalidateCatalog,
)
const { reviewDraft } = consoleState
const path = { connector_id: connectorId }
function confirmLeave() {
  return (
    !consoleState.queryRunning.value ||
    window.confirm(
      "SQL is still running. Leaving may hide its result without stopping the statement. Leave anyway?",
    )
  )
}
onBeforeRouteLeave(
  (to) => to.name === "login" || (confirmLeave() && leaveRows()),
)
onBeforeRouteUpdate((to) => {
  if (to.params.id !== connectorId) return confirmLeave() && leaveRows()
  if (to.query.table) return leaveRows()
})

watch(
  connector,
  () => {
    void DashboardService.visitConnection({ path }).catch(() =>
      showErrorToast("Could not update recent connections"),
    )
  },
  { once: true, immediate: !!connector.value },
)

watch(
  [router.currentRoute, () => !!connector.value],
  async ([destination, ready], _, onCleanup) => {
    if (!ready || destination.params.id !== connectorId) return
    const { schema, table, tab, saved } = destination.query
    if (
      typeof schema === "string" &&
      typeof table === "string" &&
      spec.value.catalog
    ) {
      selectedSchema.value = schema
      activeTab.value = "data"
      catalog.tableSearch.value = ""
      // The old schema may still be visible until the table query switches.
      const match = () =>
        tables.value.find((t) => t.name === table && t.schema_name === schema)
      const stop = watch(
        match,
        (found) => {
          if (found && selectedSchema.value === schema) selectTable(found)
        },
        { once: true, immediate: !!match(), flush: "post" },
      )
      onCleanup(stop)
    } else if (tab === "assistant" && connector.value?.assistant_enabled) {
      activeTab.value = "assistant"
    } else if (typeof saved === "string" && spec.value.query) {
      try {
        const response = await DashboardService.loadQuery({
          path: { ...path, query_id: saved },
        })
        if (router.currentRoute.value === destination)
          reviewDraft(response.data.sql, response.data.name)
      } catch (err) {
        handleError(showErrorToast, err)
      }
    } else if (tab === "sql") activeTab.value = "sql"
  },
  { immediate: true },
)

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
        <div class="flex min-w-0 items-center gap-3">
          <div
            class="relative flex min-w-0 items-center gap-2 rounded-md has-focus-visible:ring-2 has-focus-visible:ring-ring"
          >
            <h1 class="truncate text-2xl font-bold tracking-tight">
              {{ connector?.name ?? "Connection" }}
            </h1>
            <template v-if="directory?.length">
              <ChevronsUpDown class="size-5 shrink-0 text-muted-foreground" />
              <select
                aria-label="Switch connection"
                title="Switch connection"
                class="absolute inset-0 size-full cursor-pointer bg-background opacity-0"
                :value="connectorId"
                @change="switchConnection"
              >
                <option
                  v-for="source in directory"
                  :key="source.id"
                  :value="source.id"
                >
                  {{ source.name }}
                </option>
              </select>
            </template>
          </div>
          <Badge v-if="connector" variant="secondary" class="font-mono">
            {{ connector.driver }}
          </Badge>
        </div>
        <p
          v-if="connector"
          class="truncate font-mono text-sm text-muted-foreground"
        >
          {{ connectionSummary(connector, "workspace") }}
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
        <Button
          variant="outline"
          size="sm"
          @click="leaveRows() && (formOpen = true)"
        >
          <Pencil class="size-4" />
          Edit
        </Button>
        <Button
          variant="outline"
          size="sm"
          @click="leaveRows() && (deleteOpen = true)"
        >
          <Trash2 class="size-4" />
          Delete
        </Button>
      </div>
    </div>

    <Alert
      v-if="connectorQuery.isError.value && !connector"
      variant="destructive"
    >
      Failed to load this connection.
    </Alert>

    <div
      v-else-if="connectorQuery.isPending.value"
      class="grid gap-6 lg:grid-cols-[260px_1fr]"
    >
      <Skeleton class="h-96 rounded-xl" />
      <Skeleton class="h-96 rounded-xl" />
    </div>

    <section
      v-else-if="connector && spec.form === 'kubernetes'"
      class="space-y-3 rounded-lg border p-5"
    >
      <h2 class="font-semibold">Kubernetes · Prowler report</h2>
      <p class="text-sm">
        This connection reads prowler.csv from the configured ConfigMap. In
        Manage access, create a read-only key for Evil Security.
      </p>
      <p class="text-sm text-muted-foreground">Connection ID</p>
      <code class="select-all break-all">{{ connector.id }}</code>
    </section>
    <KafkaBrowser
      v-else-if="connector && spec.form === 'kafka'"
      :key="connector.updated_at ?? connector.id"
      :connector="connector"
    />
    <MongoBrowser
      v-else-if="connector && spec.form === 'mongodb'"
      :key="connector.updated_at ?? connector.id"
      :connector="connector"
    />
    <RedisBrowser
      v-else-if="connector && spec.form === 'redis'"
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
      <CatalogSidebar v-if="spec.catalog" :catalog="catalog" />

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
              :driver="connector.driver"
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
          <div
            v-else-if="connector"
            v-show="activeTab === 'data'"
            role="tabpanel"
          >
            <TableData
              ref="dataPanel"
              :catalog="catalog"
              :connector="connector"
            />
          </div>
          <SqlConsole
            :state="consoleState"
            :catalog="catalog"
            :connector="connector"
            :storage="storage"
          />
        </Tabs>
      </section>
    </div>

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
