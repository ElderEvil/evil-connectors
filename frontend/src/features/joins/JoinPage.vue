<script setup lang="ts">
import { drivers } from "@/features/connections/drivers.gen"
import { ref, computed } from "vue"
import { useQuery } from "@tanstack/vue-query"
import { Play, Plus, Trash2 } from "lucide-vue-next"
import {
  DashboardService,
  JoinsService,
  type Source,
  type QueryResult,
} from "@/client"
import { useAuth } from "@/stores/auth"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"
import { SqlEditor } from "@/features/workspace/editor"
import ResultGrid from "@/features/workspace/components/ResultGrid.vue"
import { extractErrorMessage } from "@/utils"
const { user } = useAuth()
const { data, isError } = useQuery({
  queryKey: computed(() => ["dashboard", user.value?.id]),
  enabled: computed(() => !!user.value),
  queryFn: async () => (await DashboardService.readDashboard()).data,
  gcTime: 0,
})
const sources = ref<Source[]>([
  {
    alias: "customers",
    connector_id: "",
    sql: "SELECT 1 AS id, 'Ada' AS customer",
  },
  { alias: "orders", connector_id: "", sql: "SELECT 1 AS id, 42 AS amount" },
])
const sql = ref("SELECT customer, amount FROM customers JOIN orders USING (id)")
const busy = ref(false),
  error = ref(""),
  result = ref<QueryResult>()
async function run() {
  busy.value = true
  error.value = ""
  result.value = undefined
  try {
    result.value = (
      await JoinsService.runJoin({
        body: { sources: sources.value, sql: sql.value },
      })
    ).data
  } catch (e) {
    error.value = extractErrorMessage(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <form class="space-y-6 [&_p]:max-w-prose" @submit.prevent="run">
    <header>
      <h1 class="text-2xl font-semibold">Cross-connector joins</h1>
      <p class="mt-1 text-sm text-muted-foreground">
        Choose connections and run the sample, or replace each SELECT with your
        own. Each source can return up to 2,000 rows and 8 MiB.
      </p>
    </header>
    <p v-if="isError" class="text-red">Failed to load connections.</p>
    <fieldset :disabled="busy" class="grid min-w-0 gap-4 sm:grid-cols-2">
      <section
        v-for="(s, i) in sources"
        :key="i"
        class="min-w-0 space-y-3 rounded-xl border bg-card p-4 text-sm"
      >
        <div class="flex items-center justify-between">
          <h2 class="font-semibold text-lavender">Source {{ i + 1 }}</h2>
          <Button
            v-if="sources.length > 2"
            type="button"
            size="icon-sm"
            variant="ghost"
            :aria-label="'Remove source ' + (i + 1)"
            @click="sources.splice(i, 1)"
            ><Trash2
          /></Button>
        </div>
        <div class="grid gap-3 md:grid-cols-2">
          <label class="grid min-w-0 gap-1"
            >Connection<select
              v-model="s.connector_id"
              required
              class="h-9 min-w-0 rounded-md border bg-background px-2"
            >
              <option value="" disabled>Select connection</option>
              <option
                v-for="c in data?.connections.filter(
                  (c) => drivers[c.driver].query,
                )"
                :key="c.id"
                :value="c.id"
              >
                {{ c.name }}
              </option>
            </select></label
          >
          <label class="grid min-w-0 gap-1"
            >Alias<Input
              v-model="s.alias"
              required
              pattern="[A-Za-z][A-Za-z0-9_]{0,47}"
          /></label>
        </div>
        <div class="grid min-w-0 gap-1">
          Source SQL<SqlEditor
            label="Source SQL"
            v-model="s.sql"
            :driver="
              data?.connections.find((c) => c.id === s.connector_id)?.driver
            "
            :disabled="busy"
          />
        </div>
      </section>
    </fieldset>
    <Button
      v-if="sources.length < 4"
      type="button"
      variant="outline"
      :disabled="busy"
      @click="sources.push({ alias: '', connector_id: '', sql: '' })"
      ><Plus />Add source</Button
    >
    <div class="space-y-3 rounded-xl border bg-card p-4">
      <div class="grid min-w-0 gap-2 text-sm font-semibold">
        DuckDB SQL<SqlEditor
          label="DuckDB SQL"
          driver="duckdb"
          v-model="sql"
          :disabled="busy"
        />
      </div>
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="text-xs text-muted-foreground"
          >Read-only · 500 result rows · temporary tables use your aliases</span
        ><Button
          type="submit"
          :disabled="busy || !sql.trim() || sources.some((s) => !s.sql.trim())"
          ><Play />{{ busy ? "Running…" : "Run join" }}</Button
        >
      </div>
    </div>
    <p v-if="error" role="alert" class="break-words text-red">{{ error }}</p>
    <section v-if="result" class="space-y-2">
      <ResultGrid
        :duration="result.duration_ms"
        :partial="result.truncated ? 'limit' : undefined"
        :columns="result.columns"
        :rows="result.rows"
      />
    </section>
  </form>
</template>
