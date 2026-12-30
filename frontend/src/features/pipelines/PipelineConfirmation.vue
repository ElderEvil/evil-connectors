<script setup lang="ts">
import { onMounted, ref, useId } from "vue"
import { X } from "lucide-vue-next"
import Button from "@/components/ui/Button.vue"
import DialogDescription from "@/components/ui/DialogDescription.vue"
import DialogFooter from "@/components/ui/DialogFooter.vue"
import DialogHeader from "@/components/ui/DialogHeader.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"

defineProps<{
  title: string
  description: string
  action: string
  destructive?: boolean
}>()
const emit = defineEmits<{ cancel: []; confirm: [] }>()
const dialog = ref<HTMLDialogElement>()
const id = useId()
onMounted(() => dialog.value?.showModal())
function finish(confirmed: boolean) {
  if (!dialog.value?.open) return
  dialog.value.close()
  if (confirmed) emit("confirm")
  else emit("cancel")
}
</script>

<template>
  <dialog
    ref="dialog"
    :aria-labelledby="id"
    :aria-describedby="id + '-description'"
    class="m-auto w-[calc(100%-2rem)] max-w-md rounded-xl border bg-background text-foreground shadow-lg backdrop:bg-black/50"
    @cancel.prevent="finish(false)"
    @click.self="finish(false)"
  >
    <div class="relative grid gap-5 p-6">
      <DialogHeader>
        <DialogTitle :id="id" class="pr-6">{{ title }}</DialogTitle>
        <DialogDescription :id="id + '-description'" class="break-words">{{
          description
        }}</DialogDescription>
      </DialogHeader>
      <slot />
      <DialogFooter>
        <Button autofocus variant="outline" @click="finish(false)"
          >Cancel</Button
        >
        <Button
          :variant="destructive ? 'destructive' : 'default'"
          @click="finish(true)"
          >{{ action }}</Button
        >
      </DialogFooter>
      <Button
        class="absolute top-3 right-3"
        size="icon-sm"
        variant="ghost"
        aria-label="Close"
        @click="finish(false)"
        ><X
      /></Button>
    </div>
  </dialog>
</template>
