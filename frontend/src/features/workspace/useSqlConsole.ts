import { runTarget } from "./statements"
import { computed, inject, markRaw, ref, watch, type Ref } from "vue"
import {
  type ConnectorPublic,
  ConnectorsService,
  DashboardService,
} from "@/client"
import { useProgress } from "@/features/execution/useProgress"
import useCustomToast from "@/composables/useCustomToast"
import { extractErrorMessage, handleError } from "@/utils"
import { drivers } from "@/features/connections/drivers.gen"
import { createTabs, sqlSessions } from "./sqlTabs"

export function useSqlConsole(
  connectorId: string,
  connector: Ref<ConnectorPublic | null>,
  activeTab: Ref<string>,
  invalidateCatalog: () => void,
) {
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const sessions = inject(sqlSessions)!
  if (!sessions.has(connectorId)) sessions.set(connectorId, createTabs())
  const { book, open, close } = sessions.get(connectorId)!
  const current = computed(() => book.current)
  const target = computed(() => runTarget(current.value))
  const queryRunning = computed(() => book.tabs.some((t) => t.running))
  const progress = useProgress(
    () =>
      activeTab.value === "sql" &&
      !!connector.value &&
      drivers[connector.value.driver ?? "postgres"].query,
    connectorId,
  )
  const saveOpen = ref(false)
  const saveName = ref("")
  const saving = ref(false)
  const path = { connector_id: connectorId }
  async function saveQuery() {
    const tab = current.value
    const sql = tab.sql
    if (saving.value || !saveName.value.trim() || !sql.trim()) return
    saving.value = true
    try {
      await DashboardService.saveQuery({
        path,
        body: { name: saveName.value.trim(), sql },
      })
      tab.saved = sql
      saveOpen.value = false
      saveName.value = ""
      showSuccessToast("Query saved to dashboard favorites")
    } catch (err) {
      handleError(showErrorToast, err)
    } finally {
      saving.value = false
    }
  }
  watch(
    () => connector.value?.can_write,
    (allowed) => {
      if (allowed === false) for (const tab of book.tabs) tab.writeMode = false
    },
    { immediate: true },
  )
  function reviewDraft(draft: string, name?: string) {
    open(draft, name)
    activeTab.value = "sql"
  }
  async function runQuery() {
    const tab = current.value
    const sql = target.value.text
    if (tab.running || !sql) return
    tab.running = true
    tab.error = ""
    tab.filter = ""
    tab.sort = undefined
    tab.result = null
    tab.statement = null
    try {
      if (tab.writeMode) {
        if (
          !connector.value?.can_write ||
          !drivers[connector.value.driver ?? "postgres"].catalog
        )
          return
        const response = await ConnectorsService.executeConnectorStatement({
          path,
          body: { sql },
        })
        tab.statement = markRaw(response.data)
        invalidateCatalog()
      } else {
        const response = await ConnectorsService.executeConnectorQuery({
          path,
          body: { sql, max_rows: 500 },
        })
        tab.resultSql = sql
        tab.result = markRaw(response.data)
      }
    } catch (err) {
      tab.error = extractErrorMessage(err)
    } finally {
      tab.running = false
    }
  }
  return {
    book,
    current,
    target,
    open,
    close,
    progress,
    queryRunning,
    saveOpen,
    saveName,
    saving,
    saveQuery,
    reviewDraft,
    runQuery,
  }
}
