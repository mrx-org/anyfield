"""Sequence tools: the sequence sources of a session (a sources.toml in the CAS, to
read and replace), browse their sequences and the caller's sequence files in the CAS
and choose a sequence (sequence browser), show its protocol (protocol) and export it
as a protocol script (export_protocol). With a session the choice is stored in its
state (`sequence`, `sources`); without one it goes back to the chat.

The sources, their sequences and the parameters of a sequence come from the MRX
gateway's sequence tools (sequences.py)."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from fastmcp.exceptions import ToolError
from pydantic import Field

from . import fov as fov_ops
from .args import OptionalSessionKey
from .file_tools import UserFiles
from .foe import FoeError, fov_of_foe
from .models import CasSequence, Fov, SeqSource, Sequence, Session, SourceSequence, SourcesFile, State
from .phantom_tools import Ctx
from .scanner import protocol_context
from .sequences import DocFormat, SequenceCatalog, SequenceError

DocFormatArg = Annotated[
    DocFormat,
    Field(
        description="How to give the docstring: 'none', 'summary' (first paragraph, one line), "
        "'text' (whole, as written) or 'markdown' (whole, rendered as Markdown)"
    ),
]

SEQUENCE_APP_URI = "ui://anyfield/sequence-browser.html"
PROTOCOL_APP_URI = "ui://anyfield/protocol.html"

SourceArg = Annotated[str | None, Field(description="Name of a sequence source, from list_sequence_sources")]
SourcesArg = Annotated[
    str | None,
    Field(
        description="sha256 of the sources.toml to look `source` up in; default: the session's "
        "(state `sources`), without a session the default sources"
    ),
]
PinnedArg = Annotated[
    SeqSource | None,
    Field(
        description="Instead of looking `source` up: the source object itself, best the pinned one "
        "list_sequences answered (`source`); `source` is then only its name"
    ),
]
SeqNameArg = Annotated[
    str | None,
    Field(
        description="File name: in `source` from list_sequences; with `sha256` the optional "
        "display name of the CAS file (its extension tells .seq, .py or .ipynb)"
    ),
]
FuncArg = Annotated[
    str | None,
    Field(
        description="Sequence function in the file (list_sequences `functions`); "
        "none for a .seq file or a file with a single one"
    ),
]
SeqSha256Arg = Annotated[
    str | None,
    Field(description="CAS sequence: hash of a .seq, .py or .ipynb file (list_user_files mode='sequence')"),
]
_HASH = re.compile(r"[0-9a-f]{64}")


class Sources:
    """Which sources.toml a call means: the one given, else the session's, else the
    default one (stored in the CAS)."""

    def __init__(self, catalog: SequenceCatalog, load: Callable[[str], Awaitable[Session]]) -> None:
        self.catalog = catalog
        self.load = load

    async def sha256(self, session_key: str | None, sources: str | None) -> str:
        if sources is not None:
            h = sources.lower()
            if not _HASH.fullmatch(h):
                raise ToolError("sources must be the sha256 (64 hex digits) of a sources.toml in the CAS.")
            return h
        if session_key is not None:
            chosen = (await self.load(session_key)).state.sources
            if chosen is not None:
                return chosen.sha256
        return await guard(self.catalog.default_file())

    async def source(
        self, session_key: str | None, sources: str | None, name: str, pinned: SeqSource | None
    ) -> SeqSource:
        if pinned is not None:
            return pinned
        return await guard(self.catalog.source(await self.sha256(session_key, sources), name))


async def guard[T](coro: Awaitable[T]) -> T:
    try:
        return await coro
    except SequenceError as e:
        raise ToolError(str(e)) from e


async def resolve(
    catalog: SequenceCatalog,
    files: UserFiles | None,
    where: Sources,
    session_key: str | None,
    sources: str | None,
    source: str | None,
    pinned: SeqSource | None,
    name: str | None,
    func: str | None,
    sha256: str | None,
) -> Sequence:
    """The sequence the arguments name: one of a source (`source`, `name`, `func`,
    checked against the source's list; the source looked up in the sources.toml
    unless it is given as `pinned`) or a file in the CAS (`sha256`). ToolError for
    anything else."""
    try:
        if sha256 is not None:
            if source is not None or pinned is not None:
                raise ToolError("Give either sha256 (CAS file) or source and name, not both.")
            h = sha256.lower()
            if not _HASH.fullmatch(h):
                raise ToolError("sha256 must be the 64 hex digits of a file in the CAS.")
            file_name = name or await cas_name(files, h)
            return await catalog.resolve_cas(h, file_name, func)
        if source is None or name is None:
            raise ToolError("Give source and name (from list_sequences), or sha256 for a file in the CAS.")
        obj = await where.source(session_key, sources, source, pinned)
        return await catalog.resolve(source, obj, name, func)
    except SequenceError as e:
        raise ToolError(str(e)) from e


async def cas_name(files: UserFiles | None, sha256: str) -> str:
    """The name of a CAS sequence file, from the caller's files (it tells the kind of
    file); ToolError if it is not among them: then the name must be given."""
    name = await files.name_of(sha256) if files else None
    if name:
        return name
    raise ToolError("Not among your sequence files: give `name` (e.g. 'my.seq') with the sha256.")


def register(
    mcp: FastMCP,
    ctx: Ctx,
    *,
    catalog: SequenceCatalog,
    files: UserFiles,
    load: Callable[[str], Awaitable[Session]],
    static_dir: Path | None,
) -> None:
    from .server import app_html

    where = Sources(catalog, load)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_sequence_sources(
        session_key: OptionalSessionKey = None, sources: SourcesArg = None
    ) -> dict[str, Any]:
        """Where sequences come from: the sources of the session's sources.toml (`sha256`)
        as `sources`, each with `name`, `description` and `source` (the source object:
        `type` folder, file, module or cas, `path`, `dependencies`, `python`). Pass a
        `name` as `source` to list_sequences. Change them with save_sequence_sources."""
        sha256 = await where.sha256(session_key, sources)
        return {"sha256": sha256, "sources": await guard(catalog.sources(sha256))}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_default_sequence_sources() -> dict[str, str]:
        """The default sequence sources as TOML text (`toml`), comments included: one
        [[sources]] table per source with `name`, `type` (folder, file, module or cas),
        `path`, `description`, `dependencies` (PEP 508) and optional `python`. What a
        new session's sources start from."""
        return {"toml": await guard(catalog.default_text())}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_sequence_sources(
        session_key: OptionalSessionKey = None, sources: SourcesArg = None
    ) -> dict[str, str]:
        """The session's sequence sources as TOML text (`toml`) and the hash of that
        sources.toml in the CAS (`sha256`): the text to edit and pass to
        save_sequence_sources. Format: see get_default_sequence_sources."""
        sha256 = await where.sha256(session_key, sources)
        return {"sha256": sha256, "toml": await guard(catalog.text(sha256))}

    @mcp.tool
    async def save_sequence_sources(
        toml: Annotated[str, Field(description="The whole sources.toml (see get_sequence_sources)")],
        session_key: OptionalSessionKey = None,
    ) -> dict[str, Any]:
        """Store a sources.toml in the CAS and check it (every entry a valid source).
        With a session it becomes the session's sequence sources (state `sources`).
        Returns its `sha256` and its `sources` (as list_sequence_sources). The chosen
        sequence stays: it keeps its own pinned source."""
        sha256 = await guard(catalog.store_text(toml))
        listed = await guard(catalog.sources(sha256))
        out: dict[str, Any] = {"sha256": sha256, "sources": listed}
        if session_key is not None:
            chosen = SourcesFile(sha256=sha256)
            session = await ctx.change(session_key, lambda st: st.model_copy(update={"sources": chosen}))
            out["rev"] = session.rev
        return out

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_sequences(
        source: SourceArg = None,
        session_key: OptionalSessionKey = None,
        sources: SourcesArg = None,
        pinned: PinnedArg = None,
        sha256: Annotated[
            str | None, Field(description="Instead of `source`: a .py or .ipynb file in the CAS")
        ] = None,
    ) -> dict[str, Any]:
        """The sequence files of a source: `source` (the source object, pinned: a GitHub
        branch replaced by its commit, a package by its version) and `files`, each with
        `name`, `type` (py, ipynb, module), `functions` (its sequence functions and
        protocols), `protocols` (protocol function -> the sequence function it calls
        with other defaults, null if none), `docs` (per function the first paragraph of
        its docstring) and `error` for a file that cannot be read. With `sha256`
        instead: the one CAS file, `{functions, docs}`. Nothing is run, the source text
        is read."""
        if sha256 is not None:
            if source is not None or pinned is not None:
                raise ToolError("Give either source or sha256, not both.")
            return await guard(catalog.cas_functions(sha256.lower()))
        if source is None and pinned is None:
            raise ToolError("Give source (from list_sequence_sources) or sha256.")
        obj = await where.source(session_key, sources, source or "", pinned)
        return await guard(catalog.sequences(obj))

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_sequence_params(
        source: SourceArg = None,
        name: SeqNameArg = None,
        func: FuncArg = None,
        sha256: SeqSha256Arg = None,
        pinned: PinnedArg = None,
        session_key: OptionalSessionKey = None,
        sources: SourcesArg = None,
        doc_format: DocFormatArg = "text",
    ) -> dict[str, Any]:
        """The properties of a sequence (named as for select_sequence): the docstring of
        its function (`doc`, as `doc_format` asks; `summary` its first paragraph) and its parameters (`params`: name, type, default, doc;
        type 'unknown' means the default is no plain value; `required` that it has
        none). Units are the sequence's own (usually SI; flip angles in degrees). A
        .seq file has none. Values that differ from the defaults go into the session's
        sequence: patch_state {"sequence": {"params": {"TE": 0.01}}} (null resets one).
        Read from the source text, nothing is run."""
        choice = await resolve(
            catalog, files, where, session_key, sources, source, pinned, name, func, sha256
        )
        return {"sequence": choice.model_dump(), **await guard(catalog.params(choice, doc_format))}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_sequence_code(
        source: Annotated[str, Field(description="From list_sequence_sources")],
        name: Annotated[str, Field(description="File name in `source`, from list_sequences")],
        pinned: PinnedArg = None,
        session_key: OptionalSessionKey = None,
        sources: SourcesArg = None,
    ) -> dict[str, Any]:
        """The source text of a sequence file of a source: `name`, `type`, `text` (the
        file; a notebook's JSON) and for a notebook `script` (its code cells as one
        Python script). An edited copy becomes a sequence of its own once it is
        uploaded to the CAS (create_file_upload_url) and chosen by its sha256. A CAS
        file needs none of this: download it. Read, nothing is run."""
        obj = await where.source(session_key, sources, source, pinned)
        listed = await guard(catalog.sequences(obj))
        match = [f for f in listed["files"] if f["name"] == name]
        if not match:
            raise ToolError(f"No file {name!r} in sequence source {source!r}.")
        seq = SourceSequence(source=source, pinned=listed["source"], type=match[0]["type"], name=name)
        return await guard(catalog.code(seq))

    @mcp.tool
    async def select_sequence(
        session_key: OptionalSessionKey = None,
        source: SourceArg = None,
        name: SeqNameArg = None,
        func: FuncArg = None,
        sha256: SeqSha256Arg = None,
        pinned: PinnedArg = None,
        sources: SourcesArg = None,
    ) -> dict[str, Any]:
        """Choose a sequence: one of a source (`source`, `name` and `func` from
        list_sequences) or a file in the CAS (`sha256`, optionally `name`; `func` for a
        .py/.ipynb file). A source's sequence is stored with its source pinned. With a
        session it becomes the session's sequence (state field `sequence`), and
        everyone with the session key sees it. Returns the choice. None at all:
        patch_state {"sequence": null}. Its parameters: get_sequence_params; a new
        choice starts from its defaults (`params` {})."""
        choice = await resolve(
            catalog, files, where, session_key, sources, source, pinned, name, func, sha256
        )
        if session_key is None:
            return {"sequence": choice.model_dump()}
        session = await ctx.change(session_key, lambda st: st.model_copy(update={"sequence": choice}))
        seq = session.state.sequence
        return {"rev": session.rev, "sequence": seq.model_dump() if seq else None}

    @mcp.tool(app=AppConfig(resource_uri=SEQUENCE_APP_URI), annotations={"readOnlyHint": True})
    async def open_sequence_browser(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """Show the interactive sequence browser: a tab per sequence source and one for
        the user's sequence files in the CAS, to pick a sequence (file and function),
        and the session's sources.toml to edit and save. With a session the choice
        goes into the session; without one it comes back to the chat. Its docstring
        and parameters: open_protocol. In clients without MCP Apps this returns the
        state."""
        return await ctx.opened(session_key)

    @mcp.tool(app=AppConfig(resource_uri=PROTOCOL_APP_URI), annotations={"readOnlyHint": True})
    async def open_protocol(
        session_key: OptionalSessionKey = None,
        source: SourceArg = None,
        name: SeqNameArg = None,
        func: FuncArg = None,
        sha256: SeqSha256Arg = None,
        pinned: PinnedArg = None,
        sources: SourcesArg = None,
    ) -> dict[str, Any]:
        """Show the protocol: the chosen sequence with its docstring and an input per
        parameter (as get_sequence_params), each with a reset to its default when it
        differs. The values that differ are the sequence's `params` in the state. The
        sequence is chosen with select_sequence or in the sequence browser.
        With a session: the session's sequence, leave out the other arguments.
        Without a session: the protocol of any sequence, named as for select_sequence.
        In clients without MCP Apps this returns the state."""
        if session_key is not None:
            if any(v is not None for v in (source, name, func, sha256, pinned, sources)):
                raise ToolError(
                    "With a session the protocol shows the session's sequence: leave out source, "
                    "name, func, sha256, pinned and sources (change it with select_sequence)."
                )
            return await ctx.opened(session_key)
        choice = await resolve(catalog, files, where, None, sources, source, pinned, name, func, sha256)
        return {"key": None, "state": State(sequence=choice).model_dump()}

    @mcp.tool
    async def export_protocol(
        session_key: OptionalSessionKey = None,
        source: SourceArg = None,
        name: SeqNameArg = None,
        func: FuncArg = None,
        sha256: SeqSha256Arg = None,
        pinned: PinnedArg = None,
        sources: SourcesArg = None,
        params: Annotated[
            dict[str, Any] | None,
            Field(
                description="Parameter values (name -> JSON value, see get_sequence_params); default: "
                "the session's sequence's, else all defaults"
            ),
        ] = None,
        protocol_name: Annotated[
            str | None,
            Field(
                description="Name of the protocol, e.g. 'flair': the script's function becomes "
                "prot_flair and the file prot_flair.py. Default: from the function (seq_gre -> prot_gre)"
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Export a sequence with its parameters as a standalone protocol script (.py),
        as anyfield v3 saved protocols; nothing is built or run. With a session and no
        sequence named: the session's sequence and its parameters, with the session's
        phantom, tissues, FOV, matrix and scanner configuration (token masked) in the
        script's `_anyfield_json` block. Otherwise the sequence named as for
        select_sequence. The script has a PEP 723 block (`uv run prot_x.py` writes
        prot_x.seq), a Colab/Jupyter install guard, the `_anyfield_json` block, the
        sequence's code (inlined; imported for a module source) and `def prot_<name>()`
        with the chosen values as defaults. Stored in the user's files (tmp) and
        returned: `sha256`, `url` (download, no login), `file_name`, `prot_func`,
        `warnings`, `script` (its text). The hash works like an upload: select_sequence
        takes it as `sha256` with `func` = `prot_func`. A .seq file has no code: no protocol."""
        named = any(v is not None for v in (source, name, func, sha256, pinned))
        context: dict[str, Any] = {}
        if named:
            choice = await resolve(
                catalog, files, where, session_key, sources, source, pinned, name, func, sha256
            )
        elif session_key is not None:
            state = (await load(session_key)).state
            if state.sequence is None:
                raise ToolError(
                    "The session has no sequence: choose one first (select_sequence) or name one."
                )
            choice = state.sequence
            context = protocol_context(state)
        else:
            raise ToolError("Name a sequence (as for select_sequence) or give a session_key.")
        if params is not None:
            choice = choice.model_copy(update={"params": params})
        context = {**context, "sequence": choice.model_dump(mode="json")}
        prot, sha = await guard(catalog.protocol(choice, context, protocol_name))
        return {
            "sha256": sha,
            "url": files.download_url(sha),
            "file_name": prot.file_name,
            "prot_func": prot.name,
            "warnings": prot.warnings,
            "script": prot.text,
        }

    @mcp.tool
    async def compute_fov(
        session_key: OptionalSessionKey = None,
        sequence: Annotated[
            Sequence | None,
            Field(
                description="Without a session: the sequence (as select_sequence returns it, with its "
                "params); with a session leave it out, the session's sequence is used"
            ),
        ] = None,
        fov: Annotated[
            Fov | None,
            Field(
                description="Without a session: the current FOV, whose size stays along axes nothing bounds"
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Compute the FOV the sequence plays at, from its RF pulses alone: the
        sequence is built with its parameters (as the first step of a dry run; a .seq
        file as it is) and the gateway's rapisim_analyze_rf_foe estimates the volume
        its pulses excite, on the untransformed sequence (no FOV transform: where it
        acts at the isocentre in its own axes). That box becomes the FOV: centre,
        rotation and its extent where a pulse bounds it (a slice's thickness), the
        FOV the sequence declares in the other axes (the plane of a slice). With a
        session the session's FOV is set to it (a change, undo-able); without one it
        is only returned. Returns `fov`, `summary`, `notes`, `seq` (the .seq hash) and
        `foe` (the analysis' total_foe and seq_fov). Takes as long as a build (cached
        builds are quick)."""
        if session_key is not None:
            if sequence is not None or fov is not None:
                raise ToolError(
                    "With a session the session's sequence and FOV are used: leave out sequence and fov."
                )
            state = (await load(session_key)).state
            seq, current = state.sequence, state.fov
        else:
            seq, current = sequence, fov or Fov()
        if seq is None:
            raise ToolError("No sequence chosen: choose one first (select_sequence).")
        sha256 = await guard(catalog.build(seq))
        answer = await guard(catalog.field_of_effect(sha256))
        try:
            computed, notes = fov_of_foe(answer, current)
        except FoeError as e:
            raise ToolError(str(e)) from e
        out: dict[str, Any] = {
            "seq": sha256,
            "notes": notes + [str(w) for w in answer.get("warnings") or []],
            "foe": {"total_foe": answer.get("total_foe"), "seq_fov": answer.get("seq_fov")},
        }
        if session_key is None:
            return {**out, "fov": computed.model_dump(), "summary": fov_ops.describe(computed)}

        def put(st: State) -> State:
            if st.sequence != seq:
                raise ToolError(
                    "The session's sequence changed while its FOV was computed: compute it again."
                )
            if st.fov == current:
                return st.model_copy(update={"fov": computed})
            # Only the size of an axis nothing bounds comes from the FOV; it changed meanwhile
            return st.model_copy(update={"fov": fov_of_foe(answer, st.fov)[0]})

        session = await ctx.change(session_key, put)
        new = session.state.fov
        return {**out, "rev": session.rev, "fov": new.model_dump(), "summary": fov_ops.describe(new)}

    app_html(mcp, SEQUENCE_APP_URI, "Sequence browser", "sequence-browser-app.html", ctx.base_url, static_dir)
    app_html(mcp, PROTOCOL_APP_URI, "Protocol", "protocol-app.html", ctx.base_url, static_dir)


async def check(catalog: SequenceCatalog, old: State, new: State) -> State:
    """The new state, or ToolError unless new sequence sources are a valid
    sources.toml, a newly chosen source sequence is one of its (pinned) source (a CAS
    file needs no check: its hash is the permission) and its parameter
    values are parameters of its function, of their types. Another sequence starts
    from its defaults, unless values were set with it."""
    if new.sources is not None and new.sources != old.sources:
        await guard(catalog.sources(new.sources.sha256))
    seq, before = new.sequence, old.sequence
    if seq is None or seq == before:
        return new
    other = before is None or _bare(seq) != _bare(before)
    if other and before is not None and seq.params and seq.params == before.params:
        seq = seq.model_copy(update={"params": {}})
        new = new.model_copy(update={"sequence": seq})
    try:
        if other and not isinstance(seq, CasSequence):
            await catalog.check(seq)
        if seq.params:
            check_params(seq.params, (await catalog.params(seq))["params"])
    except SequenceError as e:
        raise ToolError(str(e)) from e
    return new


def _bare(seq: Sequence) -> Sequence:
    return seq.model_copy(update={"params": {}})


_TYPES: dict[str, tuple[type, ...]] = {
    "int": (int,),
    "float": (int, float),
    "bool": (bool,),
    "str": (str,),
    "list": (list,),
    "ndarray": (list,),
}


def check_params(values: dict[str, Any], declared: list[dict[str, Any]]) -> None:
    """ToolError unless every value is one of the function's parameters (get_sequence_params)
    and of its type. 'unknown' with a default (no plain value) stays at that default;
    without one it takes any JSON value."""
    by_name = {p["name"]: p for p in declared}
    for name, value in values.items():
        p = by_name.get(name)
        if p is None:
            known = ", ".join(by_name) or "none"
            raise ToolError(f"{name!r} is no parameter of the sequence. It has: {known}")
        kind = p.get("type")
        if kind == "unknown":
            if p.get("default") is not None:
                raise ToolError(f"{name!r} has no plain default ({p['default']}): it cannot be set.")
            continue
        types = _TYPES.get(kind)
        if types and (not isinstance(value, types) or (kind != "bool" and isinstance(value, bool))):
            raise ToolError(f"{name!r} must be of type {kind}, not {json.dumps(value)}.")
