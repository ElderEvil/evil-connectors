<script setup lang="ts">
import { Github, Globe } from "lucide-vue-next"

const socialLinks = [
  { icon: Github, href: "https://github.com/ElderEvil", label: "GitHub" },
  { icon: Globe, href: "https://evillab.tech/", label: "EvilLab" },
]

const currentYear = new Date().getFullYear()
</script>

<template>
  <footer class="border-t px-6 py-4">
    <div class="flex flex-col items-center justify-between gap-4 sm:flex-row">
      <p class="text-sm text-muted-foreground">
        Evil Connectors — {{ currentYear }}
      </p>
      <div class="flex items-center gap-4">
        <a
          v-for="link in socialLinks"
          :key="link.label"
          :href="link.href"
          target="_blank"
          rel="noopener noreferrer"
          :aria-label="link.label"
          class="text-muted-foreground transition-colors hover:text-foreground"
        >
          <component :is="link.icon" class="size-4" />
        </a>
      </div>
    </div>
  </footer>
</template>
