<script setup lang="ts">
import { useMutation, useQueryClient } from "@tanstack/vue-query"
import { Loader2 } from "lucide-vue-next"
import { computed, ref, watch } from "vue"

import {
  type ConnectionTestResult,
  type ConnectorCreate,
  type ConnectorPublic,
  ConnectorsService,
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

import { extractErrorMessage, handleError } from "@/utils"

import ServerFields from "./ServerFields.vue"
import KafkaFields from "./KafkaFields.vue"
import MongoFields from "./MongoFields.vue"
import TokenFields from "./TokenFields.vue"
import StorageFields from "./StorageFields.vue"
import FileFields from "./FileFields.vue"
import { drivers } from "../drivers.gen"
import { useConnectionForm } from "../useConnectionForm"

const props = defineProps<{ connector?: ConnectorPublic | null }>()
const open = defineModel<boolean>("open", { default: false })

const queryClient = useQueryClient()
const { showSuccessToast, showErrorToast } = useCustomToast()
const { form, reset, choices, driverSpec, changeDriver, fields } =
  useConnectionForm(() => props.connector)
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
    reset()
    testResult.value = null
  }
})

async function onTestConnection() {
  if (testing.value || !form.validate()) return
  testing.value = true
  testResult.value = null
  try {
    const response = await ConnectorsService.testConnectorConnection({
      body: { ...fields(), connector_id: props.connector?.id },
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
  const body = { name: form.values.name.trim(), ...fields() }
  if (props.connector) mutation.mutate({ id: props.connector.id, body })
  else mutation.mutate({ body })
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
                : "Choose a driver and enter the connection settings."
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
              :disabled="isEdit && driverSpec.fixedDriver"
              @change="
                changeDriver($event);
                testResult = null
              "
              v-model="form.values.driver"
              class="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm text-foreground shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px] dark:bg-input/30"
            >
              <option v-for="id in choices" :key="id" :value="id">
                {{ drivers[id].label }}
              </option>
            </select>
          </div>
          <ServerFields
            v-if="driverSpec.port !== null"
            :form="form"
            :is-edit="isEdit"
          />
          <KafkaFields
            v-else-if="driverSpec.form === 'kafka'"
            :form="form"
            :is-edit="isEdit"
          />
          <MongoFields
            v-else-if="driverSpec.form === 'mongodb'"
            :form="form"
            :is-edit="isEdit"
          />
          <TokenFields
            v-else-if="
              driverSpec.form === 'turso' || driverSpec.form === 'kubernetes'
            "
            :form="form"
            :is-edit="isEdit"
          />
          <StorageFields
            v-else-if="driverSpec.form === 'storage'"
            :form="form"
            :is-edit="isEdit"
          />
          <FileFields v-else :form="form" />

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
