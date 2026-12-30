<script setup lang="ts">
import type { ConnectionForm } from "../useConnectionForm"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"

defineProps<{ form: ConnectionForm; isEdit: boolean }>()
</script>

<template>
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
      Use libsql:// or HTTPS. Local servers can use HTTP on localhost or
      127.0.0.1.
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
