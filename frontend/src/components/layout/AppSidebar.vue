<script setup lang="ts">
import {
  Workflow,
  Merge,
  Columns2,
  Library,
  Database,
  Home,
  Users,
} from "lucide-vue-next"
import { computed } from "vue"
import { RouterLink, useRoute } from "vue-router"

import Logo from "@/components/common/Logo.vue"
import { useAuth } from "@/stores/auth"

const route = useRoute()
const { user } = useAuth()

const items = computed(() => {
  const base = [
    { area: "Explore", icon: Home, title: "Dashboard", path: "/" },
    { icon: Database, title: "Connections", path: "/connections" },
    { area: "Query", icon: Library, title: "Query library", path: "/queries" },
    { icon: Merge, title: "Cross-connector joins", path: "/joins" },
    { icon: Columns2, title: "Compare", path: "/compare" },
    {
      area: "Move data",
      icon: Workflow,
      title: "Pipelines",
      path: "/pipelines",
    },
  ]
  if (user.value?.is_superuser) {
    base.push({
      area: "Administration",
      icon: Users,
      title: "Admin",
      path: "/admin",
    })
  }
  return base
})

function isActive(path: string): boolean {
  if (route.path === path) return true
  return path !== "/" && route.path.startsWith(`${path}/`)
}
</script>

<template>
  <div class="flex h-full flex-col">
    <div class="px-4 py-6">
      <Logo variant="full" />
    </div>
    <nav class="flex flex-1 flex-col gap-1 overflow-auto px-2">
      <template v-for="item in items" :key="item.title">
        <p
          v-if="item.area"
          class="px-2 pt-4 pb-1 text-xs font-semibold tracking-wide text-muted-foreground first:pt-0"
        >
          {{ item.area }}
        </p>
        <RouterLink
          :to="item.path"
          :data-active="isActive(item.path)"
          :class="[
            'flex h-8 items-center gap-2 rounded-lg px-2 text-sm outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring',
            isActive(item.path)
              ? 'bg-sidebar-accent font-medium text-sidebar-accent-foreground'
              : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
          ]"
        >
          <component :is="item.icon" class="size-4 shrink-0" />
          <span>{{ item.title }}</span>
        </RouterLink></template
      >
    </nav>
  </div>
</template>
