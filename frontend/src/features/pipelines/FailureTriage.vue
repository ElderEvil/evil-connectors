<script setup lang="ts">
import SqlViewer from "@/features/workspace/components/SqlViewer.vue"
import { computed, ref } from "vue"
import { useMutation, useQueryClient } from "@tanstack/vue-query"
import { AxiosError } from "axios"
import { Sparkles } from "lucide-vue-next"
import { PipelinesService, type PipelinePublic, type RunPublic } from "@/client"
import Button from "@/components/ui/Button.vue"

const preview = ref(false)
const props = defineProps<{
  driver?: string | null
  pid: string
  run: RunPublic
  job?: PipelinePublic
}>()
const eligible = computed(
  () =>
    props.job?.status === "failed" &&
    !props.job.bucket &&
    props.job.last_run === props.run.started_at &&
    props.run.phase === "writing destination",
)
const {
  data: check,
  isPending: checking,
  isError: checkFailed,
  mutate: inspect,
} = useMutation({
  mutationFn: async () =>
    (
      await PipelinesService.checkPipelineDestination({
        path: { pid: props.pid, run_id: props.run.id },
      })
    ).data,
  retry: false,
  gcTime: 0,
})
const findings = {
  missing: [
    "Destination table missing",
    "The current catalog has no matching table. Verify the target name before creating it.",
  ],
  missing_columns: [
    "Output columns missing",
    "Compare the projected names with the destination columns before retrying.",
  ],
  not_visible: [
    "Target not visible",
    "Check the database, schema and catalog permissions. The table may exist.",
  ],
  unavailable: [
    "Catalog unavailable",
    "Test the destination connection and check database permissions.",
  ],
  present: [
    "Target found",
    "Review column names, types and constraints in the destination.",
  ],
  matched: [
    "Output names match",
    "Check types, constraints and database write privileges before retrying.",
  ],
}
const blocked = computed(
  () =>
    check.value?.status === "missing" ||
    check.value?.status === "missing_columns",
)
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
    return "Recheck the destination or wait a minute between assessment requests."
  if (status === 403 || status === 404)
    return "Check that you still have access to both connections."
  return "Jev is unavailable. Review the failed phase and check for partial writes before retrying."
})
</script>
<template>
  <section
    v-if="eligible && job"
    class="my-3 space-y-2 rounded-lg border bg-card p-3 break-normal"
    aria-label="Destination check"
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <strong class="text-sm">Destination · {{ job.target }}</strong>
      <Button
        variant="outline"
        size="sm"
        :disabled="checking || isPending"
        @click="inspect()"
        >{{
          checking
            ? "Checking…"
            : check || checkFailed
              ? "Recheck"
              : "Check destination"
        }}</Button
      >
    </div>
    <p v-if="checkFailed" role="alert" class="text-peach">
      Check your source access and destination write permission, then refresh
      history.
    </p>
    <template v-else-if="check">
      <p
        role="status"
        class="font-medium"
        :class="
          check.status === 'matched' || check.status === 'present'
            ? 'text-teal'
            : 'text-peach'
        "
      >
        {{ findings[check.status][0] }}
      </p>
      <p>{{ findings[check.status][1] }}</p>
      <p v-if="check.missing_columns?.length" class="break-all font-mono">
        {{ check.missing_columns.join(", ") }}
      </p>
      <details
        v-if="check.draft"
        @toggle="preview = ($event.target as HTMLDetailsElement).open"
      >
        <summary class="cursor-pointer text-lavender">Preview SQL</summary>
        <SqlViewer
          v-if="preview"
          class="my-2"
          :sql="check.draft"
          :driver="driver"
        />
        <p class="text-xs text-muted-foreground">
          Review inferred types and add any required constraints. This draft
          never runs automatically.
        </p>
      </details>
      <RouterLink
        class="inline-block text-lavender hover:underline"
        :to="'/connections/' + job.destination_id"
        >Open destination</RouterLink
      >
    </template>
    <p v-else class="text-xs text-muted-foreground">
      Inspect the current catalog without running the pipeline or contacting
      Jev.
    </p>
  </section>
  <section
    v-if="result || (run.jev_available && (!eligible || (check && !blocked)))"
    class="my-3 space-y-2 rounded-lg border bg-card p-3 break-normal"
    aria-label="Jev triage"
  >
    <div class="flex flex-wrap items-center gap-2">
      <Sparkles class="size-4 text-mauve" aria-hidden="true" />
      <strong class="text-sm">{{
        result && eligible ? "Saved Jev assessment" : "Jev triage"
      }}</strong>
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
        <p v-if="result.evidence.destination_visible != null">
          Target visible ·
          {{ result.evidence.destination_visible ? "Yes" : "No" }}
        </p>
        <p v-if="result.evidence.column_names_match">Output names matched</p>
        <p>{{ result.model }} · {{ result.policy }}</p>
        <p>{{ new Date(result.assessed_at).toLocaleString() }}</p>
      </details>
    </template>
    <template v-else>
      <p class="text-xs leading-relaxed text-muted-foreground">
        Send TypeSafe the failure phase, trigger, duration range and summary
        counts from up to five earlier attempts.
        <template v-if="eligible"
          >The catalog is rechecked and visibility and column match flags may be
          sent.</template
        >
        SQL, errors, names and rows stay private.
      </p>
      <Button
        variant="outline"
        size="sm"
        :disabled="isPending || checking"
        @click="mutate()"
        >{{ isPending ? "Assessing…" : "Assess with Jev" }}</Button
      >
      <p v-if="isError" role="alert" class="text-sm text-peach">
        {{ failure }}
      </p>
    </template>
  </section>
</template>
