"""Protocol scripts: a sequence and its parameters as one standalone `.py`.

The format is anyfield v3's saved protocol (`saveProtocolSnapshot` in
`pypulseq/seq_explorer.js` on anyfield `main`). tool-pulseqlib exported it until it
dropped `export_protocol`; the format is anyfield's, so anyfield writes it, from
what the sequence tools give: the file (`seq_get_code`) and the function's
parameters and environment (`seq_describe`). The script has

1. a PEP 723 block with the dependencies, so that `uv run` installs them (then the
   sequence's `from __future__` imports, which must come first);
2. the notebook guard that `%pip install`s them in Colab / Jupyter;
3. the marked `_anyfield_json` block: what the protocol is and the measurement's
   context (phantom, FOV, matrix, configuration, ...);
4. the sequence: its file inlined (its own header blocks and `__main__` block
   stripped), or for a module source an import of it;
5. `def prot_<name>(...)` with the chosen parameters as defaults, calling it;
6. a `__main__` block that writes `<prot_name>.seq`.

A whole notebook (`__notebook__`) is inlined as one script that reads its
parameters from `__mrx_params__` after its `parameters` cell, as the seq tool's
build does. Everything here only reads and writes text; nothing is run.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from .models import CasSequence, Sequence, SourceSequence

PY_MIME = "text/x-python"
META_BEGIN = "# --- AnyField metadata begin ---"
META_END = "# --- AnyField metadata end ---"
SHELL_IMPORTS = ("import numpy as np", "import pypulseq as pp")
NOTEBOOK_FUNC = "__notebook__"
NOTEBOOK_PARAMS = "__mrx_params__"
# The keys of `_anyfield_json` written here; the context cannot override them
OWN_KEYS = ("kind", "prot_func", "seq_definition", "seq_func", "seq_origin", "seq_source", "params")

_CODING_LINE = re.compile(r"\A#.*coding[:=].*\n", re.IGNORECASE)
_PEP723 = re.compile(r"(?m)^# /// script\s*$.*?^# ///\s*$\n*", re.DOTALL)
_NOTEBOOK_GUARD = re.compile(r"(?m)^# --- Notebook setup.*?# --- Notebook setup end[^\n]*\n*", re.DOTALL)
_META = re.compile(rf"(?m)^{re.escape(META_BEGIN)}.*?{re.escape(META_END)}\s*\n*", re.DOTALL)


class ProtocolError(ValueError):
    """The protocol cannot be written (said in the message)."""


@dataclass
class Protocol:
    name: str  # prot_<stem>, the function in the script
    file_name: str  # <name>.py
    text: str
    metadata: dict[str, Any]
    warnings: list[str]


@dataclass
class SeqFile:
    """The file a sequence lives in, as the protocol needs it."""

    name: str  # file name in its source, e.g. "gre_seq.py"
    type: str  # py, ipynb or module
    text: str  # the file as pinned
    script: str | None  # a notebook's code cells as one script (seq_get_code)
    module: str | None  # the dotted module of a module source, e.g. "mrseq.sequences.gre_2d"
    origin: str | None  # where it is: a URL, or "cas:<sha256>"
    source: str | None  # the name of its source in the sources.toml


def seq_file(seq: Sequence, code: dict[str, Any]) -> SeqFile:
    """The file of `seq` from its `seq_get_code` entry (`text`, a notebook's `script`)."""
    text, script = code["text"], code.get("script")
    if isinstance(seq, CasSequence):
        return SeqFile(seq.name, seq.type, text, script, None, f"cas:{seq.sha256}", None)
    assert isinstance(seq, SourceSequence)
    pinned = seq.pinned
    module = origin = None
    if pinned.type == "module":
        module = f"{pinned.path}.{PurePosixPath(seq.name).stem}"
    elif pinned.type == "folder":
        origin = f"{pinned.path.rstrip('/')}/{seq.name}".replace("/tree/", "/blob/", 1)
    elif pinned.type == "file":
        origin = pinned.path
    else:
        origin = f"cas:{pinned.path}"
    return SeqFile(seq.name, seq.type, text, script, module, origin, seq.source)


def protocol_name(func: str, file_name: str, name: str | None) -> str:
    """`prot_<stem>`: from `name` if given, else from the function (`seq_gre` ->
    `prot_gre`) or, for `main` and a whole notebook, the file."""
    if name is not None:
        stem = name
    elif func in ("main", NOTEBOOK_FUNC):
        stem = PurePosixPath(file_name).stem
    else:
        stem = func.removeprefix("seq_").removeprefix("prot_")
    stem = re.sub(r"[^A-Za-z0-9]+", "_", stem.removeprefix("prot_")).strip("_").lower()
    if not stem:
        raise ProtocolError(f"name {name!r} has no letters or digits; give a name like 'flair'")
    return f"prot_{stem}"


def export(
    file: SeqFile,
    func: str,
    described: dict[str, Any],
    params: dict[str, Any],
    context: dict[str, Any] | None = None,
    name: str | None = None,
    neighbours: set[str] | None = None,
) -> Protocol:
    """The protocol script for `func` of `file` with `params` (name -> JSON value).
    `described`: the function's `seq_describe` answer (`params`, `python`,
    `dependencies`). `neighbours`: the stems of the other files of its source, to
    warn about imports the script would need next to it."""
    declared = {p["name"]: p for p in described.get("params", []) if isinstance(p, dict) and "name" in p}
    unknown = sorted(set(params) - set(declared))
    if unknown:
        raise ProtocolError(f"{func} has no parameter {', '.join(map(repr, unknown))}")
    prot = protocol_name(func, file.name, name)
    whole_notebook = func == NOTEBOOK_FUNC
    package = file.type == "module"
    metadata: dict[str, Any] = {
        "kind": "protocol",
        "prot_func": prot,
        "seq_definition": "package" if package else "inline",
        "seq_func": f"{_module_path(file)}:{func}",
        **({"seq_origin": file.origin} if file.origin else {}),
        **({"seq_source": file.source} if file.source else {}),
        "params": params,
        **{k: v for k, v in (context or {}).items() if k not in OWN_KEYS},
    }
    dependencies = [str(d) for d in described.get("dependencies") or []]
    python = str(described.get("python") or "3.12")

    future, body = _base_code(file, func, whole_notebook)
    header = [
        _pep723(dependencies, python),
        *future,
        _notebook_guard(dependencies),
        anyfield_json_block(metadata),
        "\n".join(SHELL_IMPORTS),
    ]
    if whole_notebook:
        header.append(f"{NOTEBOOK_PARAMS} = {_literal(params)}")
        code = [body, _notebook_main(prot)]
    else:
        binding = f"{body}\n\n_anyfield_base_callable = {func}"
        code = [binding, _wrapper(prot, func, list(declared.values()), params), _main(prot)]
    text = "\n\n".join(p.strip("\n") for p in header) + "\n\n\n" + "\n\n\n".join(code) + "\n"
    warnings = [] if package else _neighbour_imports(body, neighbours or set(), PurePosixPath(file.name).stem)
    return Protocol(prot, f"{prot}.py", text, metadata, warnings)


# =============================================================================
# The parts
# =============================================================================


def _pep723(dependencies: list[str], python: str) -> str:
    deps = "".join(f"\n#     {json.dumps(d)}," for d in dependencies)
    return (
        f"# /// script\n# requires-python = {json.dumps(f'>={python}')}\n# dependencies = [{deps}\n# ]\n# ///"
    )


def _notebook_guard(dependencies: list[str]) -> str:
    """As v3's `buildNotebookInstallGuard`: `%pip install` in Colab / Jupyter, nothing elsewhere."""
    names = " ".join(dependencies)
    return (
        "# --- Notebook setup (Colab / Jupyter / JupyterLab / VS Code) ---\n"
        "_ipython = globals().get('get_ipython', lambda: None)()  # detect nb\n"
        "if _ipython is not None:\n"
        f"    _ipython.run_line_magic('pip', {json.dumps(f'install -q {names}')})\n"
        "# --- Notebook setup end ---"
    )


def anyfield_json_block(metadata: dict[str, Any]) -> str:
    """The marked `_anyfield_json` block (v3's `buildAnyfieldJsonBlock`)."""
    text = format_json(metadata)
    # In a raw '''-string: a quote inside a JSON string must not end it
    text = text.replace("'", "\\u0027")
    return f"{META_BEGIN}\n_anyfield_json = r'''\n{text}\n'''\n{META_END}"


def format_json(value: Any, depth: int = 0) -> str:
    """Indented by two; lists of plain values on one line (v3's `formatAnyfieldJson`)."""
    indent, inner = "  " * depth, "  " * (depth + 1)
    if isinstance(value, dict):
        if not value:
            return "{}"
        items = [f"{inner}{json.dumps(str(k))}: {format_json(v, depth + 1)}" for k, v in value.items()]
        return "{\n" + ",\n".join(items) + f"\n{indent}}}"
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        if all(not isinstance(v, (dict, list, tuple)) for v in value):
            return "[" + ", ".join(json.dumps(v, ensure_ascii=False) for v in value) + "]"
        items = [f"{inner}{format_json(v, depth + 1)}" for v in value]
        return "[\n" + ",\n".join(items) + f"\n{indent}]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _base_code(file: SeqFile, func: str, whole_notebook: bool) -> tuple[list[str], str]:
    """The `from __future__` imports (they must come first) and the sequence: its
    code inlined, or an import from its package."""
    if file.type == "module":
        if not file.module:
            raise ProtocolError(f"{file.name}: a module file without its module")
        return [], f"from {file.module} import {func}"
    if file.type == "ipynb":
        if file.script is None:
            raise ProtocolError(f"{file.name}: the gateway sent no script of the notebook")
        code = _with_params(file.text, file.script) if whole_notebook else definitions_only(file.script)
    else:
        code = _strip_wrappers(file.text)
    future, code = _split_future(code)
    code = _strip_shell_imports(code)
    origin = file.origin or file.name
    body = (
        f"# --- inline defined sequence adapted from: {origin} ---\n"
        f"{code.strip()}\n"
        "# --- end inline defined sequence ---"
    )
    return future, body


def _strip_wrappers(code: str) -> str:
    """v3's `stripAnyfieldFileWrappers` and `_stripTopLevelMainBlock`: the file's own
    header blocks and its `if __name__ == "__main__":` demo go."""
    code = _CODING_LINE.sub("", code, count=1)
    code = _PEP723.sub("", code, count=1)
    code = _NOTEBOOK_GUARD.sub("", code, count=1)
    code = _META.sub("", code, count=1)
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code
    lines = code.splitlines()
    for node in reversed(tree.body):
        if _is_main_block(node):
            del lines[node.lineno - 1 : node.end_lineno]
    return "\n".join(lines)


def _is_main_block(node: ast.stmt) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    sides = [node.test.left, *node.test.comparators]
    return any(isinstance(s, ast.Name) and s.id == "__name__" for s in sides) and any(
        isinstance(s, ast.Constant) and s.value == "__main__" for s in sides
    )


def _split_future(code: str) -> tuple[list[str], str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return [], code
    lines = code.splitlines()
    future = []
    for node in reversed(tree.body):
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            future.insert(0, "\n".join(lines[node.lineno - 1 : node.end_lineno]))
            del lines[node.lineno - 1 : node.end_lineno]
    return future, "\n".join(lines)


def _strip_shell_imports(code: str) -> str:
    """The imports the protocol already has, only where they stand alone at the top level."""
    for line in SHELL_IMPORTS:
        code = re.sub(rf"(?m)^{re.escape(line)}[ \t]*(#.*)?\n?", "", code)
    return re.sub(r"\n{4,}", "\n\n\n", code)


def _wrapper(prot: str, func: str, declared: list[dict[str, Any]], params: dict[str, Any]) -> str:
    """`def prot_x(a=<value>, ...)`: every parameter with a plain value, the chosen one
    or its default. A required one without a value, and one whose default is not a
    plain value (type `unknown`, its default given as source text), keep the function's."""
    args = []
    for param in declared:
        name = param["name"]
        if name in params:
            value = params[name]
        elif param.get("required") or (param.get("type") == "unknown" and param.get("default") is not None):
            continue
        else:
            value = param.get("default")
        args.append(f"    {name}={_literal(value, param.get('type'))},")
    doc = f'    """{func} with the parameters of this protocol."""\n'
    signature = f"def {prot}(\n" + "\n".join(args) + "\n):\n" if args else f"def {prot}():\n"
    return signature + doc + "    kwargs = locals().copy()\n    return _anyfield_base_callable(**kwargs)"


def _literal(value: Any, param_type: str | None = None) -> str:
    """A JSON value as Python source; an `ndarray` as `np.array(...)`."""
    text = repr(value)
    if param_type == "ndarray" and value is not None:
        return f"np.array({text})"
    return text


def _main(prot: str) -> str:
    return (
        'if __name__ == "__main__":\n'
        "    import sys\n\n"
        f"    seq = {prot}()\n"
        "    if isinstance(seq, (tuple, list)):\n"
        "        seq = seq[0]\n"
        f'    out = sys.argv[1] if len(sys.argv) > 1 else "{prot}.seq"\n'
        "    seq.write(out)\n"
        '    print(f"wrote {out}")'
    )


def _notebook_main(prot: str) -> str:
    """A whole notebook leaves its sequence in the global `seq`."""
    return (
        'if __name__ == "__main__":\n'
        "    import sys\n\n"
        f'    out = sys.argv[1] if len(sys.argv) > 1 else "{prot}.seq"\n'
        "    seq.write(out)\n"
        '    print(f"wrote {out}")'
    )


# =============================================================================
# Notebooks
# =============================================================================


def _with_params(notebook_text: str, script: str) -> str:
    """The notebook's script (seq_get_code `script`: its cleaned code cells joined by
    an empty line; a cell itself has none) with `globals().update(__mrx_params__)`
    right after its `parameters` cell (papermill's tag), as the seq tool builds it.
    Without such a cell the parameters cannot be set: then only defaults work."""
    try:
        notebook = json.loads(notebook_text)
    except json.JSONDecodeError as e:
        raise ProtocolError(f"the notebook is not valid JSON: {e}") from e
    cells = [c for c in notebook.get("cells", []) if isinstance(c, dict) and c.get("cell_type") == "code"]
    chunks = script.split("\n\n")
    index = -1
    for cell in cells:
        if _has_code(cell):
            index += 1
        if "parameters" in ((cell.get("metadata") or {}).get("tags") or []):
            if index < 0 or index >= len(chunks):
                break
            return "\n\n".join(
                [*chunks[: index + 1], f"globals().update({NOTEBOOK_PARAMS})", *chunks[index + 1 :]]
            )
    return script


def _has_code(cell: dict[str, Any]) -> bool:
    """A cell that is not empty once shell (`!`), magic (`%`) and help (`?`) lines go."""
    source = cell.get("source", "")
    text = "".join(source) if isinstance(source, list) else str(source)
    return any(line.strip() and not line.strip().startswith(("!", "%", "?")) for line in text.split("\n"))


def definitions_only(script: str) -> str:
    """The script without its demo code: only the top-level imports, `def`s,
    `class`es and assignments of literal values, in their order (as the seq tool
    imports a notebook with sequence functions)."""
    try:
        tree = ast.parse(script)
    except SyntaxError as e:
        raise ProtocolError(f"the notebook's code does not parse: {e}") from e
    lines = script.splitlines()
    kept = []
    for node in tree.body:
        if not _is_definition(node):
            continue
        first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
        kept.append("\n".join(lines[first - 1 : node.end_lineno]))
    return "\n\n".join(kept)


def _is_definition(node: ast.stmt) -> bool:
    if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return True
    if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if all(isinstance(t, ast.Name) for t in targets):
            try:
                ast.literal_eval(node.value)
            except ValueError:
                return False
            return True
    return False


# =============================================================================
# Helpers
# =============================================================================


def _module_path(file: SeqFile) -> str:
    """`seq_func`'s module part: the dotted module, or the file's path without suffix."""
    if file.module:
        return file.module
    return ".".join(PurePosixPath(file.name.replace("\\", "/")).with_suffix("").parts)


def _neighbour_imports(body: str, neighbours: set[str], own: str) -> list[str]:
    """Relative imports of the inlined code, and imports of other files of its
    source: the script needs those files next to it."""
    try:
        tree = ast.parse(body)
    except SyntaxError:
        return []
    names = neighbours - {own}
    found = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            found.append("." * node.level + (node.module or ""))
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in names:
                found.append(node.module)
        elif isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.split(".")[0] in names]
    return [
        f"the sequence imports {m} from its source folder; the script needs that next to it to run"
        for m in found
    ]
