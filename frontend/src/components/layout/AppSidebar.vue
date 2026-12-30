<script setup lang="ts">
import {
  Workflow,
  Merge,
  Library,
  Database,
  Home,
  Palette,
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
    { icon: Home, title: "Dashboard", path: "/" },
    { icon: Database, title: "Connections", path: "/connections" },
    { icon: Library, title: "Query library", path: "/queries" },
    { icon: Merge, title: "Cross-connector joins", path: "/joins" },
    { icon: Workflow, title: "Pipelines", path: "/pipelines" },
    { icon: Palette, title: "Styleguide", path: "/styleguide" },
  ]
  if (user.value?.is_superuser) {
    base.push({ icon: Users, title: "Admin", path: "/admin" })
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
      <RouterLink
        v-for="item in items"
        :key="item.title"
        :to="item.path"
        :data-active="isActive(item.path)"
        :class="[
          'flex h-8 items-center gap-2 rounded-lg px-2 text-sm outline-none transition-colors',
          isActive(item.path)
            ? 'bg-sidebar-accent font-medium text-sidebar-accent-foreground'
            : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
        ]"
      >
        <component :is="item.icon" class="size-4 shrink-0" />
        <span>{{ item.title }}</span>
      </RouterLink>
    </nav>
  </div>
</template>
