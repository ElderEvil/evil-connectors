import { ref, watch } from "vue"

export type PipelineProgress = {
  id: string
  phase: string | null
  status: string
  started: string | null
  seconds: number | null
}
type Frame = {
  queries?: { write: boolean; seconds: number }[]
  pipelines?: PipelineProgress[]
}

// Opening the socket or acknowledging a snapshot never submits SQL.
export function useProgress(enabled: () => boolean, connectorId?: string) {
  const frame = ref<Frame>()
  watch(
    enabled,
    (active, _, clean) => {
      if (!active) return
      let stopped = false
      let socket: WebSocket | undefined
      let timer: number | undefined
      let delay = 1000
      function open() {
        const token = localStorage.getItem("access_token")
        if (!token || stopped) return
        const url = new URL(
          "/api/v1/live",
          new URL(import.meta.env.VITE_API_URL || "/", window.location.origin),
        )
        url.protocol = url.protocol === "https:" ? "wss:" : "ws:"
        if (connectorId) url.searchParams.set("connector_id", connectorId)
        const client = new WebSocket(url)
        socket = client
        client.onopen = () => client.send(token)
        client.onmessage = ({ data }) => {
          if (stopped) return
          frame.value = JSON.parse(data)
          delay = 1000
          if (client.readyState === WebSocket.OPEN) client.send("next")
        }
        client.onclose = ({ code }) => {
          frame.value = undefined
          if (!stopped && code !== 1008) {
            timer = window.setTimeout(open, delay)
            delay = Math.min(30000, delay * 2)
          }
        }
      }
      open()
      clean(() => {
        stopped = true
        window.clearTimeout(timer)
        frame.value = undefined
        if (socket) {
          socket.onclose = null
          socket.close()
        }
      })
    },
    { immediate: true },
  )
  return frame
}
