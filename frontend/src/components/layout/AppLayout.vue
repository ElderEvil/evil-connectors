<script setup lang="ts">
import {
  sqlSessions,
  isRunning,
  hasDrafts,
  type SqlSessions,
} from "@/features/workspace/sqlTabs"
import { isLoggedIn } from "@/stores/auth"
import { Menu, Search } from "lucide-vue-next"
import { onMounted, onBeforeUnmount, provide, ref, watch } from "vue"
import { RouterView, useRouter } from "vue-router"

import WorkspaceSearch from "@/features/navigation/WorkspaceSearch.vue"
import Footer from "@/components/common/Footer.vue"
import Appearance from "@/components/layout/Appearance.vue"
import AppSidebar from "@/components/layout/AppSidebar.vue"
import UserMenu from "@/components/layout/UserMenu.vue"
import Button from "@/components/ui/Button.vue"

const mobileOpen = ref(false)
const router = useRouter()
const searching = ref(false)
const shortcut = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ K" : "Ctrl K"
// This layout is destroyed on sign-out. Never persist SQL in browser storage.
const sessions: SqlSessions = new Map()
provide(sqlSessions, sessions)
function beforeUnload(event: BeforeUnloadEvent) {
  // The 401 redirect removes the session token before replacing the page.
  if (isLoggedIn() && (isRunning(sessions) || hasDrafts(sessions)))
    event.preventDefault()
}
onMounted(() => window.addEventListener("beforeunload", beforeUnload))
onBeforeUnmount(() => {
  sessions.clear()
  window.removeEventListener("beforeunload", beforeUnload)
})
watch(router.currentRoute, () => {
  mobileOpen.value = false
  searching.value = false
})
function keydown(event: KeyboardEvent) {
  if (event.key === "Escape") mobileOpen.value = false
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault()
    event.stopPropagation()
    mobileOpen.value = false
    searching.value = true
  }
}
onMounted(() => window.addEventListener("keydown", keydown, true))
onBeforeUnmount(() => window.removeEventListener("keydown", keydown, true))
</script>

<template>
  <div class="flex min-h-svh w-full bg-background">
    <aside
      class="fixed inset-y-0 left-0 hidden w-64 flex-col border-r bg-sidebar md:flex"
    >
      <AppSidebar />
    </aside>

    <div
      v-if="mobileOpen"
      class="fixed inset-0 z-40 bg-black/50 md:hidden"
      @click="mobileOpen = false"
    />
    <aside
      v-if="mobileOpen"
      class="fixed inset-y-0 left-0 z-50 flex w-72 flex-col border-r bg-sidebar md:hidden"
    >
      <AppSidebar />
    </aside>

    <div class="flex min-h-svh min-w-0 flex-1 flex-col md:pl-64">
      <header
        class="sticky top-0 z-10 flex h-14 shrink-0 items-center gap-2 border-b bg-background px-4"
      >
        <Button
          variant="ghost"
          size="icon"
          class="-ml-1 text-muted-foreground md:hidden"
          aria-label="Open sidebar"
          @click="mobileOpen = true"
        >
          <Menu class="size-5" />
        </Button>
        <Button
          variant="outline"
          size="sm"
          class="min-w-0 text-muted-foreground sm:w-80 sm:justify-start"
          aria-label="Search workspace"
          @click="searching = true"
          ><Search /> Search<span class="hidden sm:inline">workspace</span
          ><kbd
            class="ml-auto hidden rounded border px-1.5 text-xs sm:inline"
            >{{ shortcut }}</kbd
          ></Button
        >
        <WorkspaceSearch v-if="searching" @close="searching = false" />
        <div class="ml-auto flex items-center gap-2">
          <Appearance />
          <UserMenu />
        </div>
      </header>
      <main class="min-w-0 flex-1 p-4 md:p-6">
        <div :class="{ 'max-w-4xl': $route.meta.width === 'text' }">
          <RouterView :key="$route.params.id as string" />
        </div>
      </main>
      <Footer />
    </div>
  </div>
</template>
