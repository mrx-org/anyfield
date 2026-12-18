"""Sequence sources and their sequences, all from the MRX gateway's sequence tools.

The sources are a `sources.toml` in the gateway's CAS: each session names its own
(state field `sources`); a new one starts with the default text
(`seq_get_default_sources`), stored in the CAS. `seq_list_sources` reads such a file
and answers a source object per source. With a source object the gateway lists the
files of the source with their sequence functions and the source pinned
(`seq_list_sequences`), describes a function (`seq_describe`) and gives the source
text of a file (`seq_get_code`). A sequence is chosen with its source pinned, so it
always means the same code. anyfield keeps no sequences of its own; it only shows
what the gateway returns. Building a .seq (`seq_build`) is for the measurement and
for its geometry (seq_geometry.py), not the browser. A
protocol script (protocol.py) is written here from the file and the
function's description, and stored in the CAS like a sources.toml.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from pathlib import PurePosixPath
from typing import Any, Literal

import httpx
from pydantic import ValidationError

from . import protocol as protocols
from .cache import Cached
from .calllog import KV
from .models import CasSequence, SeqSource, SeqType, Sequence, SourceSequence
from .phantoms import Call

# How the gateway gives docstrings (seq_describe `doc_format`): left out, the first
# paragraph on one line, as written, or rendered as Markdown
DocFormat = Literal["none", "summary", "text", "markdown"]
# The name a sources.toml is stored under
SOURCES_NAME = "sources.toml"
# The default sources.toml stored in the CAS is stored again after this long: a file
# in the user's tmp is gone a day after its last use, unless a project keeps it
STORED_TTL_S = 600
# How long a build may take (seq_build `timeout_s`): a tool call waits for it
BUILD_TIMEOUT_S = 120
# The gateway's FoE analysis of a .seq file
FOE_TOOL = "rapisim_analyze_rf_foe"
# Read: the text of a file in the CAS by its hash
Read = Callable[[str], Awaitable[str]]


class SequenceError(ValueError):
    pass


# A sources.toml is small; more is not one
MAX_TEXT_BYTES = 1024 * 1024


def read_cas(gateway_url: str) -> Read:
    """Read a text file of the gateway's CAS: `<gateway>/files/<sha256>`, no login
    needed (the hash is the permission)."""

    async def read(sha256: str) -> str:
        async with httpx.AsyncClient(timeout=30) as http:
            r = await http.get(f"{gateway_url.rstrip('/')}/files/{sha256}")
        r.raise_for_status()
        if len(r.content) > MAX_TEXT_BYTES:
            raise ValueError(f"larger than {MAX_TEXT_BYTES // 1024} KB")
        return r.content.decode("utf-8-sig", errors="replace")

    return read


def read_cas_bytes(gateway_url: str) -> Callable[[str, int], Awaitable[bytes]]:
    """Read at most `max_bytes` of a file of the gateway's CAS (e.g. the head of a
    .seq file, a trajectory .npy)."""

    async def read(sha256: str, max_bytes: int) -> bytes:
        out = bytearray()
        url = f"{gateway_url.rstrip('/')}/files/{sha256}"
        async with httpx.AsyncClient(timeout=60) as http, http.stream("GET", url) as r:
            r.raise_for_status()
            async for chunk in r.aiter_bytes():
                out += chunk
                if len(out) >= max_bytes:
                    break
        return bytes(out[:max_bytes])

    return read


def _result(answer: Any) -> Any:
    """A list comes back from the gateway wrapped as `{"result": [...]}`."""
    return answer.get("result", answer) if isinstance(answer, dict) and set(answer) == {"result"} else answer


def source_object(seq: Sequence) -> dict[str, Any]:
    """The source object of a sequence for the gateway's sequence tools: the pinned
    source, or a CAS file as a `cas` source."""
    if isinstance(seq, CasSequence):
        return {"type": "cas", "path": seq.sha256}
    return seq.pinned.model_dump()


def seq_args(seq: Sequence) -> dict[str, Any]:
    """`source` and, for a folder or module source, `file`: how the gateway's tools
    (seq_describe, seq_build) name the file of a sequence."""
    source = source_object(seq)
    return {"source": source, **({"file": seq.name} if source["type"] in ("folder", "module") else {})}


class SequenceCatalog(Cached):
    """The sequence sources and their sequences. `call(tool, arguments)` calls a
    gateway tool, `read(sha256)` reads a text file of the CAS. A GitHub branch
    moves and a package gets new versions, so answers are cached for 10 minutes;
    what a hash names never changes."""

    unavailable = SequenceError

    def __init__(
        self,
        call: Call | None,
        ttl_s: float = 600,
        store: KV | None = None,
        read: Read | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(call, ttl_s, store)
        self._read = read
        self._now = clock
        self._texts: dict[str, str] = {}
        # (stored at, sha256) of the default sources.toml in the CAS
        self._default: tuple[float, str] | None = None

    # --- the sources (a sources.toml) ------------------------------------------

    async def default_text(self) -> str:
        """The gateway's default sources as TOML text (`seq_get_default_sources`),
        comments included: what a new session's sources start from."""
        answer = await self._cached("seq_get_default_sources", {})
        toml = answer.get("toml") if isinstance(answer, dict) else None
        if not isinstance(toml, str):
            raise SequenceError("The gateway answered seq_get_default_sources without a 'toml' text.")
        return toml

    async def default_file(self) -> str:
        """The hash of the default sources.toml, stored in the CAS (again after
        STORED_TTL_S, so that it is still there when it is used)."""
        if self._default is not None and self._now() - self._default[0] < STORED_TTL_S:
            return self._default[1]
        sha256 = await self.store_text(await self.default_text())
        self._default = (self._now(), sha256)
        return sha256

    async def store_text(self, toml: str) -> str:
        """Store a sources.toml in the CAS (the user's tmp); its hash."""
        sha256 = await self.store_file(SOURCES_NAME, toml)
        self._texts[sha256] = toml
        return sha256

    async def store_file(self, name: str, text: str) -> str:
        """Store a text file in the CAS (the user's tmp) under `name`; its hash."""
        if self._call is None:
            raise SequenceError("The MRX gateway is not available on this server.")
        answer = await self._call("files_upload", {"name": name, "content": text})
        sha256 = answer.get("sha256") if isinstance(answer, dict) else None
        if not isinstance(sha256, str):
            raise SequenceError(f"The gateway stored {name} but sent no sha256.")
        return sha256

    async def text(self, sha256: str) -> str:
        """The text of a sources.toml in the CAS."""
        if sha256 in self._texts:
            return self._texts[sha256]
        if self._read is None:
            raise SequenceError("The MRX gateway is not available on this server.")
        try:
            text = await self._read(sha256)
        except Exception as e:
            raise SequenceError(f"Cannot read the sources.toml {sha256} from the CAS: {e}") from e
        if len(self._texts) >= 100:
            self._texts.clear()
        self._texts[sha256] = text
        return text

    async def sources(self, sha256: str) -> list[dict[str, Any]]:
        """The sources of a sources.toml in the CAS (`seq_list_sources`): `{name,
        description, source}` each, `source` the source object."""
        return list(_result(await self._cached("seq_list_sources", {"sha256": sha256})))

    async def source(self, sha256: str, name: str) -> SeqSource:
        """The source object of the source `name` of a sources.toml."""
        listed = await self.sources(sha256)
        for entry in listed:
            if entry.get("name") == name:
                return _seq_source(entry.get("source"))
        known = ", ".join(str(e.get("name")) for e in listed) or "none"
        raise SequenceError(f"No sequence source {name!r}. There are: {known}")

    # --- the sequences of a source -------------------------------------------

    async def sequences(self, source: SeqSource) -> dict[str, Any]:
        """The files of a source and the source pinned: `{source, files}`, each file
        `{name, type, functions, protocols, docs}` (`error` for one that could not be
        read; `protocols` maps each protocol among `functions` to the sequence
        function it calls; `docs` each function's docstring summary)."""
        answer = await self._cached("seq_list_sequences", {"source": source.model_dump()})
        if not isinstance(answer, dict) or not isinstance(answer.get("files"), list):
            raise SequenceError("The gateway answered seq_list_sequences without files.")
        files = [
            {"name": f.get("file"), **{k: v for k, v in f.items() if k != "file"}} for f in answer["files"]
        ]
        return {"source": _seq_source(answer.get("source")).model_dump(), "files": files}

    async def cas_functions(self, sha256: str) -> dict[str, Any]:
        """The sequence functions of a .py or .ipynb file in the CAS: `{functions, docs}`."""
        listed = await self.sequences(SeqSource(type="cas", path=sha256))
        f = listed["files"][0] if listed["files"] else {}
        if f.get("error"):
            raise SequenceError(f"{f.get('name') or sha256}: {f['error']}")
        return {"functions": list(f.get("functions", [])), "docs": dict(f.get("docs") or {})}

    async def params(self, seq: Sequence, doc_format: DocFormat = "text") -> dict[str, Any]:
        """`{doc, summary, params}` of the sequence's function (`seq_describe`): its
        docstring as `doc_format` asks, its first paragraph on one line, and per
        parameter its name, type, default and doc. A .seq file is built already: no
        parameters."""
        if seq.func is None:
            if seq.type != "seq":
                raise SequenceError(f"{seq.name!r}: give the sequence function.")
            return {"doc": None, "summary": None, "params": []}
        answer = await self.describe(seq, doc_format)
        return {
            "doc": answer.get("doc"),
            "summary": answer.get("summary"),
            "params": list(answer.get("params", [])),
        }

    async def describe(self, seq: Sequence, doc_format: DocFormat = "text") -> dict[str, Any]:
        """The gateway's whole `seq_describe` answer for the sequence's function: also
        the `python` and `dependencies` a build installs."""
        if seq.func is None:
            raise SequenceError(f"{seq.name!r}: give the sequence function.")
        args = {
            **seq_args(seq),
            "func": seq.func,
            **({} if doc_format == "text" else {"doc_format": doc_format}),
        }
        answer = await self._cached("seq_describe", args)
        if not isinstance(answer, dict):
            raise SequenceError("The gateway answered seq_describe without a description.")
        return answer

    async def code(self, seq: Sequence) -> dict[str, Any]:
        """The source text of the file of a sequence (`seq_get_code`): `{name, type,
        text}`, a notebook also `script` (its code cells as one script)."""
        answer = await self._cached("seq_get_code", seq_args(seq))
        got = (answer.get("files") if isinstance(answer, dict) else None) or [{}]
        text = got[0].get("text")
        if not isinstance(text, str):
            where = f" in {seq.source!r}" if isinstance(seq, SourceSequence) else ""
            raise SequenceError(
                f"{seq.name!r}{where}: {got[0].get('error') or 'the gateway sent no source text'}"
            )
        out = {"name": seq.name, "type": seq.type, "text": text}
        if isinstance(got[0].get("script"), str):
            out["script"] = got[0]["script"]
        return out

    async def protocol(
        self, seq: Sequence, context: dict[str, Any] | None = None, name: str | None = None
    ) -> tuple[protocols.Protocol, str]:
        """The protocol script of `seq` with its parameters (protocol.py), stored in the
        CAS: the script and its hash. `context` goes into its `_anyfield_json` block."""
        if seq.func is None:
            raise SequenceError(
                f"{seq.name!r} is a .seq file: a protocol script needs the code that builds it."
            )
        described = await self.describe(seq)
        code = await self.code(seq)
        neighbours: set[str] = set()
        if isinstance(seq, SourceSequence) and seq.pinned.type == "folder":
            try:
                listed = await self.sequences(seq.pinned)
                neighbours = {PurePosixPath(str(f.get("name"))).stem for f in listed["files"]}
            except SequenceError:
                pass  # only for warnings
        try:
            prot = protocols.export(
                protocols.seq_file(seq, code),
                seq.func,
                described,
                dict(seq.params),
                context,
                name,
                neighbours,
            )
        except protocols.ProtocolError as e:
            raise SequenceError(str(e)) from e
        return prot, await self.store_file(prot.file_name, prot.text)

    async def build(self, seq: Sequence, timeout_s: int = BUILD_TIMEOUT_S) -> str:
        """The hash of the sequence's .seq file in the CAS: a .seq file is one already,
        anything else is built with its parameters (`seq_build`, as a dry run's first
        step; the gateway answers the same inputs from its cache)."""
        if seq.func is None:
            if isinstance(seq, CasSequence) and seq.type == "seq":
                return seq.sha256
            raise SequenceError(f"{seq.name!r}: give the sequence function.")
        return (await self.build_answer(seq, timeout_s))[0]

    async def build_answer(
        self, seq: Sequence, timeout_s: int = BUILD_TIMEOUT_S
    ) -> tuple[str, dict[str, Any]]:
        """`seq_build` of a sequence with a function: the .seq hash and the whole
        answer (with its `definitions`)."""
        if seq.func is None:
            raise SequenceError(f"{seq.name!r}: give the sequence function.")
        args: dict[str, Any] = {**seq_args(seq), "func": seq.func, "timeout_s": timeout_s}
        if seq.params:
            args["params"] = dict(seq.params)
        answer = await self._gateway("seq_build", args)
        sha256 = answer.get("sha256") if isinstance(answer, dict) else None
        if not isinstance(sha256, str):
            raise SequenceError("The gateway answered seq_build without the hash of the .seq file.")
        return sha256, answer

    async def _gateway(self, tool: str, args: dict[str, Any]) -> Any:
        """An uncached gateway call; a failed one as SequenceError."""
        if self._call is None:
            raise SequenceError("The MRX gateway is not available.")
        try:
            return await self._call(tool, args)
        except SequenceError:
            raise
        except Exception as e:
            raise SequenceError(str(e) or type(e).__name__) from e

    async def resolve(self, name: str, source: SeqSource, file: str, func: str | None) -> SourceSequence:
        """The sequence `func` of `file` in the source `source` (named `name`), with
        the source pinned; SequenceError if there is none. Without `func`, a file with
        exactly one function means that one."""
        listed = await self.sequences(source)
        match = [f for f in listed["files"] if f["name"] == file]
        if not match:
            raise SequenceError(f"No file {file!r} in sequence source {name!r}.")
        f = match[0]
        if f.get("error"):
            raise SequenceError(f"{file!r} in {name!r} cannot be read: {f['error']}")
        return SourceSequence(
            source=name, pinned=listed["source"], type=f["type"], name=file, func=pick(file, f, func)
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
        """SequenceError unless `choice` is a sequence of its source, and the source
        is pinned (as list_sequences answers it)."""
        found = await self.resolve(choice.source, choice.pinned, choice.name, choice.func)
        if found.pinned != choice.pinned:
            raise SequenceError(
                f"The source of {choice.name!r} is not pinned: take the 'source' list_sequences answers."
            )
        if found.type != choice.type:
            raise SequenceError(f"{choice.name!r} is of type {found.type!r}, not {choice.type!r}.")


def _seq_source(value: Any) -> SeqSource:
    try:
        return SeqSource.model_validate(value)
    except ValidationError as e:
        raise SequenceError(f"The gateway answered a source object anyfield does not know: {e}") from e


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
