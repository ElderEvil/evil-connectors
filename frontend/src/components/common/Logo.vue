<script setup lang="ts">
import { Cable } from "lucide-vue-next"
import { RouterLink } from "vue-router"

import { cn } from "@/lib/utils"

const props = withDefaults(
  defineProps<{
    variant?: "full" | "icon" | "responsive"
    class?: string
    asLink?: boolean
  }>(),
  { variant: "full", asLink: true },
)
</script>

<template>
  <component
    :is="props.asLink ? RouterLink : 'div'"
    :to="props.asLink ? '/' : undefined"
    :class="
      cn(
        'inline-flex items-center gap-2 font-semibold tracking-tight',
        props.class,
      )
    "
  >
    <span
      class="flex size-7 shrink-0 items-center justify-center rounded-md bg-lavender/15 text-lavender ring-1 ring-lavender/30"
    >
      <Cable class="size-4" />
    </span>
    <span
      v-if="props.variant !== 'icon'"
      :class="
        cn(
          'text-foreground',
          props.variant === 'responsive' && 'hidden sm:inline',
        )
      "
    >
      Evil Connectors
    </span>
  </component>
</template>
