<script setup lang="ts">
import { useMutation, useQueryClient } from "@tanstack/vue-query"
import { computed } from "vue"

import { ConnectorsService } from "@/client"
import Button from "@/components/ui/Button.vue"
import Dialog from "@/components/ui/Dialog.vue"
import DialogContent from "@/components/ui/DialogContent.vue"
import DialogDescription from "@/components/ui/DialogDescription.vue"
import DialogFooter from "@/components/ui/DialogFooter.vue"
import DialogHeader from "@/components/ui/DialogHeader.vue"
import DialogTitle from "@/components/ui/DialogTitle.vue"
import LoadingButton from "@/components/ui/LoadingButton.vue"
import useCustomToast from "@/composables/useCustomToast"
import { handleError } from "@/utils"

const props = defineProps<{ connectorId: string; name?: string }>()
const emit = defineEmits<{ (e: "deleted"): void }>()
const open = defineModel<boolean>("open", { default: false })

const queryClient = useQueryClient()
const { showSuccessToast, showErrorToast } = useCustomToast()

const mutation = useMutation({
  mutationFn: (id: string) =>
    ConnectorsService.deleteConnector({ path: { connector_id: id } }),
  onSuccess: () => {
    showSuccessToast("Connection deleted")
    queryClient.removeQueries({ queryKey: ["connector", props.connectorId] })
    queryClient.invalidateQueries({ queryKey: ["connectors"] })
    open.value = false
    emit("deleted")
  },
  onError: (err) => handleError(showErrorToast, err),
})
const isPending = computed(() => mutation.isPending.value)

function onSubmit() {
  if (isPending.value) return
  mutation.mutate(props.connectorId)
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <form novalidate @submit.prevent="onSubmit">
        <DialogHeader>
          <DialogTitle>Delete connection</DialogTitle>
          <DialogDescription>
            <template v-if="props.name">
              “{{ props.name }}” will be removed from your workspace.
            </template>
            <template v-else>
              This connection will be removed from your workspace.
            </template>
            Queries and catalog data stay in the source database.
          </DialogDescription>
        </DialogHeader>

        <DialogFooter class="mt-4">
          <Button variant="outline" :disabled="isPending" @click="open = false">
            Cancel
          </Button>
          <LoadingButton
            variant="destructive"
            type="submit"
            :loading="isPending"
          >
            Delete
          </LoadingButton>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
