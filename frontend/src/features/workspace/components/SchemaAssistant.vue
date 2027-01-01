<script setup lang="ts">
import SqlViewer from "@/features/workspace/components/SqlViewer.vue"
import { ref } from "vue"
import { ConnectorsService, type SchemaAnswer } from "@/client"
import Button from "@/components/ui/Button.vue"
import Label from "@/components/ui/Label.vue"
import Textarea from "@/components/ui/Textarea.vue"
import { extractErrorMessage } from "@/utils"

const props = defineProps<{
  driver?: string | null
  connectorId: string
  schemaName: string
  table: string
}>()
const emit = defineEmits<{ review: [sql: string] }>()
const question = ref("")
const pending = ref(false)
const error = ref("")
const turns = ref<Array<SchemaAnswer & { question: string }>>([])

async function ask() {
  const text = question.value.trim()
  if (!text || pending.value) return
  pending.value = true
  error.value = ""
  try {
    const { data } = await ConnectorsService.askConnectorSchema({
      path: { connector_id: props.connectorId },
      body: {
        schema_name: props.schemaName,
        table: props.table,
        question: text,
      },
    })
    turns.value = [{ ...data, question: text }, ...turns.value.slice(0, 9)]
    question.value = ""
  } catch (err) {
    error.value = extractErrorMessage(err)
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <div class="space-y-5 pt-4">
    <form class="space-y-3" @submit.prevent="ask">
      <Label for="schema-question"
        >Ask about {{ schemaName }}.{{ table }}</Label
      >
      <p id="assistant-disclosure" class="text-sm text-muted-foreground">
        Each question goes to the configured AI provider with the database
        dialect, schema, table and column metadata. Rows and previous messages
        stay out of the request. Keep sensitive values out of your question.
      </p>
      <Textarea
        id="schema-question"
        v-model="question"
        :disabled="pending"
        maxlength="2000"
        aria-describedby="assistant-disclosure"
        placeholder="Draft a query to count records by month."
      />
      <Button type="submit" :disabled="pending || !question.trim()">
        {{ pending ? "Asking…" : "Ask assistant" }}
      </Button>
      <p v-if="error" role="alert" class="text-sm text-destructive">
        {{ error }}
      </p>
    </form>
    <div aria-live="polite" class="space-y-4">
      <article
        v-for="(turn, index) in turns"
        :key="index"
        class="space-y-3 rounded-lg border bg-card p-4"
      >
        <h3 class="break-words font-medium">{{ turn.question }}</h3>
        <p class="whitespace-pre-wrap break-words text-sm">{{ turn.answer }}</p>
        <template v-if="turn.sql">
          <SqlViewer :sql="turn.sql" :driver="driver" />
          <Button variant="outline" @click="emit('review', turn.sql)"
            >Review in SQL console</Button
          >
        </template>
      </article>
    </div>
  </div>
</template>
