<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query"
import { ref } from "vue"
import { AccessService } from "@/client"
import Button from "@/components/ui/Button.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogHeader from "@/components/ui/DialogHeader.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import DialogDescription from "@/components/ui/DialogDescription.vue"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"
import useCustomToast from "@/composables/useCustomToast"
import { extractErrorMessage } from "@/utils"

const props = defineProps<{ connectorId: string; name: string }>()
const open = defineModel<boolean>("open", { required: true })
const path = { connector_id: props.connectorId }
const { data, isError, isPending, refetch } = useQuery({
  queryKey: ["access", props.connectorId],
  queryFn: async () => (await AccessService.listAccess({ path })).data,
  gcTime: 0,
})
const { showSuccessToast, showErrorToast } = useCustomToast()
const email = ref("")
const keyName = ref("")
const days = ref(30)
const shareWrite = ref(false)
const keyWrite = ref(false)
const busy = ref(false)
const secret = ref("")
const pendingRemoval = ref("")
async function change(action: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  try {
    await action()
    pendingRemoval.value = ""
    await refetch()
  } catch (err) {
    showErrorToast(extractErrorMessage(err))
  } finally {
    busy.value = false
  }
}
function grant() {
  void change(async () => {
    await AccessService.grantAccess({
      path,
      body: { email: email.value.trim(), can_write: shareWrite.value },
    })
    email.value = ""
    shareWrite.value = false
    showSuccessToast("Access updated")
  })
}
function issue() {
  void change(async () => {
    const result = await AccessService.createKey({
      path,
      body: {
        name: keyName.value.trim(),
        days: days.value,
        can_write: keyWrite.value,
      },
    })
    secret.value = result.data.token
    keyName.value = ""
    keyWrite.value = false
  })
}
async function copy() {
  try {
    await navigator.clipboard.writeText(secret.value)
    showSuccessToast("Key copied")
  } catch {
    showErrorToast("Select the key and copy it manually.")
  }
}
function revoke(id: string, kind: "key" | "user") {
  if (pendingRemoval.value !== id) {
    pendingRemoval.value = id
    return
  }
  void change(async () => {
    if (kind === "key")
      await AccessService.revokeKey({ path: { ...path, key_id: id } })
    else await AccessService.revokeAccess({ path: { ...path, user_id: id } })
    showSuccessToast("Access revoked")
  })
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>Manage access</DialogTitle>
        <DialogDescription
          >Access applies only to {{ name }}. Write access includes changing and
          deleting data or objects.</DialogDescription
        >
      </DialogHeader>
      <p v-if="isPending">Loading access…</p>
      <p v-else-if="isError" class="text-destructive">Could not load access.</p>
      <section v-else-if="secret" class="grid gap-3">
        <h3 class="font-medium">Copy your API key now</h3>
        <p class="text-sm text-muted-foreground">
          This key is shown only once. Use it as a Bearer token and store it
          securely.
        </p>
        <Input
          aria-label="New API key"
          readonly
          :model-value="secret"
          class="font-mono"
        />
        <div class="flex justify-end gap-2">
          <Button variant="outline" @click="secret = ''">Done</Button
          ><Button @click="copy">Copy key</Button>
        </div>
      </section>
      <template v-else-if="data">
        <section class="grid gap-3">
          <h3 class="font-medium">People</h3>
          <form class="grid gap-2" @submit.prevent="grant">
            <Label for="share-email">Account email</Label>
            <Input
              id="share-email"
              v-model="email"
              type="email"
              required
              placeholder="name@example.com"
            />
            <div class="flex items-center justify-between gap-2">
              <label class="flex items-center gap-2 text-sm"
                ><input v-model="shareWrite" type="checkbox" />Allow
                writes</label
              >
              <Button size="sm" type="submit" :disabled="busy"
                >Grant or update access</Button
              >
            </div>
          </form>
          <div
            v-for="grant in data.grants"
            :key="grant.user_id"
            class="flex items-center justify-between gap-2 border-t pt-2 text-sm"
          >
            <div class="min-w-0">
              <p class="truncate">{{ grant.email }}</p>
              <p class="text-xs text-muted-foreground">
                {{ grant.can_write ? "Read / Write" : "Read-only" }}
              </p>
            </div>
            <Button
              variant="outline"
              size="sm"
              :disabled="busy"
              @click="revoke(grant.user_id, 'user')"
              >{{
                pendingRemoval === grant.user_id ? "Confirm removal" : "Remove"
              }}</Button
            >
          </div>
        </section>
        <section class="mt-2 grid gap-3 border-t pt-4">
          <h3 class="font-medium">API keys</h3>
          <p class="break-all text-xs text-muted-foreground">
            Connector ID · {{ connectorId }}
          </p>
          <form class="grid gap-2" @submit.prevent="issue">
            <div class="grid grid-cols-[1fr_7rem] gap-2">
              <div class="grid gap-2">
                <Label for="key-name">Key name</Label
                ><Input
                  id="key-name"
                  v-model="keyName"
                  required
                  maxlength="80"
                  placeholder="Coding assistant"
                />
              </div>
              <div class="grid gap-2">
                <Label for="key-days">Days valid</Label
                ><input
                  id="key-days"
                  v-model.number="days"
                  required
                  type="number"
                  min="1"
                  max="365"
                  class="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                />
              </div>
            </div>
            <div class="flex items-center justify-between gap-2">
              <label class="flex items-center gap-2 text-sm"
                ><input v-model="keyWrite" type="checkbox" />Allow writes</label
              >
              <Button
                size="sm"
                type="submit"
                :disabled="busy || !keyName.trim()"
                >Create key</Button
              >
            </div>
          </form>
          <div
            v-for="key in data.keys"
            :key="key.id"
            class="flex items-center justify-between gap-2 border-t pt-2 text-sm"
          >
            <div class="min-w-0">
              <p class="truncate">{{ key.name }}</p>
              <p class="text-xs text-muted-foreground">
                {{ key.can_write ? "Read / Write" : "Read-only" }} ·
                {{
                  Date.parse(key.expires_at) <= Date.now()
                    ? "Expired"
                    : "Expires"
                }}
                {{ new Date(key.expires_at).toLocaleDateString() }}
              </p>
            </div>
            <Button
              variant="outline"
              size="sm"
              :disabled="busy"
              @click="revoke(key.id, 'key')"
              >{{
                pendingRemoval === key.id ? "Confirm revoke" : "Revoke"
              }}</Button
            >
          </div>
        </section>
      </template>
    </DialogContent>
  </Dialog>
</template>
