"""Sequence sources and their sequences, all from the MRX gateway's sequence tools:
the sources (`seq_list_sources`: GitHub folders, single files, Python packages; their
registry as TOML text from `seq_get_default_sources`), the
files of a source or of one CAS file with their sequence functions
(`seq_list_sequences`), the parameters of a function (`seq_get_params`) and the source
text of a file (`seq_get_code`). anyfield
keeps no sequences of its own; it only shows what the gateway returns. Building a
.seq (`seq_build`) is for the simulation tool, not the browser.
"""

from __future__ import annotations

from typing import Any, Literal

from .cache import Cached
from .calllog import KV
from .models import CasSequence, SeqType, Sequence, SourceSequence
from .phantoms import Call

# How the gateway gives docstrings (seq_list_sequences, seq_get_params `doc_format`):
# left out, the first paragraph on one line, as written, or rendered as Markdown
DocFormat = Literal["none", "summary", "text", "markdown"]


class SequenceError(ValueError):
    pass


def _doc_format(doc_format: DocFormat, default: DocFormat) -> dict[str, str]:
    """The argument, only if it is not the gateway's default: the same call keeps
    the same cache key."""
    return {} if doc_format == default else {"doc_format": doc_format}


def _result(answer: Any) -> Any:
    """A list comes back from the gateway wrapped as `{"result": [...]}`."""
    return answer.get("result", answer) if isinstance(answer, dict) and set(answer) == {"result"} else answer


class SequenceCatalog(Cached):
    """The sequence sources and their sequences. `call(tool, arguments)` calls a
    gateway tool. The gateway pins each file to a commit (or a package version),
    and the sources change rarely, so answers are cached for 10 minutes."""

    unavailable = SequenceError

    def __init__(self, call: Call | None, ttl_s: float = 600, store: KV | None = None) -> None:
        super().__init__(call, ttl_s, store)

    async def sources(self) -> list[dict[str, Any]]:
        """`{source, type, origin, description}` per source; `type` is folder, file or module."""
        return list(_result(await self._cached("seq_list_sources", {})))

    async def default_sources(self) -> str:
        """The gateway's default source registry as TOML text (`seq_get_default_sources`),
        comments included: what the sources come from, and where editing them starts."""
        answer = await self._cached("seq_get_default_sources", {})
        toml = answer.get("toml") if isinstance(answer, dict) else None
        if not isinstance(toml, str):
            raise SequenceError("The gateway answered seq_get_default_sources without a 'toml' text.")
        return toml

    async def sequences(self, source: str, doc_format: DocFormat = "summary") -> list[dict[str, Any]]:
        """The files of a source: `{name, type, url, functions, protocols, docs}`
        (`error` for one that could not be read; `protocols` maps each protocol among
        `functions` to the sequence function it calls). `type` is py, ipynb, seq or module; `url` is
        pinned (for a module its dotted path and version); `docs` each function's
        docstring as `doc_format` asks."""
        args = {"source": source, **_doc_format(doc_format, "summary")}
        return list(_result(await self._cached("seq_list_sequences", args)))

    async def cas_functions(self, sha256: str, doc_format: DocFormat = "summary") -> dict[str, Any]:
        """The sequence functions of a .py or .ipynb file in the CAS: `{functions, docs}`."""
        args = {"sha256": sha256, **_doc_format(doc_format, "summary")}
        files = _result(await self._cached("seq_list_sequences", args))
        f = files[0] if files else {}
        if f.get("error"):
            raise SequenceError(f"{f.get('name') or sha256}: {f['error']}")
        return {"functions": list(f.get("functions", [])), "docs": dict(f.get("docs") or {})}

    async def params(self, seq: Sequence, doc_format: DocFormat = "text") -> dict[str, Any]:
        """`{doc, summary, params}` of the sequence's function: its docstring as
        `doc_format` asks, its first paragraph on one line, and per parameter its name,
        type, default and doc. A .seq file is built already: no parameters."""
        if seq.func is None:
            if seq.type != "seq":
                raise SequenceError(f"{seq.name!r}: give the sequence function.")
            return {"doc": None, "summary": None, "params": []}
        where = (
            {"sha256": seq.sha256} if isinstance(seq, CasSequence) else {"source": seq.source, "url": seq.url}
        )
        args = {**where, "func": seq.func, **_doc_format(doc_format, "text")}
        answer = await self._cached("seq_get_params", args)
        return {
            "doc": answer.get("doc"),
            "summary": answer.get("summary"),
            "params": list(answer.get("params", [])),
        }

    async def code(self, source: str, name: str) -> dict[str, Any]:
        """The source text of file `name` in `source` (`seq_get_code`): `{name, type,
        url, text}`, a notebook also `script` (its code cells as one script)."""
        f = await self._file(source, name)
        answer = await self._cached("seq_get_code", {"source": source, "url": f["url"]})
        got = (answer.get("files") if isinstance(answer, dict) else None) or [{}]
        text = got[0].get("text")
        if not isinstance(text, str):
            raise SequenceError(
                f"{name!r} in {source!r}: {got[0].get('error') or 'the gateway sent no source text'}"
            )
        out = {"name": name, "type": f["type"], "url": f["url"], "text": text}
        if isinstance(got[0].get("script"), str):
            out["script"] = got[0]["script"]
        return out

    async def _file(self, source: str, name: str) -> dict[str, Any]:
        match = [f for f in await self.sequences(source) if f["name"] == name]
        if not match:
            raise SequenceError(f"No file {name!r} in sequence source {source!r}.")
        return match[0]

    async def resolve(self, source: str, name: str, func: str | None) -> SourceSequence:
        """The sequence `func` of file `name` in `source`, or SequenceError. Without
        `func`, a file with exactly one function means that one."""
        f = await self._file(source, name)
        if f.get("error"):
            raise SequenceError(f"{name!r} in {source!r} cannot be read: {f['error']}")
        return SourceSequence(
            source=source, type=f["type"], url=f["url"], name=name, func=pick(name, f, func)
        )

    async def resolve_cas(self, sha256: str, name: str, func: str | None) -> CasSequence:
        """A sequence file in the CAS; for a .py or .ipynb its function, checked
        against the file (a single one is taken without `func`)."""
        kind = cas_type(name)
        if kind == "seq":
            if func is not None:
                raise SequenceError(f"{name!r} is a sequence itself: give no function.")
            return CasSequence(sha256=sha256, type=kind, name=name)
        return CasSequence(
            sha256=sha256, type=kind, name=name, func=pick(name, await self.cas_functions(sha256), func)
        )

    async def check(self, choice: SourceSequence) -> None:
        """SequenceError unless `choice` is a sequence of its source as listed."""
        if await self.resolve(choice.source, choice.name, choice.func) != choice.model_copy(
            update={"params": {}}
        ):
            raise SequenceError(f"{choice.name!r} in {choice.source!r} is not at {choice.url!r}.")


def pick(name: str, file: dict[str, Any], func: str | None) -> str | None:
    """`func` if the file has it; without, its only function (or none for a .seq)."""
    functions: list[str] = file.get("functions", [])
    if func is None and len(functions) == 1:
        return functions[0]
    if not functions:
        if func is not None:
            raise SequenceError(f"{name!r} has no sequence functions.")
        return None
    if func is None:
        raise SequenceError(f"{name!r} has several sequence functions: give one of {', '.join(functions)}")
    if func not in functions:
        raise SequenceError(f"{name!r} has no sequence function {func!r}. It has: {', '.join(functions)}")
    return func


def cas_type(name: str) -> SeqType:
    """The kind of a sequence file in the CAS, from its name; SequenceError if it is none."""
    lower = name.lower()
    for ext, kind in ((".seq", "seq"), (".py", "py"), (".ipynb", "ipynb")):
        if lower.endswith(ext):
            return kind
    raise SequenceError(f"{name!r} is no sequence file (.seq, .py or .ipynb).")
