<script setup lang="ts">
import type { ConnectionForm } from "../useConnectionForm"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"

const props = defineProps<{ form: ConnectionForm; isEdit: boolean }>()
function changeMode() {
  props.form.values.username = ""
  props.form.values.password = ""
  props.form.clearErrors()
}
</script>
<template>
  <div class="grid gap-2">
    <Label for="kafka-brokers">Bootstrap brokers</Label>
    <Input
      id="kafka-brokers"
      v-model="form.values.endpoint"
      placeholder="broker-1:9092,broker-2:9092"
      autocomplete="off"
    />
    <p v-if="form.errors.endpoint" class="text-sm text-destructive">
      {{ form.errors.endpoint }}
    </p>
    <p class="text-xs text-muted-foreground">
      Use comma-separated host:port pairs reachable from the server.
    </p>
  </div>
  <div class="grid gap-2">
    <Label for="kafka-mode">Security</Label>
    <select
      id="kafka-mode"
      v-model="form.values.sslmode"
      class="h-9 rounded-md border border-input bg-background px-3 text-sm"
      @change="changeMode"
    >
      <option value="verify-full">TLS · verify server</option>
      <option
        v-for="mode in ['SCRAM-SHA-256', 'SCRAM-SHA-512', 'PLAIN']"
        :key="mode"
        :value="mode"
      >
        TLS + SASL {{ mode }}
      </option>
      <option value="disable">Plaintext · no authentication</option>
    </select>
  </div>
  <div
    v-if="!['disable', 'verify-full'].includes(form.values.sslmode)"
    class="grid gap-4 sm:grid-cols-2"
  >
    <div class="grid gap-2">
      <Label for="kafka-user">Username</Label
      ><Input
        id="kafka-user"
        v-model="form.values.username"
        autocomplete="off"
      />
    </div>
    <div class="grid gap-2">
      <Label for="kafka-password">Password</Label
      ><Input
        id="kafka-password"
        v-model="form.values.password"
        autocomplete="new-password"
        type="password"
        :placeholder="isEdit ? 'Leave blank to keep' : ''"
      />
    </div>
    <p
      v-if="form.errors.password"
      class="text-sm text-destructive sm:col-span-2"
    >
      {{ form.errors.password }}
    </p>
  </div>
</template>
