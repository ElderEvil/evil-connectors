<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query"
import {
  ArrowRight,
  Database,
  Cloud,
  Loader2,
  Pencil,
  Plus,
  Trash2,
} from "lucide-vue-next"
import { computed, ref } from "vue"
import { useRouter } from "vue-router"

import { type ConnectorPublic, ConnectorsService } from "@/client"
import DeleteConnectionDialog from "@/features/connections/components/DeleteConnectionDialog.vue"
import ConnectionFormDialog from "@/features/connections/components/ConnectionFormDialog.vue"
import Alert from "@/components/ui/Alert.vue"
import Badge from "@/components/ui/Badge.vue"
import Button from "@/components/ui/Button.vue"
import Card from "@/components/ui/Card.vue"
import CardContent from "@/components/ui/CardContent.vue"
import CardDescription from "@/components/ui/CardDescription.vue"
import CardHeader from "@/components/ui/CardHeader.vue"
import CardTitle from "@/components/ui/CardTitle.vue"
import Skeleton from "@/components/ui/Skeleton.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"

const router = useRouter()
const { showSuccessToast, showErrorToast } = useCustomToast()

const formOpen = ref(false)
const editing = ref<ConnectorPublic | null>(null)
const deleteOpen = ref(false)
const deleting = ref<ConnectorPublic | null>(null)
const testingId = ref<string | null>(null)

const { data, isPending, isError } = useQuery({
  queryKey: ["connectors"],
  queryFn: async () =>
    (await ConnectorsService.readConnectors({ query: { skip: 0, limit: 100 } }))
      .data,
})

const connectors = computed(() => data.value?.data ?? [])

function openCreate() {
  editing.value = null
  formOpen.value = true
}

function openEdit(connector: ConnectorPublic) {
  editing.value = connector
  formOpen.value = true
}

function openDelete(connector: ConnectorPublic) {
  deleting.value = connector
  deleteOpen.value = true
}

async function testConnection(connector: ConnectorPublic) {
  if (testingId.value) return
  testingId.value = connector.id
  try {
    const response = await ConnectorsService.testSavedConnector({
      path: { connector_id: connector.id },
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
    testingId.value = null
  }
}

function formatDate(value?: string | null): string {
  if (!value) return "—"
  return new Date(value).toLocaleString()
}

function connectionSummary(connector: ConnectorPublic): string {
  if (connector.driver === "s3") return connector.endpoint ?? "S3"
  if (connector.driver === "turso") return connector.endpoint ?? "Turso"
  if (connector.driver === "redis")
    return `${connector.host}:${connector.port} · DB ${connector.database}`
  if (connector.host) {
    return `${connector.host}:${connector.port} / ${connector.database}`
  }
  return connector.path ?? "—"
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 class="text-2xl font-bold tracking-tight">Connections</h1>
        <p class="text-muted-foreground">Browse databases and object storage</p>
      </div>
      <Button @click="openCreate">
        <Plus class="size-4" />
        New connection
      </Button>
    </div>

    <div
      v-if="isPending"
      class="grid grid-cols-[repeat(auto-fill,minmax(min(100%,20rem),1fr))] gap-4"
    >
      <Card v-for="index in 3" :key="index">
        <CardHeader>
          <Skeleton class="h-5 w-40" />
          <Skeleton class="h-4 w-56" />
        </CardHeader>
        <CardContent>
          <Skeleton class="h-9 w-full" />
        </CardContent>
      </Card>
    </div>

    <Alert v-else-if="isError" variant="destructive">
      Failed to load connections. Please try again.
    </Alert>

    <div
      v-else-if="connectors.length === 0"
      class="flex flex-col items-center justify-center rounded-xl border border-dashed py-16 text-center"
    >
      <div class="mb-4 rounded-full bg-muted p-4">
        <Database class="size-8 text-muted-foreground" />
      </div>
      <h3 class="text-lg font-semibold">No connections yet</h3>
      <p class="mt-1 mb-4 text-sm text-muted-foreground">
        Connect PostgreSQL, MySQL, MariaDB, ClickHouse, Redis, SQLite, DuckDB or
        S3-compatible storage.
      </p>
      <Button @click="openCreate">
        <Plus class="size-4" />
        Add your first connection
      </Button>
    </div>

    <div
      v-else
      class="grid grid-cols-[repeat(auto-fill,minmax(min(100%,20rem),1fr))] gap-4"
    >
      <Card v-for="connector in connectors" :key="connector.id" class="min-w-0">
        <CardHeader class="flex items-center gap-3">
          <div class="shrink-0 rounded-lg bg-muted p-2 text-mauve">
            <Cloud v-if="connector.driver === 's3'" class="size-5" />
            <Database v-else class="size-5" />
          </div>
          <div class="min-w-0 flex-1">
            <div class="flex items-center justify-between gap-2">
              <CardTitle class="truncate" :title="connector.name">{{
                connector.name
              }}</CardTitle>
              <Badge variant="secondary" class="font-mono">{{
                connector.driver
              }}</Badge>
            </div>
            <CardDescription
              class="mt-1 truncate font-mono"
              :title="connectionSummary(connector)"
            >
              {{ connectionSummary(connector) }}
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent class="mt-auto flex flex-col gap-4">
          <dl
            class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs"
          >
            <template v-if="connector.username">
              <dt class="text-muted-foreground">User</dt>
              <dd class="truncate font-mono">{{ connector.username }}</dd>
            </template>
            <template v-else-if="connector.driver === 's3'">
              <dt class="text-muted-foreground">Region</dt>
              <dd class="truncate font-mono">{{ connector.region }}</dd>
            </template>
            <dt class="text-muted-foreground">Access</dt>
            <dd>
              {{
                connector.can_manage
                  ? "Manage"
                  : connector.can_write
                    ? "Read / Write"
                    : "Read-only"
              }}
            </dd>
            <dt class="text-muted-foreground">Updated</dt>
            <dd>{{ formatDate(connector.updated_at) }}</dd>
          </dl>

          <div class="flex items-center gap-2">
            <Button
              class="flex-1"
              size="sm"
              @click="router.push(`/connections/${connector.id}`)"
            >
              Open
              <ArrowRight class="size-4" />
            </Button>
            <Button
              v-if="connector.can_manage"
              variant="outline"
              size="sm"
              :disabled="testingId === connector.id"
              @click="testConnection(connector)"
            >
              <Loader2
                v-if="testingId === connector.id"
                class="size-4 animate-spin"
              />
              Test
            </Button>
            <Button
              v-if="connector.can_manage"
              variant="ghost"
              size="icon-sm"
              :aria-label="`Edit ${connector.name}`"
              :title="`Edit ${connector.name}`"
              @click="openEdit(connector)"
            >
              <Pencil class="size-4" />
            </Button>
            <Button
              v-if="connector.can_manage"
              variant="ghost"
              size="icon-sm"
              :aria-label="`Delete ${connector.name}`"
              :title="`Delete ${connector.name}`"
              @click="openDelete(connector)"
            >
              <Trash2 class="size-4" />
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>

    <ConnectionFormDialog v-model:open="formOpen" :connector="editing" />
    <DeleteConnectionDialog
      v-if="deleting"
      v-model:open="deleteOpen"
      :connector-id="deleting.id"
      :name="deleting.name"
      @deleted="deleting = null"
    />
  </div>
</template>
