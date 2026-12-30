<script setup lang="ts">
import { useMutation, useQueryClient } from "@tanstack/vue-query"
import { Loader2 } from "lucide-vue-next"
import { computed, ref, watch } from "vue"
import { z } from "zod"

import {
  type ConnectionTestResult,
  type ConnectorCreate,
  type ConnectorPublic,
  ConnectorsService,
  type ConnectorTest,
  type ConnectorUpdate,
} from "@/client"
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
import LoadingButton from "@/components/ui/LoadingButton.vue"
import useCustomToast from "@/composables/useCustomToast"
import { useZodForm } from "@/lib/form"
import { extractErrorMessage, handleError } from "@/utils"

type ConnectionDriver =
  | "turso"
  | "redis"
  | "clickhouse"
  | "mysql"
  | "mariadb"
  | "postgres"
  | "sqlite"
  | "duckdb"
  | "s3"

const props = defineProps<{ connector?: ConnectorPublic | null }>()
const open = defineModel<boolean>("open", { default: false })

const schema = z
  .object({
    name: z.string().min(1, { message: "Name is required" }),
    driver: z.enum([
      "turso",
      "redis",
      "clickhouse",
      "mysql",
      "mariadb",
      "postgres",
      "sqlite",
      "duckdb",
      "s3",
    ]),
    endpoint: z.string(),
    region: z.string(),
    accessKey: z.string(),
    host: z.string(),
    port: z.coerce
      .number()
      .int()
      .min(1, { message: "Port must be between 1 and 65535" })
      .max(65535, { message: "Port must be between 1 and 65535" }),
    database: z.string(),
    username: z.string(),
    sslmode: z.string().max(32).optional(),
    password: z.string().optional(),
    path: z.string(),
  })
  .superRefine((values, ctx) => {
    if (values.driver === "turso") {
      if (!values.endpoint.trim())
        ctx.addIssue({
          code: "custom",
          path: ["endpoint"],
          message: "Enter a database URL",
        })
      if (
        !values.password &&
        (!props.connector?.has_password ||
          values.endpoint.trim() !== props.connector.endpoint)
      )
        ctx.addIssue({
          code: "custom",
          path: ["password"],
          message: "Enter the database auth token for this URL",
        })
      return
    }
    if (values.driver === "s3") {
      if (!/^https?:\/\/[^/?#@\s]+\/?$/i.test(values.endpoint.trim()))
        ctx.addIssue({
          code: "custom",
          path: ["endpoint"],
          message: "Enter an HTTP or HTTPS endpoint without a path",
        })
      if (!values.accessKey.trim())
        ctx.addIssue({
          code: "custom",
          path: ["accessKey"],
          message: "Access key ID is required",
        })
      if (
        !values.password &&
        (!props.connector?.has_password ||
          values.endpoint.trim() !== props.connector.endpoint)
      )
        ctx.addIssue({
          code: "custom",
          path: ["password"],
          message: "Enter the secret key for this endpoint",
        })
      return
    }
    if (isServer(values.driver)) {
      if (!values.host.trim()) {
        ctx.addIssue({
          code: "custom",
          path: ["host"],
          message: "Host is required",
        })
      }
      if (values.driver === "redis") {
        if (
          !/^[0-9]{1,10}$/.test(values.database.trim()) ||
          Number(values.database) > 2147483647
        )
          ctx.addIssue({
            code: "custom",
            path: ["database"],
            message: "Enter a non-negative database index",
          })
        return
      }
      if (!values.database.trim()) {
        ctx.addIssue({
          code: "custom",
          path: ["database"],
          message: "Database is required",
        })
      }
      if (!values.username.trim()) {
        ctx.addIssue({
          code: "custom",
          path: ["username"],
          message: "Username is required",
        })
      }
      return
    }
    if (!values.path.trim()) {
      ctx.addIssue({
        code: "custom",
        path: ["path"],
        message: "Database file is required",
      })
    }
  })

function initialValues(connector?: ConnectorPublic | null) {
  const driver: ConnectionDriver = connector?.driver ?? "postgres"
  return {
    name: connector?.name ?? "",
    driver,
    endpoint: connector?.endpoint ?? "http://127.0.0.1:9000",
    region: connector?.region ?? "us-east-1",
    accessKey: connector?.access_key_id ?? "",
    host: connector?.host ?? "localhost",
    port: String(connector?.port ?? 5432),
    database: connector?.database ?? "",
    username: connector?.username ?? (driver === "postgres" ? "postgres" : ""),
    sslmode: connector?.sslmode ?? "",
    password: "",
    path: connector?.path ?? "",
  }
}

const queryClient = useQueryClient()
const { showSuccessToast, showErrorToast } = useCustomToast()
const form = useZodForm(schema, initialValues(props.connector))
const testResult = ref<ConnectionTestResult | null>(null)
const testing = ref(false)

const isEdit = computed(() => Boolean(props.connector))
const isPending = computed(() => mutation.isPending.value)

const mutation = useMutation({
  mutationFn: async (payload: {
    id?: string
    body: ConnectorCreate | ConnectorUpdate
  }) => {
    if (payload.id) {
      const response = await ConnectorsService.updateConnector({
        path: { connector_id: payload.id },
        body: payload.body as ConnectorUpdate,
      })
      return response.data
    }
    const response = await ConnectorsService.createConnector({
      body: payload.body as ConnectorCreate,
    })
    return response.data
  },
  onSuccess: (saved) => {
    showSuccessToast(isEdit.value ? "Connection updated" : "Connection created")
    queryClient.invalidateQueries({ queryKey: ["connectors"] })
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] })
    if (saved?.id) {
      queryClient.invalidateQueries({ queryKey: ["connector", saved.id] })
    }
    open.value = false
  },
  onError: (err) => handleError(showErrorToast, err),
})

watch(open, (value) => {
  if (value) {
    form.reset(initialValues(props.connector))
    testResult.value = null
  }
})

function isServer(driver: string) {
  return ["redis", "clickhouse", "mysql", "mariadb", "postgres"].includes(
    driver,
  )
}
watch(
  () => form.values.sslmode,
  (tls, previous) => {
    if (
      form.values.driver === "clickhouse" &&
      form.values.port === (previous === "verify-full" ? "8443" : "8123")
    )
      form.values.port = tls === "verify-full" ? "8443" : "8123"
  },
)
function changeDriver(event: Event) {
  const driver = (event.target as HTMLSelectElement).value
  if (driver === "turso") form.values.endpoint = ""
  if (driver === "s3") form.values.endpoint = "http://127.0.0.1:9000"
  form.values.database = driver === "redis" ? "0" : ""
  form.values.port =
    driver === "redis"
      ? "6379"
      : driver === "postgres"
        ? "5432"
        : driver === "clickhouse"
          ? "8123"
          : "3306"
  form.values.sslmode = ""
  form.values.username = driver === "postgres" ? "postgres" : ""
}
function buildConnectionFields() {
  const driver = form.values.driver as ConnectionDriver
  if (driver === "turso")
    return { driver, endpoint: form.values.endpoint.trim() }
  if (driver === "s3")
    return {
      driver,
      endpoint: form.values.endpoint.trim(),
      region: form.values.region.trim() || "us-east-1",
      access_key_id: form.values.accessKey.trim(),
    }
  if (isServer(driver)) {
    return {
      driver,
      host: form.values.host.trim(),
      port: Number(form.values.port),
      database: form.values.database.trim(),
      username: form.values.username.trim(),
      sslmode: form.values.sslmode?.trim() || null,
      path: null,
    }
  }
  return {
    driver,
    host: null,
    port: null,
    database: null,
    username: null,
    sslmode: null,
    path: form.values.path.trim(),
  }
}

function buildTestBody(): ConnectorTest {
  const body: ConnectorTest = { ...buildConnectionFields() }
  if (props.connector) {
    body.connector_id = props.connector.id
  }
  if (
    (isServer(form.values.driver) ||
      ["s3", "turso"].includes(form.values.driver)) &&
    form.values.password
  ) {
    body.password = form.values.password
  }
  return body
}

async function onTestConnection() {
  if (testing.value || !form.validate()) return
  testing.value = true
  testResult.value = null
  try {
    const response = await ConnectorsService.testConnectorConnection({
      body: buildTestBody(),
    })
    testResult.value = response.data
  } catch (err) {
    testResult.value = {
      ok: false,
      message: extractErrorMessage(err),
    }
  } finally {
    testing.value = false
  }
}

function onSubmit() {
  if (isPending.value || !form.validate()) return
  const fields = buildConnectionFields()
  const name = form.values.name.trim()
  if (props.connector) {
    const body: ConnectorUpdate = { name, ...fields }
    if (
      (isServer(form.values.driver) ||
        ["s3", "turso"].includes(form.values.driver)) &&
      form.values.password
    ) {
      body.password = form.values.password
    }
    mutation.mutate({ id: props.connector.id, body })
    return
  }
  mutation.mutate({
    body: {
      name,
      ...fields,
      password:
        isServer(form.values.driver) ||
        ["s3", "turso"].includes(form.values.driver)
          ? form.values.password || null
          : null,
    },
  })
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-lg">
      <form novalidate @submit.prevent="onSubmit">
        <DialogHeader>
          <DialogTitle>
            {{ isEdit ? "Edit connection" : "New connection" }}
          </DialogTitle>
          <DialogDescription>
            {{
              isEdit
                ? "Update this connection."
                : "Connect a database or S3-compatible store."
            }}
          </DialogDescription>
        </DialogHeader>

        <div class="grid gap-4 py-4">
          <div class="grid gap-2">
            <Label for="connection-name">
              Name <span class="text-destructive">*</span>
            </Label>
            <Input
              id="connection-name"
              v-model="form.values.name"
              placeholder="Production analytics"
              :aria-invalid="!!form.errors.name"
              @blur="form.validateField('name')"
            />
            <p v-if="form.errors.name" class="text-sm text-destructive">
              {{ form.errors.name }}
            </p>
          </div>

          <div class="grid gap-2">
            <Label for="connection-driver">Driver</Label>
            <select
              id="connection-driver"
              :disabled="
                connector?.driver === 's3' ||
                connector?.driver === 'redis' ||
                connector?.driver === 'turso'
              "
              @change="
                changeDriver($event);
                form.values.password = '';
                testResult = null;
                form.clearErrors()
              "
              v-model="form.values.driver"
              class="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm text-foreground shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px] dark:bg-input/30"
            >
              <option v-if="!isEdit || connector?.driver === 's3'" value="s3">
                RustFS / S3
              </option>
              <option
                v-if="!isEdit || connector?.driver === 'redis'"
                value="redis"
              >
                Redis
              </option>
              <option value="clickhouse">ClickHouse</option>
              <option value="mysql">MySQL</option>
              <option value="mariadb">MariaDB</option>
              <option value="postgres">PostgreSQL</option>
              <option
                v-if="!isEdit || connector?.driver === 'turso'"
                value="turso"
              >
                Turso / libSQL
              </option>
              <option value="sqlite">SQLite</option>
              <option value="duckdb">DuckDB</option>
            </select>
          </div>

          <template v-if="isServer(form.values.driver)">
            <div class="grid gap-4 sm:grid-cols-[1fr_120px]">
              <div class="grid gap-2">
                <Label for="connection-host">
                  Host <span class="text-destructive">*</span>
                </Label>
                <Input
                  id="connection-host"
                  v-model="form.values.host"
                  placeholder="localhost"
                  :aria-invalid="!!form.errors.host"
                  @blur="form.validateField('host')"
                />
                <p v-if="form.errors.host" class="text-sm text-destructive">
                  {{ form.errors.host }}
                </p>
              </div>
              <div class="grid gap-2">
                <Label for="connection-port">
                  Port <span class="text-destructive">*</span>
                </Label>
                <Input
                  id="connection-port"
                  v-model="form.values.port"
                  type="number"
                  placeholder="5432"
                  :aria-invalid="!!form.errors.port"
                  @blur="form.validateField('port')"
                />
                <p v-if="form.errors.port" class="text-sm text-destructive">
                  {{ form.errors.port }}
                </p>
              </div>
            </div>

            <div class="grid gap-4 sm:grid-cols-2">
              <div class="grid gap-2">
                <Label for="connection-database">
                  {{
                    form.values.driver === "redis"
                      ? "Database index"
                      : "Database"
                  }}
                  <span class="text-destructive">*</span>
                </Label>
                <Input
                  id="connection-database"
                  v-model="form.values.database"
                  :placeholder="form.values.driver === 'redis' ? '0' : 'app'"
                  :aria-invalid="!!form.errors.database"
                  @blur="form.validateField('database')"
                />
                <p v-if="form.errors.database" class="text-sm text-destructive">
                  {{ form.errors.database }}
                </p>
              </div>
              <div class="grid gap-2">
                <Label for="connection-username">
                  Username
                  <span
                    v-if="form.values.driver !== 'redis'"
                    class="text-destructive"
                    >*</span
                  >
                </Label>
                <Input
                  id="connection-username"
                  v-model="form.values.username"
                  :placeholder="
                    form.values.driver === 'redis'
                      ? 'Optional ACL user'
                      : 'postgres'
                  "
                  :aria-invalid="!!form.errors.username"
                  @blur="form.validateField('username')"
                />
                <p v-if="form.errors.username" class="text-sm text-destructive">
                  {{ form.errors.username }}
                </p>
              </div>
            </div>

            <div class="grid gap-4 sm:grid-cols-2">
              <div class="grid gap-2">
                <Label for="connection-password">Password</Label>
                <Input
                  id="connection-password"
                  v-model="form.values.password"
                  type="password"
                  :placeholder="isEdit ? 'Re-enter if changing servers' : ''"
                />
              </div>
              <div class="grid gap-2">
                <Label for="connection-sslmode">SSL mode</Label>
                <select
                  v-if="form.values.driver !== 'postgres'"
                  id="connection-sslmode"
                  v-model="form.values.sslmode"
                  class="rounded-md border bg-background px-3 text-sm"
                >
                  <option value="">Disabled</option>
                  <option value="verify-full">
                    Verify certificate and host
                  </option>
                </select>
                <Input
                  v-else
                  id="connection-sslmode"
                  v-model="form.values.sslmode"
                  placeholder="prefer (optional)"
                />
              </div>
            </div>
          </template>

          <template v-else-if="form.values.driver === 'turso'">
            <div class="grid gap-2">
              <Label for="turso-endpoint">Database URL</Label>
              <Input
                id="turso-endpoint"
                v-model="form.values.endpoint"
                placeholder="libsql://my-database.turso.io"
              />
              <p v-if="form.errors.endpoint" class="text-sm text-destructive">
                {{ form.errors.endpoint }}
              </p>
              <p class="text-xs text-muted-foreground">
                Use libsql:// or HTTPS. Local servers can use HTTP on localhost
                or 127.0.0.1.
              </p>
            </div>
            <div class="grid gap-2">
              <Label for="turso-token">Database auth token</Label>
              <Input
                id="turso-token"
                type="password"
                autocomplete="new-password"
                v-model="form.values.password"
                :placeholder="isEdit ? 'Re-enter if changing the URL' : ''"
              />
              <p v-if="form.errors.password" class="text-sm text-destructive">
                {{ form.errors.password }}
              </p>
            </div>
          </template>
          <template v-else-if="form.values.driver === 's3'">
            <div class="grid gap-2">
              <Label for="storage-endpoint">Endpoint URL</Label>
              <Input
                id="storage-endpoint"
                v-model="form.values.endpoint"
                placeholder="https://storage.example.com"
              />
              <p v-if="form.errors.endpoint" class="text-sm text-destructive">
                {{ form.errors.endpoint }}
              </p>
              <p class="text-xs text-muted-foreground">
                Use HTTPS for remote storage. The backend connects to this
                address.
              </p>
            </div>
            <div class="grid gap-2">
              <Label for="storage-region">Region</Label>
              <Input
                id="storage-region"
                v-model="form.values.region"
                placeholder="us-east-1"
              />
            </div>
            <div class="grid gap-2">
              <Label for="storage-access">Access key ID</Label>
              <Input
                id="storage-access"
                v-model="form.values.accessKey"
                autocomplete="off"
              />
              <p v-if="form.errors.accessKey" class="text-sm text-destructive">
                {{ form.errors.accessKey }}
              </p>
            </div>
            <div class="grid gap-2">
              <Label for="storage-secret">Secret key</Label>
              <Input
                id="storage-secret"
                v-model="form.values.password"
                type="password"
                autocomplete="new-password"
                :placeholder="isEdit ? 'Re-enter if changing servers' : ''"
              />
              <p v-if="form.errors.password" class="text-sm text-destructive">
                {{ form.errors.password }}
              </p>
            </div>
          </template>
          <div v-else class="grid gap-2">
            <Label for="connection-path">
              Database file <span class="text-destructive">*</span>
            </Label>
            <Input
              id="connection-path"
              v-model="form.values.path"
              :placeholder="
                form.values.driver === 'sqlite'
                  ? 'app.sqlite'
                  : 'analytics.duckdb'
              "
              :aria-invalid="!!form.errors.path"
              @blur="form.validateField('path')"
            />
            <p v-if="form.errors.path" class="text-sm text-destructive">
              {{ form.errors.path }}
            </p>
            <p class="text-xs text-muted-foreground">
              Use a filename without directories (.sqlite, .sqlite3, .db or
              .duckdb). Testing can create the file in your server folder.
            </p>
          </div>

          <Alert
            v-if="testResult"
            :variant="testResult.ok ? 'default' : 'destructive'"
          >
            <div class="font-medium">
              {{
                testResult.ok ? "Connection successful" : "Connection failed"
              }}
            </div>
            <div class="break-words text-muted-foreground">
              <template v-if="testResult.ok">
                <span
                  v-if="testResult.server_version"
                  class="font-mono text-xs"
                >
                  {{ testResult.server_version }}
                </span>
                <span
                  v-if="
                    testResult.latency_ms !== null &&
                    testResult.latency_ms !== undefined
                  "
                >
                  · {{ testResult.latency_ms }} ms
                </span>
              </template>
              <template v-else>{{ testResult.message }}</template>
            </div>
          </Alert>
        </div>

        <DialogFooter class="sm:justify-between">
          <Button
            variant="outline"
            type="button"
            :disabled="testing || isPending"
            @click="onTestConnection"
          >
            <Loader2 v-if="testing" class="size-4 animate-spin" />
            Test connection
          </Button>
          <div class="flex flex-col-reverse gap-2 sm:flex-row">
            <Button
              variant="outline"
              :disabled="isPending"
              @click="open = false"
            >
              Cancel
            </Button>
            <LoadingButton type="submit" :loading="isPending">
              {{ isEdit ? "Save changes" : "Create connection" }}
            </LoadingButton>
          </div>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
