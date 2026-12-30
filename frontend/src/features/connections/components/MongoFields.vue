<script setup lang="ts">
import type { ConnectionForm } from "../useConnectionForm"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"

defineProps<{ form: ConnectionForm; isEdit: boolean }>()
</script>
<template>
  <div class="grid gap-2">
    <Label for="mongo-uri">MongoDB URI</Label>
    <Input
      id="mongo-uri"
      v-model="form.values.endpoint"
      placeholder="mongodb://localhost:27017/shop"
      autocomplete="off"
    />
    <p v-if="form.errors.endpoint" class="text-sm text-destructive">
      {{ form.errors.endpoint }}
    </p>
    <p class="text-xs text-muted-foreground">
      Include one database. Use mongodb+srv:// for SRV or add ?tls=true for TLS.
      Add authSource=admin if needed. Enter credentials separately.
    </p>
  </div>
  <div class="grid gap-4 sm:grid-cols-2">
    <div class="grid gap-2">
      <Label for="mongo-user">Username</Label
      ><Input
        id="mongo-user"
        v-model="form.values.username"
        placeholder="Optional"
        autocomplete="off"
      />
    </div>
    <div class="grid gap-2">
      <Label for="mongo-password">Password</Label
      ><Input
        id="mongo-password"
        v-model="form.values.password"
        type="password"
        autocomplete="new-password"
        :placeholder="isEdit ? 'Re-enter if URI or user changes' : 'Optional'"
      />
    </div>
  </div>
  <p v-if="form.errors.password" class="text-sm text-destructive">
    {{ form.errors.password }}
  </p>
</template>
