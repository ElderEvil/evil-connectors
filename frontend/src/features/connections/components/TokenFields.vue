<script setup lang="ts">
import { computed } from "vue"
import type { ConnectionForm } from "../useConnectionForm"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"

const props = defineProps<{ form: ConnectionForm; isEdit: boolean }>()
const kubernetes = computed(() => props.form.values.driver === "kubernetes")
</script>

<template>
  <div class="grid gap-2">
    <Label for="turso-endpoint">{{
      kubernetes ? "ConfigMap URL" : "Database URL"
    }}</Label>
    <Input
      id="turso-endpoint"
      v-model="form.values.endpoint"
      :placeholder="
        kubernetes
          ? 'https://cluster.example/api/v1/namespaces/audit/configmaps/report'
          : 'libsql://my-database.turso.io'
      "
    />
    <p v-if="form.errors.endpoint" class="text-sm text-destructive">
      {{ form.errors.endpoint }}
    </p>
    <p v-if="kubernetes" class="text-xs text-muted-foreground">
      Use the full HTTPS URL of a ConfigMap containing prowler.csv. The token
      only needs permission to read that ConfigMap.
    </p>
    <p v-else class="text-xs text-muted-foreground">
      Use libsql:// or HTTPS. Local servers can use HTTP on localhost or
      127.0.0.1.
    </p>
  </div>
  <div class="grid gap-2">
    <Label for="turso-token">{{
      kubernetes ? "Kubernetes bearer token" : "Database auth token"
    }}</Label>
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
