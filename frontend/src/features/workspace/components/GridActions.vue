<script setup lang="ts">
import { nextTick, ref } from "vue"
import {
  ChevronDown,
  Copy,
  Expand,
  FileJson,
  FileSpreadsheet,
  Rows3,
  Table2,
} from "lucide-vue-next"
import DropdownMenu from "@/components/ui/DropdownMenu.vue"
import DropdownMenuTrigger from "@/components/ui/DropdownMenuTrigger.vue"
import DropdownMenuContent from "@/components/ui/DropdownMenuContent.vue"
import DropdownMenuItem from "@/components/ui/DropdownMenuItem.vue"
defineProps<{ selected: boolean; scope: string }>()
defineEmits<{
  inspect: []
  copy: [kind: "cell" | "row" | "all"]
  export: [format: "json" | "csv"]
}>()
const open = ref(false)
const trigger = ref<InstanceType<typeof DropdownMenuTrigger>>()
const menu = ref<HTMLElement>()
async function change(value: boolean) {
  open.value = value
  if (!value) return
  await nextTick()
  await nextTick()
  const el = menu.value?.parentElement
  if (!(el instanceof HTMLElement)) return
  const rect = el.getBoundingClientRect()
  if (rect.bottom > window.innerHeight)
    el.style.top =
      Math.max(
        4,
        trigger.value?.$el.getBoundingClientRect().top - rect.height - 4,
      ) + "px"
  el.querySelector<HTMLButtonElement>("button:enabled")?.focus()
}
function keys(event: KeyboardEvent) {
  if (event.key === "Escape" || event.key === "Tab") {
    open.value = false
    trigger.value?.$el.focus()
  } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault()
    const items = Array.from(
      (event.currentTarget as HTMLElement).querySelectorAll("button:enabled"),
    ) as HTMLButtonElement[]
    const current = items.indexOf(document.activeElement as HTMLButtonElement)
    items[
      (current + (event.key === "ArrowDown" ? 1 : -1) + items.length) %
        items.length
    ]?.focus()
  }
}
</script>
<template>
  <DropdownMenu :open="open" @update:open="change">
    <DropdownMenuTrigger
      ref="trigger"
      class="flex h-8 cursor-pointer items-center gap-1 rounded-md border bg-background px-2.5 text-xs font-medium hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
      aria-haspopup="menu"
      >Actions<ChevronDown class="size-3.5"
    /></DropdownMenuTrigger>
    <DropdownMenuContent align="end" class="w-[200px]">
      <div ref="menu" @keydown="keys">
        <DropdownMenuItem :disabled="!selected" @click="$emit('inspect')"
          ><Expand />View value</DropdownMenuItem
        >
        <DropdownMenuItem :disabled="!selected" @click="$emit('copy', 'cell')"
          ><Copy />Copy cell</DropdownMenuItem
        >
        <DropdownMenuItem :disabled="!selected" @click="$emit('copy', 'row')"
          ><Rows3 />Copy row</DropdownMenuItem
        >
        <div class="mt-1 border-t px-2 pt-2 pb-1 text-xs text-muted-foreground">
          {{ scope }}
        </div>
        <DropdownMenuItem @click="$emit('copy', 'all')"
          ><Table2 />Copy results</DropdownMenuItem
        >
        <DropdownMenuItem @click="$emit('export', 'csv')"
          ><FileSpreadsheet />Export CSV</DropdownMenuItem
        >
        <DropdownMenuItem @click="$emit('export', 'json')"
          ><FileJson />Export JSON</DropdownMenuItem
        >
      </div>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
