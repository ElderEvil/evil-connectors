import { defineAsyncComponent } from "vue"
export const SqlEditor = defineAsyncComponent(
  () => import("./components/SqlEditor.vue"),
)
