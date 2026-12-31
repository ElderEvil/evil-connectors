import { computed, ref, watch, onUnmounted } from "vue"
import type { Node } from "@xyflow/vue"
import type { PipelinePublic } from "@/client"

export const roles = ["source", "destination"] as const
export type Card = Node<
  { key: string; role: (typeof roles)[number] | "transfer" | "draft" },
  "card"
>
// Split the two roles so self-transfers and parallel jobs have distinct paths.
function arrange(jobs: PipelinePublic[]) {
  const groups = new Map<string, Set<string>>()
  for (const job of jobs) {
    const group = groups.get(job.source_id) ?? new Set()
    group.add(job.destination_id)
    groups.set(job.source_id, group)
  }
  // Place sources that fan out to multiple destinations between the groups.
  function groupKey(job: PipelinePublic) {
    const targets = groups.get(job.source_id)!
    return [...targets].sort().join("/")
  }
  const ordered = jobs
    .slice()
    .sort(
      (a, b) =>
        groupKey(a).localeCompare(groupKey(b)) ||
        a.source_id.localeCompare(b.source_id) ||
        a.destination_id.localeCompare(b.destination_id) ||
        a.id.localeCompare(b.id),
    )
  const nodes: Card[] = ordered.map((job, i) => ({
    id: job.id,
    type: "card",
    position: { x: 330, y: i * 96 },
    data: { key: job.id, role: "transfer" },
  }))
  for (const role of roles) {
    const keys = [
      ...new Set(
        ordered.map(
          (job) => job[role === "source" ? "source_id" : "destination_id"],
        ),
      ),
    ]
    keys.forEach((key, i) =>
      nodes.push({
        id: role + key,
        type: "card",
        position: {
          x: role === "source" ? 0 : 660,
          y: (((i + 0.5) * ordered.length) / keys.length - 0.5) * 96,
        },
        data: { key, role },
      }),
    )
  }
  return nodes
}

function place(card: Card, occupied: Card[]) {
  while (
    occupied.some(
      (node) =>
        Math.abs(node.position.x - card.position.x) < 270 &&
        Math.abs(node.position.y - card.position.y) < 92,
    )
  )
    card.position.y += 100
  occupied.push(card)
}
export function usePipelineLayout(jobs: () => PipelinePublic[]) {
  const cards = ref<Card[]>([])
  const drafts = computed(() =>
    cards.value.filter((n) => n.data.role === "draft").map((n) => n.data.key),
  )
  const layout = ref(0)
  function reset() {
    const nodes = arrange(jobs())
    drafts.value.forEach((id, i) =>
      place(draft(id, { x: (i % 2) * 660, y: 0 }), nodes),
    )
    cards.value = nodes
    layout.value++
  }
  function draft(id: string, position?: { x: number; y: number }): Card {
    return {
      id: "draft" + id,
      data: { key: id, role: "draft" },
      type: "card",
      position: position ?? { x: (drafts.value.length % 2) * 660, y: 0 },
    }
  }
  function add(id: string, position?: { x: number; y: number }) {
    if (drafts.value.includes(id)) return
    const card = draft(id, position)
    const next = [...cards.value]
    if (position) next.push(card)
    else place(card, next)
    cards.value = next
  }
  function remove(id: string) {
    cards.value = cards.value.filter((n) => n.id !== "draft" + id)
  }
  // Only a successful form submission consumes drafts. Remote changes never do.
  function saved(job: PipelinePublic) {
    for (const role of roles) {
      const key = job[role === "source" ? "source_id" : "destination_id"]
      const card = cards.value.find((n) => n.id === "draft" + key)
      if (!card) continue
      remove(key)
      if (!cards.value.some((n) => n.id === role + key))
        cards.value = [
          ...cards.value,
          { ...card, id: role + key, data: { role, key } },
        ]
    }
  }
  watch(
    () =>
      JSON.stringify(jobs().map((j) => [j.id, j.source_id, j.destination_id])),
    () => {
      const nodes = arrange(jobs())
      if (!cards.value.length) {
        cards.value = nodes
        return
      }
      const ids = new Set(nodes.map((n) => n.id))
      const retained = cards.value.filter(
        (n) => n.data.role === "draft" || ids.has(n.id),
      )
      for (const node of nodes)
        if (!retained.some((n) => n.id === node.id)) place(node, retained)
      cards.value = retained
    },
    { immediate: true },
  )
  function warn(event: BeforeUnloadEvent) {
    event.preventDefault()
    event.returnValue = true
  }
  watch(
    () => drafts.value.length > 0,
    (dirty) => {
      if (dirty) window.addEventListener("beforeunload", warn)
      else window.removeEventListener("beforeunload", warn)
    },
  )
  onUnmounted(() => window.removeEventListener("beforeunload", warn))
  return { cards, drafts, layout, add, remove, saved, reset }
}
