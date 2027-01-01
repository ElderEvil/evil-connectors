<script setup lang="ts">
import { computed } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { PipelinesService, type PipelinePublic } from "@/client"
import PipelineTime from "./PipelineTime.vue"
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
</script>
<template>
  <div class="flex flex-wrap items-center gap-2 text-xs">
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
      <span>Checked <PipelineTime :value="data.observed_at" /></span>
    </div>
  </div>
</template>
