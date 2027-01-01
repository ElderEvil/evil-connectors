<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue"
import { Compartment, EditorState } from "@codemirror/state"
import { EditorView, keymap, lineNumbers, placeholder } from "@codemirror/view"
import { bracketMatching, syntaxHighlighting } from "@codemirror/language"
import {
  history,
  historyField,
  historyKeymap,
  standardKeymap,
  toggleComment,
} from "@codemirror/commands"
import {
  autocompletion,
  completionKeymap,
  closeCompletion,
} from "@codemirror/autocomplete"
import { openSearchPanel, searchKeymap } from "@codemirror/search"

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
  undo?: { state?: unknown }
  viewer?: boolean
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
  if (props.viewer)
    return [
      dialect.extension,
      EditorState.readOnly.of(true),
      EditorView.editable.of(false),
      EditorView.lineWrapping,
      EditorView.contentAttributes.of({
        tabindex: "0",
        "aria-readonly": "true",
      }),
    ]
  return [
    EditorState.readOnly.of(!!props.disabled),
    EditorView.editable.of(!props.disabled),
    dialect.extension,
  ]
}
onMounted(() => {
  view = new EditorView({
    parent: host.value,
    doc: props.modelValue,
    selection: props.selection,
    extensions: [
      config.of(settings()),
      // CodeMirror mounts its shared stylesheet when the first editor opens.
      EditorView.cspNonce.of(
        document.querySelector<HTMLMetaElement>('meta[name="editor-style"]')
          ?.nonce ?? "",
      ),
      lineNumbers(),
      syntaxHighlighting(classHighlighter),
      EditorView.contentAttributes.of({
        "aria-label": props.label,
        spellcheck: "false",
        autocapitalize: "off",
      }),
      ...(props.viewer ? [] : editingExtensions()),
    ],
  })
})
function editingExtensions() {
  return [
    history(),
    props.undo?.state ? historyField.init(() => props.undo!.state) : [],
    bracketMatching(),
    placeholder(props.hint ?? "Enter SQL"),
    autocompletion({ defaultKeymap: false, override: suggestions }),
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
      {
        key: "Mod-f",
        run: (editor) => {
          closeCompletion(editor)
          return openSearchPanel(editor)
        },
      },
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
  ]
}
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
onBeforeUnmount(() => {
  // Save the immutable history field alone. The view holds DOM and callbacks.
  if (props.undo && view) props.undo.state = view.state.field(historyField)
  view?.destroy()
})
</script>
<template>
  <div
    ref="host"
    @keydown.esc="$event.defaultPrevented && $event.stopPropagation()"
    class="sql-input isolate min-w-0 overflow-hidden rounded-md border bg-background text-sm font-normal focus-within:ring-2 focus-within:ring-ring"
    :class="
      viewer
        ? 'sql-viewer'
        : selection
          ? 'resize-y h-44 min-h-24'
          : 'resize-y h-28 min-h-20'
    "
  ></div>
</template>
<style>
.sql-input .cm-editor {
  height: 100%;
  color: var(--foreground);
  outline: none;
}
.sql-viewer .cm-scroller {
  max-height: min(55vh, 34rem);
}
.sql-viewer .cm-content {
  user-select: text;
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
