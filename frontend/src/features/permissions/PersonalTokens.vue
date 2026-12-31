<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query"
import { ref } from "vue"
import {
  ConnectorsService,
  TokensService,
  type ConnectorPublic,
} from "@/client"
import Button from "@/components/ui/Button.vue"
import Badge from "@/components/ui/Badge.vue"
import useCustomToast from "@/composables/useCustomToast"
import { extractErrorMessage } from "@/utils"
import TokenDialog from "./TokenDialog.vue"

const props = defineProps<{ userId: string }>()
const creating = ref(false)
const pending = ref("")
const busy = ref(false)
const { showErrorToast, showSuccessToast } = useCustomToast()
const {
  data: tokens,
  isError,
  isPending,
  refetch,
} = useQuery({
  queryKey: ["personal-tokens", props.userId],
  queryFn: async () => (await TokensService.listTokens()).data,
  gcTime: 0,
})
const { data: connections, isError: connectionError } = useQuery({
  queryKey: ["token-connections", props.userId],
  queryFn: async () => {
    const owned: ConnectorPublic[] = []
    let skip = 0
    while (true) {
      const { data: page } = await ConnectorsService.readConnectors({
        query: { skip, limit: 100 },
      })
      owned.push(...page.data.filter((c) => c.owner_id === props.userId))
      skip += page.data.length
      if (!page.data.length || skip >= page.count) return owned
    }
  },
  gcTime: 0,
})

async function revoke(id: string) {
  if (busy.value) return
  busy.value = true
  try {
    await TokensService.revokeToken({ path: { token_id: id } })
    pending.value = ""
    await refetch()
    showSuccessToast("Token revoked")
  } catch (error) {
    showErrorToast(extractErrorMessage(error))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="mt-5 grid max-w-3xl gap-4">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h2 class="text-lg font-medium">Personal MCP tokens</h2>
      <Button :disabled="!connections?.length" @click="creating = true"
        >New token</Button
      >
    </div>
    <p class="text-sm text-muted-foreground">
      Connect an assistant to selected connections you own. Tokens work only on
      <code>/mcp</code> and cannot write data or start pipelines.
    </p>
    <p v-if="connectionError || isError" role="alert" class="text-destructive">
      Could not load tokens or connections.
    </p>
    <p v-else-if="isPending || !connections" class="text-muted-foreground">
      Loading…
    </p>
    <p v-else-if="!connections.length" class="text-muted-foreground">
      Create a connection to issue a token.
    </p>
    <p
      v-else-if="!tokens?.length"
      class="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground"
    >
      No personal tokens yet.
    </p>
    <article
      v-for="token in tokens"
      :key="token.id"
      class="grid gap-2 rounded-lg border bg-card p-4"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="font-medium break-all">{{ token.name }}</h3>
        <span class="text-xs text-muted-foreground"
          >{{
            Date.parse(token.expires_at) <= Date.now() ? "Expired" : "Expires"
          }}
          {{ new Date(token.expires_at).toLocaleDateString() }}</span
        >
      </div>
      <p class="text-sm break-words text-muted-foreground">
        {{
          token.connector_ids
            .map((id) => connections?.find((c) => c.id === id)?.name ?? id)
            .join(", ") || "No remaining connections"
        }}
      </p>
      <div class="flex flex-wrap items-center gap-2">
        <Badge v-if="token.catalog" variant="secondary">Catalog</Badge>
        <Badge v-if="token.query" variant="secondary">Read-only SQL</Badge>
        <Badge v-if="token.pipelines" variant="secondary">Pipelines</Badge>
        <Badge v-if="token.assess" variant="secondary">Jev</Badge>
        <div class="ml-auto flex gap-2">
          <template v-if="pending === token.id">
            <Button
              variant="ghost"
              size="sm"
              :disabled="busy"
              @click="pending = ''"
              >Cancel</Button
            >
            <Button
              variant="destructive"
              size="sm"
              :disabled="busy"
              @click="revoke(token.id)"
              >Confirm revocation</Button
            >
          </template>
          <Button v-else variant="outline" size="sm" @click="pending = token.id"
            >Revoke</Button
          >
        </div>
      </div>
    </article>
    <TokenDialog
      v-if="creating && connections"
      :connections="connections"
      @close="creating = false"
      @issued="refetch()"
    />
  </section>
</template>
