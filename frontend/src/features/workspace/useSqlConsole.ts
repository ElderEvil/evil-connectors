import { inject, ref, watch, type Ref } from "vue"
import {
  type ConnectorPublic,
  ConnectorsService,
  DashboardService,
  type QueryResult,
  type StatementResult,
} from "@/client"
import { useProgress } from "@/features/execution/useProgress"
import useCustomToast from "@/composables/useCustomToast"
import { extractErrorMessage, handleError } from "@/utils"
import { drivers } from "@/features/connections/drivers.gen"

export function useSqlConsole(
  connectorId: string,
  connector: Ref<ConnectorPublic | null>,
  activeTab: Ref<string>,
  invalidateCatalog: () => void,
) {
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const drafts = inject<Map<string, string>>("sqlDrafts")!
  const sql = ref(drafts.get(connectorId) ?? "")
  watch(
    sql,
    (value) => {
      drafts.set(connectorId, value)
    },
    { flush: "sync" },
  )
  const writeMode = ref(false)
  const queryResult = ref<QueryResult | null>(null)
  const statementResult = ref<StatementResult | null>(null)
  const queryError = ref<string | null>(null)
  const progress = useProgress(
    () =>
      activeTab.value === "sql" &&
      !!connector.value &&
      drivers[connector.value.driver ?? "postgres"].query,
    connectorId,
  )
  const queryRunning = ref(false)

  const saveOpen = ref(false)
  const saveName = ref("")
  const saving = ref(false)
  const path = { connector_id: connectorId }
  async function saveQuery() {
    if (saving.value || !saveName.value.trim() || !sql.value.trim()) return
    saving.value = true
    try {
      await DashboardService.saveQuery({
        path,
        body: { name: saveName.value.trim(), sql: sql.value },
      })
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
      if (!allowed) writeMode.value = false
    },
  )
  watch(writeMode, () => {
    queryError.value = null
    queryResult.value = null
    statementResult.value = null
  })

  function reviewDraft(draft: string) {
    if (queryRunning.value) return
    if (
      sql.value.trim() &&
      !window.confirm("Replace the current SQL with this draft?")
    )
      return
    writeMode.value = false
    queryError.value = null
    queryResult.value = null
    statementResult.value = null
    sql.value = draft
    activeTab.value = "sql"
  }

  async function runQuery() {
    if (queryRunning.value || !sql.value.trim()) return
    queryRunning.value = true
    queryError.value = null
    try {
      if (
        connector.value?.can_write &&
        drivers[connector.value.driver ?? "postgres"].catalog &&
        writeMode.value
      ) {
        const response = await ConnectorsService.executeConnectorStatement({
          path: { connector_id: connectorId },
          body: { sql: sql.value },
        })
        statementResult.value = response.data
        queryResult.value = null
        invalidateCatalog()
      } else {
        const response = await ConnectorsService.executeConnectorQuery({
          path: { connector_id: connectorId },
          body: { sql: sql.value, max_rows: 500 },
        })
        queryResult.value = response.data
        statementResult.value = null
      }
    } catch (err) {
      queryResult.value = null
      statementResult.value = null
      queryError.value = extractErrorMessage(err)
    } finally {
      queryRunning.value = false
    }
  }

  function onSqlKeydown(event: KeyboardEvent) {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault()
      void runQuery()
    }
  }

  return {
    sql,
    writeMode,
    queryResult,
    statementResult,
    queryError,
    progress,
    queryRunning,
    saveOpen,
    saveName,
    saving,
    saveQuery,
    reviewDraft,
    runQuery,
    onSqlKeydown,
  }
}
