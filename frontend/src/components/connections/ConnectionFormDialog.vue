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

const props = defineProps<{ connector?: ConnectorPublic | null }>()
const open = defineModel<boolean>("open", { default: false })

const schema = z.object({
  name: z.string().min(1, { message: "Name is required" }),
  driver: z.literal("postgres"),
  host: z.string().min(1, { message: "Host is required" }),
  port: z.coerce
    .number()
    .int()
    .min(1, { message: "Port must be between 1 and 65535" })
    .max(65535, { message: "Port must be between 1 and 65535" }),
  database: z.string().min(1, { message: "Database is required" }),
  username: z.string().min(1, { message: "Username is required" }),
  sslmode: z.string().max(32).optional(),
  password: z.string().optional(),
})

function initialValues(connector?: ConnectorPublic | null) {
  return {
    name: connector?.name ?? "",
    driver: "postgres" as const,
    host: connector?.host ?? "localhost",
    port: String(connector?.port ?? 5432),
    database: connector?.database ?? "",
    username: connector?.username ?? "postgres",
    sslmode: connector?.sslmode ?? "",
    password: "",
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

function buildTestBody(): ConnectorTest {
  const body: ConnectorTest = {
    driver: "postgres",
    host: form.values.host.trim(),
    port: Number(form.values.port),
    database: form.values.database.trim(),
    username: form.values.username.trim(),
    sslmode: form.values.sslmode?.trim() || null,
  }
  if (props.connector) {
    body.connector_id = props.connector.id
  }
  if (form.values.password) {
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
  const common = {
    name: form.values.name.trim(),
    driver: "postgres" as const,
    host: form.values.host.trim(),
    port: Number(form.values.port),
    database: form.values.database.trim(),
    username: form.values.username.trim(),
    sslmode: form.values.sslmode?.trim() || null,
  }
  if (props.connector) {
    const body: ConnectorUpdate = { ...common }
    if (form.values.password) {
      body.password = form.values.password
    }
    mutation.mutate({ id: props.connector.id, body })
    return
  }
  mutation.mutate({
    body: {
      ...common,
      password: form.values.password || null,
    },
  })
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-lg">
      <form novalidate @submit.prevent="onSubmit">
        <DialogHeader>
          <DialogTitle>
            {{ isEdit ? "Edit connection" : "New connection" }}
          </DialogTitle>
          <DialogDescription>
            {{
              isEdit
                ? "Update this PostgreSQL connection."
                : "Connect to a PostgreSQL database."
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
              v-model="form.values.driver"
              class="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm text-foreground shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px] dark:bg-input/30"
            >
              <option value="postgres">PostgreSQL</option>
            </select>
          </div>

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
                Database <span class="text-destructive">*</span>
              </Label>
              <Input
                id="connection-database"
                v-model="form.values.database"
                placeholder="app"
                :aria-invalid="!!form.errors.database"
                @blur="form.validateField('database')"
              />
              <p v-if="form.errors.database" class="text-sm text-destructive">
                {{ form.errors.database }}
              </p>
            </div>
            <div class="grid gap-2">
              <Label for="connection-username">
                Username <span class="text-destructive">*</span>
              </Label>
              <Input
                id="connection-username"
                v-model="form.values.username"
                placeholder="postgres"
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
                :placeholder="isEdit ? 'Leave blank to keep existing' : ''"
              />
            </div>
            <div class="grid gap-2">
              <Label for="connection-sslmode">SSL mode</Label>
              <Input
                id="connection-sslmode"
                v-model="form.values.sslmode"
                placeholder="prefer (optional)"
              />
            </div>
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
