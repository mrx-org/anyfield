"""Sequence tools: browse the sequence sources and the caller's sequence files in the
CAS and choose a sequence (sequence browser), show its protocol (protocol). With a
session the choice is stored in its state (`sequence`); without one it goes back to
the chat.

The sources, their sequences and the parameters of a sequence come from the MRX
gateway's sequence tools (sequences.py)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from fastmcp.exceptions import ToolError
from pydantic import Field

from .args import OptionalSessionKey
from .file_tools import UserFiles
from .models import CasSequence, Sequence, State
from .phantom_tools import Ctx
from .phantoms import PhantomError
from .sequences import SequenceCatalog, SequenceError

SEQUENCE_APP_URI = "ui://anyfield/sequence-browser.html"
PROTOCOL_APP_URI = "ui://anyfield/protocol.html"

SourceArg = Annotated[str | None, Field(description="Sequence source, from list_sequence_sources")]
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


async def resolve(
    catalog: SequenceCatalog,
    files: UserFiles | None,
    source: str | None,
    name: str | None,
    func: str | None,
    sha256: str | None,
) -> Sequence:
    """The sequence the arguments name: one of a source (`source`, `name`, `func`,
    checked against the source's list) or a file in the CAS (`sha256`). ToolError
    for anything else."""
    try:
        if sha256 is not None:
            if source is not None:
                raise ToolError("Give either sha256 (CAS file) or source and name, not both.")
            h = sha256.lower()
            if not re.fullmatch(r"[0-9a-f]{64}", h):
                raise ToolError("sha256 must be the 64 hex digits of a file in the CAS.")
            file_name = name or await cas_name(files, h)
            return await catalog.resolve_cas(h, file_name, func)
        if source is None or name is None:
            raise ToolError("Give source and name (from list_sequences), or sha256 for a file in the CAS.")
        return await catalog.resolve(source, name, func)
    except SequenceError as e:
        raise ToolError(str(e)) from e


async def cas_name(files: UserFiles | None, sha256: str) -> str:
    """The name of a CAS sequence file, from the caller's files (it tells the kind of
    file); ToolError if it is not among them: then the name must be given."""
    try:
        for entry in await files.list(mode="sequence") if files else []:
            if entry["sha256"] == sha256 and entry["name"]:
                return entry["name"]
    except (PhantomError, ToolError):
        pass
    raise ToolError("Not among your sequence files: give `name` (e.g. 'my.seq') with the sha256.")


def register(
    mcp: FastMCP,
    ctx: Ctx,
    *,
    catalog: SequenceCatalog,
    files: UserFiles,
    static_dir: Path | None,
) -> None:
    from .server import app_html

    async def guard(coro):
        try:
            return await coro
        except SequenceError as e:
            raise ToolError(str(e)) from e

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_sequence_sources() -> list[dict[str, Any]]:
        """Where sequences come from: `source` (its name), `type` (folder, file or module:
        a Python package), `origin` (URL) and `description`."""
        return await guard(catalog.sources())

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_default_sequence_sources() -> dict[str, str]:
        """The default sequence sources as TOML text (`toml`), comments included: one
        [[sources]] table per source with `name`, `type` (folder, file or module),
        `path`, `description`, `dependencies` (PEP 508) and optional `python`. The
        sources list_sequence_sources returns, in the form they are written in."""
        return {"toml": await guard(catalog.default_sources())}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def list_sequences(
        source: Annotated[str | None, Field(description="From list_sequence_sources")] = None,
        sha256: Annotated[
            str | None, Field(description="Instead of `source`: a .py or .ipynb file in the CAS")
        ] = None,
    ) -> list:
        """The sequence files of a source: `name`, `type` (seq, py, ipynb, module), `url`
        (pinned to a commit; for a module its dotted path and version), `functions` (its
        sequence functions and protocols, none for .seq), `protocols` (protocol function ->
        the sequence function it calls with other defaults, null if none), `docs` (first
        docstring line per function) and `error` for a file that cannot be read. With `sha256` instead: the one CAS
        file, `{functions, docs}`. Nothing is run, the source text is read."""
        if (source is None) == (sha256 is None):
            raise ToolError("Give exactly one of source and sha256.")
        if sha256 is not None:
            return [await guard(catalog.cas_functions(sha256.lower()))]
        return await guard(catalog.sequences(source))

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_sequence_params(
        source: SourceArg = None,
        name: SeqNameArg = None,
        func: FuncArg = None,
        sha256: SeqSha256Arg = None,
    ) -> dict[str, Any]:
        """The properties of a sequence (named as for select_sequence): the docstring of
        its function (`doc`) and its parameters (`params`: name, type, default, doc;
        type 'unknown' means the default is no plain value). Units are the sequence's
        own (usually SI; flip angles in degrees). A .seq file has none. Read from the
        source text, nothing is run."""
        choice = await resolve(catalog, files, source, name, func, sha256)
        return {"sequence": choice.model_dump(), **await guard(catalog.params(choice))}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_sequence_code(
        source: Annotated[str, Field(description="From list_sequence_sources")],
        name: Annotated[str, Field(description="File name in `source`, from list_sequences")],
    ) -> dict[str, Any]:
        """The source text of a sequence file of a source: `name`, `type`, `url` (pinned),
        `text` (the file; a notebook's JSON) and for a notebook `script` (its code cells
        as one Python script). An edited copy becomes a sequence of its own once it is
        uploaded to the CAS (create_file_upload_url) and chosen by its sha256. A CAS
        file needs none of this: download it. Read, nothing is run."""
        return await guard(catalog.code(source, name))

    @mcp.tool
    async def select_sequence(
        session_key: OptionalSessionKey = None,
        source: SourceArg = None,
        name: SeqNameArg = None,
        func: FuncArg = None,
        sha256: SeqSha256Arg = None,
    ) -> dict[str, Any]:
        """Choose a sequence: one of a source (`source`, `name` and `func` from
        list_sequences) or a file in the CAS (`sha256`, optionally `name`; `func` for a
        .py/.ipynb file). With a session it becomes the session's sequence (state field
        `sequence`), and everyone with the session key sees it. Returns the choice.
        None at all: patch_state {"sequence": null}. Its parameters: get_sequence_params."""
        choice = await resolve(catalog, files, source, name, func, sha256)
        if session_key is None:
            return {"sequence": choice.model_dump()}
        session = await ctx.change(session_key, lambda st: st.model_copy(update={"sequence": choice}))
        seq = session.state.sequence
        return {"rev": session.rev, "sequence": seq.model_dump() if seq else None}

    @mcp.tool(app=AppConfig(resource_uri=SEQUENCE_APP_URI), annotations={"readOnlyHint": True})
    async def open_sequence_browser(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """Show the interactive sequence browser: a tab per sequence source and one for
        the user's sequence files in the CAS, to pick a sequence (file and function).
        With a session the choice goes into the session; without one it comes back to
        the chat. Its docstring and parameters: open_protocol. In clients without MCP
        Apps this returns the state."""
        return await ctx.opened(session_key)

    @mcp.tool(app=AppConfig(resource_uri=PROTOCOL_APP_URI), annotations={"readOnlyHint": True})
    async def open_protocol(
        session_key: OptionalSessionKey = None,
        source: SourceArg = None,
        name: SeqNameArg = None,
        func: FuncArg = None,
        sha256: SeqSha256Arg = None,
    ) -> dict[str, Any]:
        """Show the protocol: the chosen sequence with its docstring and parameters
        (defaults, types and docs, as get_sequence_params). Read only: the sequence is
        chosen with select_sequence or in the sequence browser.
        With a session: the session's sequence, leave out the other arguments.
        Without a session: the protocol of any sequence, named as for select_sequence.
        In clients without MCP Apps this returns the state."""
        if session_key is not None:
            if any(v is not None for v in (source, name, func, sha256)):
                raise ToolError(
                    "With a session the protocol shows the session's sequence: leave out source, "
                    "name, func and sha256 (change it with select_sequence)."
                )
            return await ctx.opened(session_key)
        choice = await resolve(catalog, files, source, name, func, sha256)
        return {"key": None, "state": State(sequence=choice).model_dump()}

    app_html(mcp, SEQUENCE_APP_URI, "Sequence browser", "sequence-browser-app.html", ctx.base_url, static_dir)
    app_html(mcp, PROTOCOL_APP_URI, "Protocol", "protocol-app.html", ctx.base_url, static_dir)


async def check(catalog: SequenceCatalog, old: State, new: State) -> None:
    """ToolError unless a newly chosen source sequence is one of its source (a CAS
    file needs no check: its hash is the permission)."""
    seq = new.sequence
    if seq is None or isinstance(seq, CasSequence) or seq == old.sequence:
        return
    try:
        await catalog.check(seq)
    except SequenceError as e:
        raise ToolError(str(e)) from e
