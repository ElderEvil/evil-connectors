<script setup lang="ts">
import type { ConnectionForm } from "../useConnectionForm"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"

defineProps<{ form: ConnectionForm }>()
</script>

<template>
  <div class="grid gap-2">
    <Label for="connection-path">
      Database file <span class="text-destructive">*</span>
    </Label>
    <Input
      id="connection-path"
      v-model="form.values.path"
      :placeholder="
        form.values.driver === 'sqlite' ? 'app.sqlite' : 'analytics.duckdb'
      "
      :aria-invalid="!!form.errors.path"
      @blur="form.validateField('path')"
    />
    <p v-if="form.errors.path" class="text-sm text-destructive">
      {{ form.errors.path }}
    </p>
    <p class="text-xs text-muted-foreground">
      Use a filename without directories (.sqlite, .sqlite3, .db or .duckdb).
      Testing can create the file in your server folder.
    </p>
  </div>
</template>
