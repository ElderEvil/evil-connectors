<script setup lang="ts">
import { ref } from "vue"
import { TokensService, type ConnectorPublic } from "@/client"
import Button from "@/components/ui/Button.vue"
import Checkbox from "@/components/ui/Checkbox.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogHeader from "@/components/ui/DialogHeader.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"
import useCustomToast from "@/composables/useCustomToast"
import { extractErrorMessage } from "@/utils"

defineProps<{ connections: ConnectorPublic[] }>()
const emit = defineEmits<{ close: []; issued: [] }>()
const name = ref("")
const days = ref("30")
const ids = ref<string[]>([])
const catalog = ref(true)
const query = ref(false)
const pipelines = ref(false)
const assess = ref(false)
const secret = ref("")
const busy = ref(false)
const { showSuccessToast, showErrorToast } = useCustomToast()

async function issue() {
  if (busy.value) return
  busy.value = true
  try {
    const result = await TokensService.createToken({
      body: {
        name: name.value.trim(),
        days: Number(days.value),
        connector_ids: ids.value,
        catalog: catalog.value,
        query: query.value,
        pipelines: pipelines.value,
        assess: pipelines.value && assess.value,
      },
    })
    secret.value = result.data.token
    emit("issued")
  } catch (error) {
    showErrorToast(extractErrorMessage(error))
  } finally {
    busy.value = false
  }
}
async function copy() {
  try {
    await navigator.clipboard.writeText(secret.value)
    showSuccessToast("Token copied")
  } catch {
    showErrorToast("Select the token and copy it manually.")
  }
}
</script>

<template>
  <Dialog open @update:open="!$event && !busy && emit('close')">
    <DialogContent class="max-h-[90dvh] overflow-y-auto">
      <DialogHeader
        ><DialogTitle>{{
          secret ? "Copy your token" : "New MCP token"
        }}</DialogTitle></DialogHeader
      >
      <template v-if="secret">
        <p class="text-sm text-muted-foreground">
          Save this token in your secret manager. You won’t see it again after
          closing.
        </p>
        <code class="select-all rounded-md bg-muted p-3 text-sm break-all">{{
          secret
        }}</code>
        <div class="flex justify-end gap-2">
          <Button variant="outline" @click="copy">Copy token</Button>
          <Button @click="emit('close')">Done</Button>
        </div>
      </template>
      <form v-else class="grid gap-5" @submit.prevent="issue">
        <div class="grid grid-cols-[1fr_7rem] gap-3">
          <div class="grid gap-2">
            <Label for="token-name">Token name</Label
            ><Input
              id="token-name"
              v-model="name"
              maxlength="80"
              placeholder="Hermes"
              required
            />
          </div>
          <div class="grid gap-2">
            <Label for="token-days">Days valid</Label
            ><Input
              id="token-days"
              v-model="days"
              type="number"
              min="1"
              max="365"
              required
            />
          </div>
        </div>
        <fieldset class="grid gap-2">
          <legend class="mb-2 text-sm font-medium">
            Connections · {{ ids.length }} / 32
          </legend>
          <div
            class="grid max-h-44 gap-2 overflow-y-auto rounded-md border p-3"
          >
            <label
              v-for="c in connections"
              :key="c.id"
              class="flex items-center gap-2 text-sm"
            >
              <input
                v-model="ids"
                type="checkbox"
                class="size-4 shrink-0 accent-primary"
                :value="c.id"
                :disabled="ids.length >= 32 && !ids.includes(c.id)"
              />
              <span class="break-all">{{ c.name }}</span
              ><span class="ml-auto text-xs text-muted-foreground">{{
                c.driver
              }}</span>
            </label>
          </div>
        </fieldset>
        <fieldset class="grid gap-3 text-sm">
          <legend class="mb-2 font-medium">Capabilities</legend>
          <label class="flex items-center gap-2"
            ><Checkbox v-model="catalog" />Explore schemas</label
          >
          <label class="flex items-center gap-2"
            ><Checkbox v-model="query" />Run read-only SQL</label
          >
          <label class="flex items-center gap-2"
            ><Checkbox
              v-model="pipelines"
              @update:model-value="!$event && (assess = false)"
            />Inspect pipelines</label
          >
          <p v-if="pipelines" class="text-xs text-muted-foreground">
            Select both endpoints of each pipeline you want to inspect.
          </p>
          <label v-if="pipelines" class="flex items-center gap-2"
            ><Checkbox v-model="assess" />Request Jev assessments when
            enabled</label
          >
          <p v-if="assess" class="text-xs text-muted-foreground">
            This may send sanitized failure evidence to TypeSafe and save an
            assessment.
          </p>
        </fieldset>
        <Button
          type="submit"
          :disabled="
            busy ||
            !ids.length ||
            !name.trim() ||
            !(catalog || query || pipelines)
          "
          >Create token</Button
        >
      </form>
    </DialogContent>
  </Dialog>
</template>
