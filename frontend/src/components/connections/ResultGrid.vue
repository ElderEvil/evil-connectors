<script setup lang="ts">
import Table from "@/components/ui/Table.vue"
import TableBody from "@/components/ui/TableBody.vue"
import TableCell from "@/components/ui/TableCell.vue"
import TableHead from "@/components/ui/TableHead.vue"
import TableHeader from "@/components/ui/TableHeader.vue"
import TableRow from "@/components/ui/TableRow.vue"

const props = withDefaults(
  defineProps<{
    columns: string[]
    rows: unknown[][]
    emptyMessage?: string
  }>(),
  { emptyMessage: "No rows." },
)

function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "NULL"
  if (typeof value === "object") return JSON.stringify(value)
  return String(value)
}

function isNullish(value: unknown): boolean {
  return value === null || value === undefined
}
</script>

<template>
  <div class="max-h-[60vh] overflow-auto rounded-lg border">
    <Table class="min-w-full">
      <TableHeader class="sticky top-0 z-10 bg-card">
        <TableRow class="hover:bg-transparent">
          <TableHead
            v-for="column in props.columns"
            :key="column"
            class="font-mono text-xs font-semibold"
          >
            {{ column }}
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        <template v-if="props.rows.length">
          <TableRow v-for="(row, rowIndex) in props.rows" :key="rowIndex">
            <TableCell
              v-for="(value, colIndex) in row"
              :key="colIndex"
              class="max-w-96 truncate font-mono text-xs"
              :title="formatCell(value)"
            >
              <span
                :class="
                  isNullish(value)
                    ? 'text-muted-foreground italic'
                    : 'text-foreground'
                "
              >
                {{ formatCell(value) }}
              </span>
            </TableCell>
          </TableRow>
        </template>
        <TableRow v-else class="hover:bg-transparent">
          <TableCell
            :colspan="Math.max(props.columns.length, 1)"
            class="h-24 text-center text-muted-foreground"
          >
            {{ props.emptyMessage }}
          </TableCell>
        </TableRow>
      </TableBody>
    </Table>
  </div>
</template>
