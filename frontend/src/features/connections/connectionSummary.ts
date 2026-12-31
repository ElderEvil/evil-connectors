import type { ConnectorPublic } from "@/client"
import { drivers } from "./drivers.gen"

export function connectionSummary(
  connector: ConnectorPublic,
  mode: "card" | "workspace" = "card",
): string {
  const spec = drivers[connector.driver ?? "postgres"]
  const detailed = mode === "workspace"
  switch (spec.form) {
    case "storage":
      if (detailed) return [connector.endpoint, connector.region].join(" · ")
      return connector.endpoint ?? spec.shortLabel
    case "kubernetes":
    case "linux_health":
    case "kafka":
    case "mongodb":
    case "turso":
      return connector.endpoint ?? spec.shortLabel
    case "redis":
      return `${connector.host}:${connector.port} · DB ${connector.database}`
    case "server":
      if (!connector.host) return "—"
      return detailed
        ? `${connector.username}@${connector.host}:${connector.port}/${connector.database}`
        : `${connector.host}:${connector.port} / ${connector.database}`
    case "file":
      return connector.path ?? "—"
  }
}
