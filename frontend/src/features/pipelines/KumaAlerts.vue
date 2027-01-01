<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Copy } from "lucide-vue-next"
import { PipelinesService } from "@/client"
import Button from "@/components/ui/Button.vue"
import Input from "@/components/ui/Input.vue"

const props = defineProps<{
  saved: boolean
  pid?: string
  name: string
  seconds: number
}>()
const link = defineModel<string | null>()
const enabled = ref(props.saved)
const input = ref("")
const result = ref("")
const testing = ref(false)
const accepted = ref(false)
const interval = ref<HTMLInputElement>()
const copyHint = ref("")
// Allow two minutes for a transfer and polling jitter, one for a stream.
const suggested = computed(
  () => props.seconds + (props.seconds === 15 ? 60 : 120),
)

watch([enabled, input, () => props.name], () => {
  result.value = ""
  link.value = enabled.value
    ? input.value.trim() || undefined
    : props.saved
      ? null
      : undefined
})
watch(suggested, () => {
  copyHint.value = ""
})

async function copy() {
  try {
    await navigator.clipboard.writeText(String(suggested.value))
    copyHint.value = "Copied"
  } catch {
    interval.value?.select()
    copyHint.value = "Press Ctrl/Cmd+C to copy."
  }
}
async function send() {
  testing.value = true
  accepted.value = false
  result.value = ""
  try {
    const response = await PipelinesService.testKuma({
      body: { pipeline_id: props.pid, name: props.name, kuma_url: link.value },
    })
    accepted.value = response.data.accepted
    result.value = accepted.value
      ? "Kuma accepted the test."
      : "Test failed. Check the Push link and confirm the monitor is active."
  } catch (e) {
    result.value =
      (e as { response?: { status?: number } })?.response?.status === 429
        ? "Test limit reached. Try again in a minute."
        : "Test failed. Check the Push link and try again."
  } finally {
    testing.value = false
  }
}
</script>
<template>
  <fieldset class="grid min-w-0 gap-2 border-y py-3" :disabled="testing">
    <label class="flex w-fit cursor-pointer items-center gap-2 font-medium"
      ><input
        v-model="enabled"
        type="checkbox"
        class="size-4 accent-primary"
      />Alert with Uptime Kuma</label
    >
    <template v-if="enabled">
      <div class="flex items-end gap-2">
        <label class="grid min-w-0 flex-1 gap-1 text-xs text-muted-foreground"
          >Push link
          <Input
            v-model="input"
            type="password"
            autocomplete="off"
            class="text-foreground"
            :required="!saved"
            maxlength="2048"
            pattern=".*\S.*"
            :placeholder="
              saved
                ? 'Saved · paste a new link to replace'
                : 'Paste the URL from a Push monitor'
            "
          />
        </label>
        <Button
          type="button"
          variant="outline"
          :disabled="!saved && !input.trim()"
          @click="send"
          >{{ testing ? "Sending…" : "Send test" }}</Button
        >
      </div>
      <p
        v-if="result"
        role="status"
        class="text-xs"
        :class="accepted ? 'text-green' : 'text-red'"
      >
        {{ result }}
      </p>
      <div
        v-if="seconds"
        class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground"
      >
        <label class="flex items-center gap-1"
          >Kuma heartbeat interval
          <input
            ref="interval"
            readonly
            class="w-16 rounded border bg-background px-1 py-1 text-center font-mono text-foreground"
            :value="suggested"
          />seconds</label
        >
        <Button
          type="button"
          size="icon-sm"
          variant="ghost"
          aria-label="Copy interval"
          title="Copy interval"
          @click="copy"
          ><Copy
        /></Button>
        <span v-if="copyHint" role="status">{{ copyHint }}</span>
        <span
          >Allows {{ suggested - seconds }}s for the run. Increase if
          needed.</span
        >
      </div>
      <p v-else class="text-xs text-peach">
        Manual only. Kuma reports the pipeline as down when it stays idle longer
        than the heartbeat interval.
      </p>
      <p class="text-xs text-muted-foreground">
        A test sends the pipeline name and marks the monitor up.
      </p>
    </template>
    <p v-else-if="saved" class="text-xs text-peach">
      Saving removes the Push link. Pause the monitor in Kuma to prevent missed
      heartbeat alerts.
    </p>
  </fieldset>
</template>
