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
  // goes out through `onchange`; only what differs is replaced, so the scroll position
  // and cursor stay. A new `resetKey` sets `value` again, also over what the user
  // typed. `readonly`: shown, not editable.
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
  import { minimalChange } from "../textdiff";
  import { theme } from "../theme.svelte";

  let {
    value,
    onchange,
    language,
    label,
    readonly = false,
    resetKey,
    class: cls = "",
  }: {
    value: string;
    onchange: (text: string) => void;
    language: CodeLanguage;
    /** Accessible name of the text field. */
    label?: string;
    readonly?: boolean;
    resetKey?: unknown;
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

  // A new value (or reset) from outside replaces the text. The scroll snapshot points
  // into the old text, a transaction's effects into the new: map it through the change.
  // Unmapped, it stays pending in an editor that is not measured (a hidden tab) and
  // the next change maps a position past the end (RangeError).
  $effect(() => {
    const v = value;
    void resetKey;
    const now = view?.state.doc.toString();
    if (view && now !== undefined && v !== now) {
      const changes = view.state.changes(minimalChange(now, v));
      view.dispatch({ changes, effects: view.scrollSnapshot().map(changes) });
    }
  });
</script>

<div bind:this={host} class="min-h-0 overflow-hidden rounded border border-border {cls}"></div>
