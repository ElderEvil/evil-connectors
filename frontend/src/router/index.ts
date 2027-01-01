import { createRouter, createWebHistory } from "vue-router"

import { UsersService } from "@/client"
import { isLoggedIn } from "@/stores/auth"

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/login",
      name: "login",
      component: () => import("@/pages/LoginPage.vue"),
      meta: { guestOnly: true, title: "Log In - Evil Connectors" },
    },
    {
      path: "/signup",
      name: "signup",
      component: () => import("@/pages/SignupPage.vue"),
      meta: { guestOnly: true, title: "Sign Up - Evil Connectors" },
    },
    {
      path: "/recover-password",
      name: "recover-password",
      component: () => import("@/pages/RecoverPasswordPage.vue"),
      meta: { guestOnly: true, title: "Recover Password - Evil Connectors" },
    },
    {
      path: "/reset-password",
      name: "reset-password",
      component: () => import("@/pages/ResetPasswordPage.vue"),
      meta: { guestOnly: true, title: "Reset Password - Evil Connectors" },
    },
    {
      path: "/",
      component: () => import("@/components/layout/AppLayout.vue"),
      meta: { requiresAuth: true },
      children: [
        {
          path: "",
          name: "dashboard",
          component: () => import("@/features/dashboard/DashboardPage.vue"),
          meta: { title: "Dashboard - Evil Connectors" },
        },
        {
          path: "queries",
          name: "queries",
          component: () => import("@/features/dashboard/QueryLibrary.vue"),
          meta: { title: "Query library - Evil Connectors" },
        },
        {
          path: "connections",
          name: "connections",
          component: () =>
            import("@/features/connections/pages/ConnectionsPage.vue"),
          meta: { title: "Connections - Evil Connectors" },
        },
        {
          path: "connections/:id",
          name: "connection",
          component: () =>
            import("@/features/workspace/pages/ConnectionWorkspacePage.vue"),
          meta: { title: "Connection - Evil Connectors" },
        },
        {
          path: "compare",
          name: "compare",
          component: () => import("@/features/comparison/ComparePage.vue"),
          meta: { title: "Compare - Evil Connectors" },
        },
        {
          path: "joins",
          name: "joins",
          component: () => import("@/features/joins/JoinPage.vue"),
          meta: { title: "Cross-connector joins - Evil Connectors" },
        },
        {
          path: "pipelines",
          name: "pipelines",
          component: () => import("@/features/pipelines/PipelinesPage.vue"),
          meta: { title: "Pipelines - Evil Connectors" },
        },
        {
          path: "settings",
          name: "settings",
          component: () => import("@/pages/SettingsPage.vue"),
          meta: { width: "text", title: "Settings - Evil Connectors" },
        },
        {
          path: "styleguide",
          name: "styleguide",
          component: () => import("@/pages/StyleguidePage.vue"),
          meta: { width: "text", title: "Styleguide - Evil Connectors" },
        },
        {
          path: "admin",
          name: "admin",
          component: () => import("@/pages/AdminPage.vue"),
          meta: { title: "Admin - Evil Connectors" },
          beforeEnter: async () => {
            try {
              const { data } = await UsersService.readUserMe()
              if (!data.is_superuser) {
                return "/"
              }
              return true
            } catch {
              localStorage.removeItem("access_token")
              return "/login"
            }
          },
        },
      ],
    },
    {
      path: "/:pathMatch(.*)*",
      name: "not-found",
      component: () => import("@/pages/NotFoundPage.vue"),
    },
  ],
})

router.beforeEach((to) => {
  if (to.meta.guestOnly && isLoggedIn()) {
    return "/"
  }
  if (to.matched.some((record) => record.meta.requiresAuth) && !isLoggedIn()) {
    return "/login"
  }
  return true
})

router.afterEach((to) => {
  const title = to.meta.title as string | undefined
  if (title) {
    document.title = title
  }
})

export { router }
