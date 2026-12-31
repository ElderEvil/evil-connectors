<script setup lang="ts">
import { computed } from "vue"
import { useMutation, useQueryClient } from "@tanstack/vue-query"
import { AxiosError } from "axios"
import { Sparkles } from "lucide-vue-next"
import { PipelinesService, type RunPublic } from "@/client"
import Button from "@/components/ui/Button.vue"

const props = defineProps<{ pid: string; run: RunPublic }>()
const cache = useQueryClient()
const { data, isPending, isError, error, mutate } = useMutation({
  mutationFn: async () =>
    (
      await PipelinesService.triagePipelineRun({
        path: { pid: props.pid, run_id: props.run.id },
      })
    ).data,
  retry: false,
  gcTime: 0,
  onSuccess: () => cache.invalidateQueries({ queryKey: ["pipeline-history"] }),
})
const result = computed(() => props.run.assessment ?? data.value)
const checks = {
  access: [
    "Check permissions",
    "Confirm the owner can still read the source and write to the destination.",
  ],
  source: [
    "Inspect the source",
    "Check source availability and permissions. Compare the input with the expected format.",
  ],
  destination: [
    "Inspect the destination",
    "Look for partial writes before retrying. Check the target schema, constraints and write permissions.",
  ],
  recurring: [
    "Compare earlier failures",
    "Compare the last few attempts in this phase. Check what changed since the last successful transfer.",
  ],
  review: [
    "Human review needed",
    "Review the run with the connector owner. Verify the destination before deciding whether to retry.",
  ],
} as const
const next = computed(() =>
  result.value?.review_required ? "review" : (result.value?.choice ?? "review"),
)
const duration = {
  under_1s: "under 1 s",
  "1_to_15s": "1–15 s",
  over_15s: "over 15 s",
  unknown: "duration unknown",
}
const failure = computed(() => {
  const status =
    error.value instanceof AxiosError ? error.value.response?.status : undefined
  if (status === 409)
    return "An assessment was requested recently. Wait a minute before trying again."
  if (status === 403 || status === 404)
    return "Check that you still have access to both connections."
  return "Jev is unavailable. Review the failed phase and check for partial writes before retrying."
})
</script>
<template>
  <section
    v-if="result || run.jev_available"
    class="my-3 space-y-2 rounded-lg border bg-card p-3 break-normal"
    aria-label="Jev triage"
  >
    <div class="flex flex-wrap items-center gap-2">
      <Sparkles class="size-4 text-mauve" aria-hidden="true" />
      <strong class="text-sm">Jev triage</strong>
      <span
        v-if="result"
        class="ml-auto rounded-md bg-muted px-2 py-1 text-xs tabular-nums"
        :class="result.review_required ? 'text-peach' : 'text-teal'"
        >{{ Math.round(result.confidence * 100) }}% confidence</span
      >
    </div>
    <template v-if="result">
      <p
        class="font-medium"
        :class="result.review_required ? 'text-peach' : 'text-lavender'"
      >
        {{ checks[next][0] }}
      </p>
      <p>{{ checks[next][1] }}</p>
      <p
        v-if="result.review_required && result.choice !== 'review'"
        class="text-xs text-muted-foreground"
      >
        Tentative suggestion · {{ checks[result.choice][0] }}
      </p>
      <details class="text-xs text-muted-foreground">
        <summary class="cursor-pointer hover:text-foreground">
          Evidence and decision
        </summary>
        <p class="mt-2 first-letter:uppercase">
          {{ result.evidence.phase }} · {{ result.evidence.trigger }} ·
          {{ duration[result.evidence.duration] }}
        </p>
        <p v-if="!result.evidence.earlier_attempts">
          No earlier completed attempts
        </p>
        <p v-else>
          {{ result.evidence.earlier_failures }} of
          {{ result.evidence.earlier_attempts }} earlier attempts failed ·
          {{ result.evidence.same_phase_failures }} in this phase
        </p>
        <p>{{ result.model }} · {{ result.policy }}</p>
        <p>{{ new Date(result.assessed_at).toLocaleString() }}</p>
      </details>
    </template>
    <template v-else>
      <p class="text-xs leading-relaxed text-muted-foreground">
        Send TypeSafe the failure phase, trigger, duration range and summary
        counts from up to five earlier attempts. SQL, errors, names and rows
        stay private.
      </p>
      <Button
        variant="outline"
        size="sm"
        :disabled="isPending"
        @click="mutate()"
        >{{ isPending ? "Assessing…" : "Assess with Jev" }}</Button
      >
      <p v-if="isError" role="alert" class="text-sm text-peach">
        {{ failure }}
      </p>
    </template>
  </section>
</template>
