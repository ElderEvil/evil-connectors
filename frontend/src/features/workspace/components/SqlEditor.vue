<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue"
import { Compartment, EditorState } from "@codemirror/state"
import { EditorView, keymap, lineNumbers, placeholder } from "@codemirror/view"
import { bracketMatching, syntaxHighlighting } from "@codemirror/language"
import {
  history,
  historyKeymap,
  standardKeymap,
  toggleComment,
} from "@codemirror/commands"
import {
  autocompletion,
  completionKeymap,
  closeCompletion,
  type CompletionContext,
} from "@codemirror/autocomplete"
import { searchKeymap } from "@codemirror/search"
import { sql } from "@codemirror/lang-sql"
import { dialectFor } from "../dialects"
import { classHighlighter } from "@lezer/highlight"
import type { useCatalog } from "../queries"
import { useSqlSuggestions } from "../useSqlSuggestions"

const props = defineProps<{
  modelValue: string
  label: string
  driver?: string | null
  connection?: string
  catalog?: ReturnType<typeof useCatalog>
  selection?: { anchor: number; head: number }
  disabled?: boolean
  hint?: string
}>()
const emit = defineEmits<{
  "update:modelValue": [text: string]
  "update:selection": [range: { anchor: number; head: number }]
  run: []
}>()
const host = ref<HTMLDivElement>()
const suggestions = useSqlSuggestions(props)
const config = new Compartment()
let view: EditorView | undefined
function settings() {
  const dialect = dialectFor(props.driver)
  return [
    EditorState.readOnly.of(!!props.disabled),
    EditorView.editable.of(!props.disabled),
    sql({ dialect, upperCaseKeywords: true }),
    dialect.language.data.of({
      autocomplete: (context: CompletionContext) => {
        const word = context.matchBefore(/[\p{L}\d_$]*/u)
        if (
          !word ||
          (!context.explicit &&
            !word.text &&
            context.state.sliceDoc(Math.max(0, word.from - 1), word.from) !==
              ".")
        )
          return null
        return {
          from: word.from,
          options: suggestions.value,
          validFor: /^[\p{L}\d_$]*$/u,
        }
      },
    }),
  ]
}
onMounted(() => {
  view = new EditorView({
    parent: host.value,
    doc: props.modelValue,
    selection: props.selection,
    extensions: [
      config.of(settings()),
      lineNumbers(),
      history(),
      bracketMatching(),
      syntaxHighlighting(classHighlighter),
      placeholder(props.hint ?? "Enter SQL"),
      autocompletion({ defaultKeymap: false, interactionDelay: 0 }),
      EditorView.contentAttributes.of({
        "aria-label": props.label,
        spellcheck: "false",
        autocapitalize: "off",
      }),
      keymap.of([
        ...[-1, 1].map((direction) => ({
          key: direction < 0 ? "Alt-ArrowUp" : "Alt-ArrowDown",
          run: () => {
            const box = host.value!
            box.style.height =
              Math.max(96, box.offsetHeight + direction * 32) + "px"
            return true
          },
        })),
        ...["Ctrl-Enter", "Cmd-Enter"].map((key) => ({
          key,
          run: (editor: EditorView) => {
            closeCompletion(editor)
            emit("run")
            return true
          },
        })),
        { key: "Mod-/", run: toggleComment },
        ...completionKeymap,
        ...searchKeymap,
        ...historyKeymap,
        ...standardKeymap,
      ]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged)
          emit("update:modelValue", update.state.doc.toString())
        if (update.docChanged || update.selectionSet) {
          const { anchor, head } = update.state.selection.main
          emit("update:selection", { anchor, head })
        }
      }),
    ],
  })
})
watch(
  () => [props.driver, props.disabled],
  () => view?.dispatch({ effects: config.reconfigure(settings()) }),
)
watch(
  () => props.modelValue,
  (text) => {
    if (view && view.state.doc.toString() !== text)
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: text },
      })
  },
)
onBeforeUnmount(() => view?.destroy())
</script>
<template>
  <div
    ref="host"
    class="sql-input isolate min-w-0 resize-y overflow-hidden rounded-md border bg-background text-sm font-normal focus-within:ring-2 focus-within:ring-ring"
    :class="selection ? 'h-44 min-h-24' : 'h-28 min-h-20'"
  ></div>
</template>
<style>
.sql-input .cm-editor {
  height: 100%;
  color: var(--foreground);
  outline: none;
}
.sql-input .cm-scroller {
  font-family: var(--font-mono);
  line-height: 1.6;
}
.sql-input .cm-content {
  caret-color: var(--foreground);
  padding: 8px 0;
}
.sql-input .cm-line {
  padding: 0 10px;
}
.sql-input .cm-gutters {
  padding-top: 0;
  background: var(--muted);
  color: var(--muted-foreground);
  border-color: var(--border);
}
.sql-input .cm-placeholder,
.sql-input .tok-comment {
  color: var(--muted-foreground);
}
.sql-input .tok-keyword {
  color: var(--ctp-mauve);
  font-weight: 600;
}
.sql-input .tok-string {
  color: var(--ctp-green);
}
.sql-input .tok-number,
.sql-input .tok-bool {
  color: var(--ctp-peach);
}
.sql-input .tok-typeName,
.sql-input .tok-operator {
  color: var(--ctp-blue);
}
.sql-input .cm-editor .cm-matchingBracket {
  background: var(--accent);
  outline: 1px solid var(--ring);
}
.sql-input .cm-editor:not(.cm-focused) .cm-tooltip-autocomplete {
  display: none;
}
.sql-input .cm-editor .cm-tooltip,
.sql-input .cm-panels,
.sql-input .cm-textfield,
.sql-input .cm-button {
  background: var(--popover);
  color: var(--popover-foreground);
  border-color: var(--border);
}
.sql-input .cm-tooltip-autocomplete ul li[aria-selected] {
  background: var(--primary);
  color: var(--primary-foreground);
}
.sql-input .cm-panel.cm-search {
  white-space: normal;
}
</style>
