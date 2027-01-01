<script setup lang="ts">
import PipelineTime from "./PipelineTime.vue"
import { computed, watch } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { PipelinesService } from "@/client"
import { useAuth } from "@/stores/auth"
const { user } = useAuth()
const { data, isError } = useQuery({
  queryKey: computed(() => ["pipeline-health", user.value?.id]),
  queryFn: async () => (await PipelinesService.pipelineOverview()).data,
  refetchInterval: 15000,
  gcTime: 0,
})
const emit = defineEmits<{ kuma: [available: boolean] }>()
watch(
  () => data.value?.kuma_available,
  (value) => emit("kuma", !!value),
  { immediate: true },
)
</script>
<template>
  <div v-if="data" class="flex flex-wrap items-center gap-x-5 gap-y-1 text-sm">
    <span class="flex items-center gap-2"
      ><span
        class="size-2 rounded-full"
        :class="data.online ? 'bg-green' : 'bg-peach'"
      />Worker {{ data.online ? "online" : "offline" }}</span
    >
    <span>{{ data.scheduled }} scheduled</span>
    <span>{{ data.running }} running</span>
    <span :class="{ 'text-red': data.failed }">{{ data.failed }} failed</span>
    <span class="text-xs text-muted-foreground sm:ml-auto">
      <template v-if="data.heartbeat"
        >Heartbeat <PipelineTime end :value="data.heartbeat"
      /></template>
      <template v-else>No heartbeat yet</template>
    </span>
  </div>
  <p v-else-if="isError" class="text-sm text-muted-foreground">
    Worker status unavailable
  </p>
</template>
