<script setup lang="ts">
import type { ConnectionForm } from "../useConnectionForm"
import Input from "@/components/ui/Input.vue"
import Label from "@/components/ui/Label.vue"

defineProps<{ form: ConnectionForm; isEdit: boolean }>()
</script>

<template>
  <div class="grid gap-4 sm:grid-cols-[1fr_120px]">
    <div class="grid gap-2">
      <Label for="connection-host">
        Host <span class="text-destructive">*</span>
      </Label>
      <Input
        id="connection-host"
        v-model="form.values.host"
        placeholder="localhost"
        :aria-invalid="!!form.errors.host"
        @blur="form.validateField('host')"
      />
      <p v-if="form.errors.host" class="text-sm text-destructive">
        {{ form.errors.host }}
      </p>
    </div>
    <div class="grid gap-2">
      <Label for="connection-port">
        Port <span class="text-destructive">*</span>
      </Label>
      <Input
        id="connection-port"
        v-model="form.values.port"
        type="number"
        placeholder="5432"
        :aria-invalid="!!form.errors.port"
        @blur="form.validateField('port')"
      />
      <p v-if="form.errors.port" class="text-sm text-destructive">
        {{ form.errors.port }}
      </p>
    </div>
  </div>

  <div class="grid gap-4 sm:grid-cols-2">
    <div class="grid gap-2">
      <Label for="connection-database">
        {{ form.values.driver === "redis" ? "Database index" : "Database" }}
        <span class="text-destructive">*</span>
      </Label>
      <Input
        id="connection-database"
        v-model="form.values.database"
        :placeholder="form.values.driver === 'redis' ? '0' : 'app'"
        :aria-invalid="!!form.errors.database"
        @blur="form.validateField('database')"
      />
      <p v-if="form.errors.database" class="text-sm text-destructive">
        {{ form.errors.database }}
      </p>
    </div>
    <div class="grid gap-2">
      <Label for="connection-username">
        Username
        <span v-if="form.values.driver !== 'redis'" class="text-destructive"
          >*</span
        >
      </Label>
      <Input
        id="connection-username"
        v-model="form.values.username"
        :placeholder="
          form.values.driver === 'redis' ? 'Optional ACL user' : 'postgres'
        "
        :aria-invalid="!!form.errors.username"
        @blur="form.validateField('username')"
      />
      <p v-if="form.errors.username" class="text-sm text-destructive">
        {{ form.errors.username }}
      </p>
    </div>
  </div>

  <div class="grid gap-4 sm:grid-cols-2">
    <div class="grid gap-2">
      <Label for="connection-password">Password</Label>
      <Input
        id="connection-password"
        v-model="form.values.password"
        type="password"
        :placeholder="isEdit ? 'Re-enter if changing servers' : ''"
      />
    </div>
    <div class="grid gap-2">
      <Label for="connection-sslmode">SSL mode</Label>
      <select
        v-if="form.values.driver !== 'postgres'"
        id="connection-sslmode"
        v-model="form.values.sslmode"
        class="rounded-md border bg-background px-3 text-sm"
      >
        <option value="">Disabled</option>
        <option value="verify-full">Verify certificate and host</option>
      </select>
      <Input
        v-else
        id="connection-sslmode"
        v-model="form.values.sslmode"
        placeholder="prefer (optional)"
      />
    </div>
  </div>
</template>
