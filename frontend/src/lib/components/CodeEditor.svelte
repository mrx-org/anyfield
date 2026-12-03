<script lang="ts" module>
  export type CodeLanguage = "json" | "toml" | "python" | "text";
</script>

<script lang="ts">
  // The page's text editor (CodeMirror 6), one for every text to edit: the session's
  // state (JSON), the sequence sources (TOML), a sequence's source code (Python, a
  // notebook's JSON, a .seq as plain text). Line numbers, brackets, undo, search,
  // and syntax highlighting. JSON also marks syntax errors in the text. TOML uses the
  // CodeMirror 5 tokenizer from legacy-modes; CodeMirror ships no Lezer grammar for it.
  // `value` sets the text from outside (e.g. after a reload); what the user types
  // goes out through `onchange`. `readonly`: shown, not editable.
  import { json, jsonParseLinter } from "@codemirror/lang-json";
  import { python } from "@codemirror/lang-python";
  import { StreamLanguage } from "@codemirror/language";
  import { toml } from "@codemirror/legacy-modes/mode/toml";
  import { linter, lintGutter } from "@codemirror/lint";
  import { Compartment, EditorState, Prec, type Extension } from "@codemirror/state";
  import { oneDark } from "@codemirror/theme-one-dark";
  import { EditorView } from "@codemirror/view";
  import { basicSetup } from "codemirror";
  import { onMount } from "svelte";
  import { theme } from "../theme.svelte";

  let {
    value,
    onchange,
    language,
    label,
    readonly = false,
    class: cls = "",
  }: {
    value: string;
    onchange: (text: string) => void;
    language: CodeLanguage;
    /** Accessible name of the text field. */
    label?: string;
    readonly?: boolean;
    class?: string;
  } = $props();

  let host: HTMLDivElement;
  let view: EditorView | null = null;
  /** The dark theme, swapped when the page turns light or dark. */
  const scheme = new Compartment();
  const editing = new Compartment();
  const editable = (ro: boolean) => [EditorState.readOnly.of(ro), EditorView.editable.of(!ro)];

  // The page's look, over the dark theme's: transparent, small text, as tall as the box
  const look = Prec.highest(
    EditorView.theme({
      "&": { height: "100%", fontSize: "12px", backgroundColor: "transparent" },
      ".cm-gutters": { backgroundColor: "transparent", borderRight: "1px solid var(--color-border)" },
      ".cm-scroller": { overflow: "auto", fontFamily: "var(--font-mono, ui-monospace, monospace)" },
    }),
  );

  /** What the language adds: highlighting and a linter for its syntax. */
  function languageSupport(lang: CodeLanguage): Extension[] {
    switch (lang) {
      case "json":
        return [json(), linter(jsonParseLinter(), { delay: 300 }), lintGutter()];
      case "toml":
        return [StreamLanguage.define(toml)];
      case "python":
        return [python()];
      case "text":
        return [];
    }
  }

  onMount(() => {
    view = new EditorView({
      parent: host,
      state: EditorState.create({
        doc: value,
        extensions: [
          basicSetup,
          languageSupport(language),
          scheme.of(theme.dark ? oneDark : []),
          editing.of(editable(readonly)),
          look,
          label ? EditorView.contentAttributes.of({ "aria-label": label }) : [],
          EditorView.updateListener.of((u) => {
            if (u.docChanged) onchange(u.state.doc.toString());
          }),
        ],
      }),
    });
    return () => {
      view?.destroy();
      view = null;
    };
  });

  $effect(() => {
    const dark = theme.dark;
    view?.dispatch({ effects: scheme.reconfigure(dark ? oneDark : []) });
  });

  $effect(() => {
    const ro = readonly;
    view?.dispatch({ effects: editing.reconfigure(editable(ro)) });
  });

  // A new value from outside replaces the text (not what the user just typed)
  $effect(() => {
    const v = value;
    if (view && v !== view.state.doc.toString()) {
      view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: v } });
    }
  });
</script>

<div bind:this={host} class="min-h-0 overflow-hidden rounded border border-border {cls}"></div>
