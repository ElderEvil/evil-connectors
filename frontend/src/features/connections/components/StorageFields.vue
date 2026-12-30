<script setup lang="ts">
import type { ConnectionForm } from "../useConnectionForm"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"

defineProps<{ form: ConnectionForm; isEdit: boolean }>()
</script>

<template>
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
      Use HTTPS for remote storage. The backend connects to this address.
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
