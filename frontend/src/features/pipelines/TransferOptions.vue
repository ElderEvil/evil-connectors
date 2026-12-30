<script setup lang="ts">
import Input from "@/components/ui/Input.vue"

defineProps<{ incremental: boolean; upsert: boolean }>()
const watermark = defineModel<string | null>("watermark", { required: true })
const keyColumn = defineModel<string | null>("keyColumn", { required: true })
</script>
<template>
  <fieldset
    v-if="incremental || upsert"
    class="grid min-w-0 gap-3 rounded-lg border p-3"
    :class="{ 'sm:grid-cols-2': incremental && upsert }"
  >
    <legend class="px-1 text-xs font-medium text-muted-foreground">
      Transfer options
    </legend>
    <div v-if="incremental" class="space-y-1.5">
      <label class="flex items-center gap-2 font-medium">
        <input
          type="checkbox"
          class="accent-primary"
          :checked="watermark !== null"
          @change="watermark = watermark === null ? '' : null"
        />
        Incremental reads
      </label>
      <template v-if="watermark !== null">
        <Input
          v-model="watermark"
          aria-label="Watermark column"
          placeholder="Watermark column, e.g. event_id"
          pattern="[A-Za-z_][A-Za-z0-9_]{0,62}"
          required
        />
        <p class="text-xs text-muted-foreground">
          Use a unique, increasing integer. Each run reads up to 1,000 newer
          rows.
        </p>
      </template>
    </div>
    <div v-if="upsert" class="space-y-1.5">
      <label class="flex items-center gap-2 font-medium">
        <input
          type="checkbox"
          class="accent-primary"
          :checked="keyColumn !== null"
          @change="keyColumn = keyColumn === null ? '' : null"
        />
        Upsert matching rows
      </label>
      <template v-if="keyColumn !== null">
        <Input
          v-model="keyColumn"
          aria-label="Upsert key"
          placeholder="Unique key, e.g. order_id"
          pattern="[A-Za-z_][A-Za-z0-9_]{0,62}"
          required
        />
        <p class="text-xs text-muted-foreground">
          Select a destination primary or unique key. Only selected columns are
          updated.
        </p>
      </template>
    </div>
  </fieldset>
</template>
