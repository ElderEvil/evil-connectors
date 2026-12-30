import { computed, reactive } from "vue"

export type Theme = "dark" | "light" | "system"
export type ThemePalette = "catppuccin" | "hetzner" | "kanagawa"

export const palettes: { id: ThemePalette; label: string }[] = [
  { id: "catppuccin", label: "Catppuccin" },
  { id: "hetzner", label: "Hetzner" },
  { id: "kanagawa", label: "Kanagawa" },
]

const STORAGE_KEY = "vite-ui-theme"
const PALETTE_STORAGE_KEY = "evil-connectors-palette"

function isPalette(value: unknown): value is ThemePalette {
  return palettes.some((palette) => palette.id === value)
}

function systemPrefersDark() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches
}

function resolve(theme: Theme): "dark" | "light" {
  if (theme === "system") {
    return systemPrefersDark() ? "dark" : "light"
  }
  return theme
}

const state = reactive({
  theme: "dark" as Theme,
  resolved: "dark" as "dark" | "light",
  palette: "catppuccin" as ThemePalette,
})

function apply(theme: Theme) {
  const resolved = resolve(theme)
  const root = document.documentElement
  root.classList.remove("light", "dark")
  root.classList.add(resolved)
  root.dataset.theme = state.palette
  state.resolved = resolved
}

function applyPalette(palette: ThemePalette) {
  state.palette = palette
  document.documentElement.dataset.theme = palette
}

let initialized = false

export function initTheme() {
  if (initialized) return
  initialized = true
  const stored = (localStorage.getItem(STORAGE_KEY) as Theme | null) ?? "dark"
  state.theme = stored
  const storedPalette = localStorage.getItem(PALETTE_STORAGE_KEY)
  state.palette = isPalette(storedPalette) ? storedPalette : "catppuccin"
  apply(stored)
  window
    .matchMedia("(prefers-color-scheme: dark)")
    .addEventListener("change", () => {
      if (state.theme === "system") {
        apply("system")
      }
    })
}

export function useTheme() {
  const setTheme = (theme: Theme) => {
    localStorage.setItem(STORAGE_KEY, theme)
    state.theme = theme
    apply(theme)
  }
  const setPalette = (palette: ThemePalette) => {
    localStorage.setItem(PALETTE_STORAGE_KEY, palette)
    applyPalette(palette)
  }
  return {
    theme: computed(() => state.theme),
    resolvedTheme: computed(() => state.resolved),
    palette: computed(() => state.palette),
    setTheme,
    setPalette,
  }
}
