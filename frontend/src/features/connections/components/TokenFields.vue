<script setup lang="ts">
import { computed } from "vue"
import { tokenFields } from "../tokenFields"
import type { ConnectionForm } from "../useConnectionForm"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"

const props = defineProps<{ form: ConnectionForm; isEdit: boolean }>()
const fields = computed(() => tokenFields(props.form.values.driver))
</script>

<template>
  <div v-if="fields" class="grid gap-2">
    <Label for="turso-endpoint">{{ fields.label }}</Label>
    <Input
      id="turso-endpoint"
      v-model="form.values.endpoint"
      :placeholder="fields.example"
    />
    <p v-if="form.errors.endpoint" class="text-sm text-destructive">
      {{ form.errors.endpoint }}
    </p>
    <p class="text-xs text-muted-foreground">{{ fields.hint }}</p>
  </div>
  <div v-if="fields" class="grid gap-2">
    <Label for="turso-token">{{ fields.token }}</Label>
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
