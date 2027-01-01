;(function () {
  try {
    var theme = localStorage.getItem("vite-ui-theme") || "dark"
    var resolved =
      theme === "system"
        ? window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light"
        : theme
    var root = document.documentElement
    root.dataset.theme =
      localStorage.getItem("evil-connectors-palette") || root.dataset.theme
    root.classList.remove("light", "dark")
    root.classList.add(resolved)
  } catch {
    /* Storage may be disabled. Keep the HTML defaults. */
  }
})()
