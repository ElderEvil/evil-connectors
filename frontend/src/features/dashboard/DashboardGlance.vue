<script setup lang="ts">
import { computed } from "vue"
import { useQuery } from "@tanstack/vue-query"
import {
  ArrowUpRight,
  CheckCircle2,
  CircleAlert,
  Clock,
  LoaderCircle,
  WifiOff,
} from "lucide-vue-next"
import { PipelinesService, type Dashboard } from "@/client"
import { useAuth } from "@/stores/auth"
import Button from "@/components/ui/Button.vue"
import ActivityChart from "./ActivityChart.vue"

const props = defineProps<{ dashboard: Dashboard }>()
const shared = computed(
  () => props.dashboard.connections.filter((c) => c.shared).length,
)
const { user } = useAuth()
const polling = { refetchInterval: 15000, gcTime: 0 }
const {
  data: health,
  isError: healthError,
  failureCount: healthFailures,
  refetch: retryHealth,
} = useQuery({
  ...polling,
  queryKey: computed(() => ["pipeline-health", user.value?.id]),
  queryFn: async () => (await PipelinesService.pipelineOverview()).data,
})
const {
  data: metrics,
  isError: metricsError,
  failureCount: metricsFailures,
  refetch: retryMetrics,
} = useQuery({
  ...polling,
  queryKey: computed(() => [
    "pipeline-metrics",
    user.value?.id,
    undefined,
    "24h",
  ]),
  queryFn: async () =>
    (await PipelinesService.pipelineMetrics({ query: { window: "24h" } })).data,
})
const refreshFailed = computed(() => healthError.value || metricsError.value)
function retryPipelines() {
  if (healthError.value) void retryHealth()
  if (metricsError.value) void retryMetrics()
}
const scheduled = computed(() =>
  healthError.value ? undefined : health.value?.scheduled,
)
function count(n: number, singular: string, plural = singular + "s") {
  return n + " " + (n === 1 ? singular : plural)
}
</script>
<template>
  <div class="space-y-4">
    <div
      class="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground sm:min-h-5"
    >
      <RouterLink to="/connections" class="hover:underline"
        >{{ count(dashboard.connections.length, "connection")
        }}<span v-if="shared"> ({{ shared }} shared with you)</span></RouterLink
      >
      <template v-if="dashboard.saved.length"
        ><span aria-hidden="true" class="hidden sm:inline">·</span
        ><RouterLink to="/queries" class="hover:underline">{{
          count(dashboard.saved.length, "saved query", "saved queries")
        }}</RouterLink></template
      >
      <template v-if="scheduled"
        ><span aria-hidden="true" class="hidden sm:inline">·</span
        ><RouterLink to="/pipelines" class="hover:underline">{{
          count(scheduled, "scheduled pipeline")
        }}</RouterLink></template
      >
    </div>
    <div class="grid gap-4 lg:grid-cols-2">
      <section
        aria-label="Query activity"
        class="flex min-h-[16.125rem] min-w-0 flex-col rounded-xl border bg-card p-4 sm:min-h-60"
      >
        <header class="flex items-center justify-between">
          <h2 class="font-semibold">Queries</h2>
          <span class="text-xs text-muted-foreground">Last 7 days · UTC</span>
        </header>
        <ActivityChart :activity="dashboard.activity">
          <template #default="{ total }"
            ><strong
              v-if="total"
              class="text-lg font-semibold tracking-tight"
              >{{ count(total, "query", "queries") }}</strong
            ></template
          >
          <template #empty
            ><p class="my-auto text-sm text-muted-foreground">
              No queries this week
            </p></template
          >
        </ActivityChart>
      </section>
      <section
        aria-label="Pipeline activity"
        class="flex min-h-[16.125rem] min-w-0 flex-col rounded-xl border bg-card p-4 sm:min-h-60"
      >
        <header class="flex items-center justify-between">
          <h2 class="font-semibold">
            <RouterLink
              to="/pipelines"
              class="flex items-center gap-1 hover:underline"
              >Pipelines <ArrowUpRight class="size-4"
            /></RouterLink>
          </h2>
          <span
            v-if="refreshFailed && health && metrics"
            role="status"
            class="flex items-center gap-2 text-xs text-muted-foreground"
          >
            Could not refresh
            <button
              class="font-medium text-foreground underline underline-offset-2"
              @click="retryPipelines"
            >
              Retry
            </button>
          </span>
          <span v-else class="text-xs text-muted-foreground"
            >Last 24 hours</span
          >
        </header>
        <div
          v-if="refreshFailed && (!health || !metrics)"
          role="alert"
          class="my-auto flex flex-wrap items-center gap-2 text-sm"
        >
          <strong v-if="health && !healthError && !health.online"
            >Worker offline</strong
          >
          <strong v-else-if="!healthError && health?.failed"
            >{{ count(health.failed, "pipeline") }} failed</strong
          >
          Could not load pipeline
          {{
            healthError && metricsError
              ? "data"
              : healthError
                ? "status"
                : "runs"
          }}.
          <Button variant="outline" size="sm" @click="retryPipelines"
            >Retry</Button
          >
        </div>
        <ActivityChart
          v-else-if="health && metrics"
          :activity="metrics.buckets"
        >
          <template #default="{ total, failed }">
            <strong
              class="flex items-center gap-1.5 text-lg font-semibold tracking-tight"
            >
              <template
                v-if="refreshFailed || healthFailures || metricsFailures"
                ><Clock class="size-4" />Last known activity</template
              >
              <template v-else-if="!health.online"
                ><WifiOff class="size-5 text-red" />Worker offline</template
              >
              <template v-else-if="health.failed"
                ><CircleAlert class="size-5 text-red" />{{
                  count(health.failed, "pipeline")
                }}
                failed</template
              >
              <template v-else-if="health.running"
                ><LoaderCircle class="size-4" />{{ health.running }}
                running</template
              >
              <template v-else-if="failed"
                ><CircleAlert class="size-4 text-peach" />Earlier runs
                failed</template
              >
              <template v-else-if="total"
                ><CheckCircle2 class="size-5 text-green" />All runs
                succeeded</template
              >
              <template v-else
                ><Clock class="size-4" />No completed runs</template
              >
            </strong>
          </template>
          <template #empty>
            <div class="my-auto text-sm text-muted-foreground">
              <p>
                {{
                  scheduled || health.failed || health.running
                    ? "Review runs and schedules on the Pipelines page."
                    : "Run a pipeline to see hourly results here."
                }}
              </p>
              <RouterLink
                to="/pipelines"
                class="mt-2 inline-flex items-center gap-1 font-medium text-foreground hover:underline"
                >View pipelines <ArrowUpRight class="size-4"
              /></RouterLink>
            </div>
          </template>
        </ActivityChart>
        <div
          v-else
          aria-label="Loading pipeline activity"
          class="mt-3 flex-1 animate-pulse rounded-md bg-muted"
        />
      </section>
    </div>
  </div>
</template>
