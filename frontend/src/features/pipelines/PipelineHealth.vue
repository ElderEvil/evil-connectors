<script setup lang="ts">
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
  <RouterLink
    v-if="data"
    to="/pipelines"
    class="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border bg-card px-4 py-3 text-sm hover:border-lavender"
  >
    <strong>Pipelines</strong>
    <span
      :title="
        data.heartbeat
          ? 'Last heartbeat ' + new Date(data.heartbeat).toLocaleString()
          : 'No heartbeat received'
      "
      class="flex items-center gap-2"
      ><span
        class="size-2 rounded-full"
        :class="data.online ? 'bg-green' : 'bg-peach'"
      />Worker {{ data.online ? "online" : "offline" }}</span
    >
    <span>{{ data.scheduled }} scheduled</span
    ><span>{{ data.running }} running</span
    ><span :class="{ 'text-red': data.failed }">{{ data.failed }} failed</span>
    <span class="text-xs text-muted-foreground sm:ml-auto">{{
      data.heartbeat
        ? "Heartbeat " + new Date(data.heartbeat).toLocaleString()
        : "No heartbeat yet"
    }}</span>
  </RouterLink>
  <p v-else-if="isError" class="text-sm text-muted-foreground">
    Worker status unavailable
  </p>
</template>
