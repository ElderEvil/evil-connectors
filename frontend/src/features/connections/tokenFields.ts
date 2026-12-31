import type { ConnectorDriver } from "@/client"

const fields = {
  kubernetes: {
    label: "ConfigMap URL",
    example:
      "https://cluster.example/api/v1/namespaces/audit/configmaps/report",
    hint: "Use the full HTTPS URL of a ConfigMap containing prowler.csv. The token only needs permission to read that ConfigMap.",
    token: "Kubernetes bearer token",
  },
  turso: {
    label: "Database URL",
    example: "libsql://my-database.turso.io",
    hint: "Use libsql:// or HTTPS. Local servers can use HTTP on localhost or 127.0.0.1.",
    token: "Database auth token",
  },
  linux_health: {
    label: "Health snapshot URL",
    example: "https://metrics.example/linux-health.json",
    hint: "Use an authenticated HTTPS source. Snapshots must be less than two minutes old.",
    token: "Source bearer token",
  },
}

export function tokenFields(driver: ConnectorDriver) {
  return driver === "kubernetes" ||
    driver === "turso" ||
    driver === "linux_health"
    ? fields[driver]
    : undefined
}
