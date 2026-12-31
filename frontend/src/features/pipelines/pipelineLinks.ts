import type { ConnectorPublic, PipelineCreate, PipelinePublic } from "@/client"
import { drivers } from "@/features/connections/drivers.gen"

export type Link = {
  source_id: string
  destination_id: string
  pipeline?: string
}

export function canSource(c: ConnectorPublic) {
  return c.driver === "kafka" || drivers[c.driver ?? "postgres"].query
}

export function linkProblem(
  source?: ConnectorPublic,
  destination?: ConnectorPublic,
) {
  if (!source || !destination) return "Connection unavailable. Check access."
  if (!canSource(source)) return "This connection cannot supply pipeline data."
  return destinationProblem(destination, source)
}

export function destinationProblem(
  destination: ConnectorPublic,
  source?: ConnectorPublic,
) {
  if (destination.driver === "kafka") return "Kafka can only be a source."
  if (!canSource(destination))
    return "This connection cannot receive pipeline data."
  if (!destination.can_write) return "The destination needs write access."
  if (
    source?.driver === "kafka" &&
    !drivers[destination.driver ?? "postgres"].upsert
  )
    return "Kafka needs a destination with upsert support."
  return ""
}

// Keep in sync with PipelineService.create. A batch-size change preserves the cursor.
export function editEffects(
  job: PipelinePublic,
  sql: string,
  body: PipelineCreate,
) {
  const warnings = []
  const moved =
    job.source_id !== body.source_id ||
    job.destination_id !== body.destination_id ||
    job.target !== body.target
  if (
    job.watermark != null &&
    (moved ||
      body.sql?.trim().replace(/;$/, "").trim() !== sql ||
      (job.bucket ?? null) !== body.bucket ||
      (job.watermark_column ?? null) !== body.watermark_column ||
      (job.upsert_key ?? null) !== body.upsert_key)
  )
    warnings.push("Saving resets the watermark.")
  if (
    job.next_offset != null &&
    (moved ||
      job.stream?.topic !== body.stream?.topic ||
      job.stream?.partition !== body.stream?.partition ||
      job.stream?.start !== body.stream?.start)
  )
    warnings.push("Saving resets the Kafka offset.")
  if (job.next_run)
    warnings.push(
      job.stream ? "Saving pauses the stream." : "Saving pauses the schedule.",
    )
  return warnings.join(" ")
}
