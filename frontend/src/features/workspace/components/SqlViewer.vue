<script setup lang="ts">
import { onMounted, ref, watch } from "vue"
import { Copy } from "lucide-vue-next"
import Button from "@/components/ui/Button.vue"
import { SqlEditor } from "../editor"

const { sql, driver, focusCopy } = defineProps<{
  sql: string
  driver?: string | null
  focusCopy?: boolean
}>()
const toolbar = ref<HTMLElement>()
onMounted(() => {
  if (focusCopy) toolbar.value?.querySelector("button")?.focus()
})
const result = ref("")
watch(
  () => sql,
  () => (result.value = ""),
)
async function copy() {
  // HTTP has no Clipboard API. Supply the original string on the native
  // copy event so line endings and off-screen lines survive virtualization.
  function supply(event: ClipboardEvent) {
    event.preventDefault()
    event.clipboardData?.setData("text/plain", sql)
    if (event.clipboardData) result.value = "Copied"
  }
  result.value = ""
  try {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(sql)
      result.value = "Copied"
    } else {
      document.addEventListener("copy", supply, true)
      document.execCommand("copy")
    }
  } catch {
    result.value = ""
  } finally {
    document.removeEventListener("copy", supply, true)
  }
  if (!result.value)
    result.value = "Copy unavailable. Select the SQL and press Ctrl/Cmd+C."
}
</script>
<template>
  <div class="min-w-0 space-y-2">
    <div
      ref="toolbar"
      class="flex flex-wrap items-center gap-2 text-xs text-muted-foreground"
    >
      <span>Read-only SQL</span>
      <span role="status" class="ml-auto">{{ result }}</span>
      <Button variant="outline" size="sm" @click="copy"><Copy />Copy</Button>
    </div>
    <SqlEditor
      viewer
      :model-value="sql"
      label="Read-only SQL"
      :driver="driver"
    />
  </div>
</template>
