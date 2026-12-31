<script setup lang="ts">
import { onMounted, ref } from "vue"
import { Copy, X } from "lucide-vue-next"
import Button from "@/components/ui/Button.vue"
import { expanded } from "./resultValues"
defineProps<{ column: string; row: number; value: unknown }>()
defineEmits<{ close: []; copy: [] }>()
const panel = ref<HTMLDialogElement>()
onMounted(() => panel.value?.showModal())
</script>
<template>
  <dialog
    ref="panel"
    aria-label="Cell value"
    class="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-[min(35rem,100%)] max-w-full border-l bg-background text-foreground shadow-xl backdrop:bg-black/35"
    @close="$emit('close')"
    @click.self="panel?.close()"
  >
    <div class="flex h-full flex-col">
      <header class="flex items-center gap-2 border-b p-4">
        <div class="min-w-0 flex-1">
          <p class="text-xs text-muted-foreground">Row {{ row }}</p>
          <h2 class="truncate font-mono text-sm font-semibold">{{ column }}</h2>
        </div>
        <Button type="button" size="sm" variant="outline" @click="$emit('copy')"
          ><Copy />Copy value</Button
        >
        <Button
          type="button"
          size="icon-sm"
          variant="ghost"
          aria-label="Close value"
          @click="panel?.close()"
          ><X
        /></Button>
      </header>
      <pre
        class="min-h-0 overflow-auto p-4 font-mono text-sm leading-6 whitespace-pre-wrap [overflow-wrap:anywhere]"
        >{{ expanded(value) }}</pre>
    </div>
  </dialog>
</template>
