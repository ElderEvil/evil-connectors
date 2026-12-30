<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { PipelinesService, type PipelinePublic } from "@/client"
import Button from "@/components/ui/Button.vue"
import { useAuth } from "@/stores/auth"
const props = defineProps<{ job: PipelinePublic }>()
const { user } = useAuth()
const { data, isError, isFetching, refetch } = useQuery({
  queryKey: computed(() => [
    "pipeline-lag",
    user.value?.id,
    props.job.id,
    props.job.source_id,
    props.job.stream,
    props.job.next_offset,
    props.job.last_run,
  ]),
  queryFn: async () =>
    (await PipelinesService.pipelineLag({ path: { pid: props.job.id } })).data,
  enabled: false,
  retry: false,
  gcTime: 0,
})
const seconds = ref(0)
watch(
  () => props.job.retry_count && props.job.next_run,
  (next, _, cleanup) => {
    if (!next) return
    const tick = () => {
      seconds.value = Math.ceil((Date.parse(next) - Date.now()) / 1000)
    }
    tick()
    const timer = setInterval(tick, 1000)
    cleanup(() => clearInterval(timer))
  },
  { immediate: true },
)
</script>
<template>
  <div class="flex flex-wrap items-center gap-x-3 gap-y-1 break-normal">
    <span v-if="!job.next_run">Paused</span>
    <span v-else-if="job.retry_count" class="text-peach"
      >Retry {{ job.retry_count }} of 3
      {{ seconds > 0 ? "in " + seconds + "s" : "· Awaiting worker" }}</span
    >
    <span v-else
      >Enabled · Next poll {{ new Date(job.next_run).toLocaleString() }}</span
    >
    <Button
      variant="outline"
      size="sm"
      :disabled="isFetching"
      @click="refetch()"
      >{{ isFetching ? "Checking…" : "Check lag" }}</Button
    >
    <span v-if="isError" role="alert" class="text-red"
      >Lag unavailable. Check broker and source access.</span
    >
    <div
      v-else-if="data"
      role="status"
      class="flex flex-wrap gap-x-3 tabular-nums"
    >
      <strong v-if="data.state === 'ready'" class="text-teal"
        >Lag {{ data.lag }} offsets</strong
      >
      <span v-else class="text-peach">{{
        data.state === "expired"
          ? "Checkpoint outside retained range"
          : "No checkpoint yet"
      }}</span>
      <span>Earliest {{ data.earliest }} · End {{ data.end }}</span>
      <span>Checked {{ new Date(data.observed_at).toLocaleTimeString() }}</span>
    </div>
  </div>
</template>
