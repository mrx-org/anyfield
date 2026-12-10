"""Sequence tool: sources and sequences from the gateway, the parameters of a
sequence, selection of a source sequence or a CAS file, the sequence browser app."""

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from gateway_files import files_info, files_list

from anyfield.file_tools import UserFiles
from anyfield.sequences import SequenceCatalog
from anyfield.server import build
from anyfield.store import MemoryStore

SEQ = "d" * 64
PY = "e" * 64
TWO = "c" * 64
USER_FILES = [
    {"name": "my.seq", "hash": SEQ, "uploaded_at": "2026-11-02"},
    {"name": "mine.py", "hash": PY, "uploaded_at": "2026-11-01"},
    {"name": "two.ipynb", "hash": TWO, "uploaded_at": "2026-11-01"},
    {"name": "x.zip", "hash": "f" * 64, "uploaded_at": "2026-11-03"},
]
GRE_URL = "https://raw.githubusercontent.com/pulseq/pypulseq/abc/examples/scripts/write_gre.py"

SOURCES = [
    {
        "source": "pypulseq_examples",
        "type": "folder",
        "origin": "https://github.com/x",
        "description": "Examples",
    },
    {
        "source": "mrseq.sequences",
        "type": "module",
        "origin": "https://pypi.org/project/mrseq/",
        "description": "",
    },
]
FILES = {
    "pypulseq_examples": [
        {
            "name": "write_gre.py",
            "type": "py",
            "url": GRE_URL,
            "functions": ["main"],
            "docs": {"main": "A GRE."},
        },
        {"name": "two.py", "type": "py", "url": "https://x/two.py", "functions": ["a", "b"], "docs": {}},
        {
            "name": "broken.py",
            "type": "py",
            "url": "https://x/broken.py",
            "functions": [],
            "error": "SyntaxError",
        },
        {"name": "ready.seq", "type": "seq", "url": "https://x/ready.seq", "functions": []},
    ],
    "mrseq.sequences": [
        {"name": "epi2d_se.py", "type": "module", "url": "mrseq.sequences.epi2d_se@1", "functions": ["main"]},
    ],
}
PARAMS = [{"name": "n_x", "type": "int", "default": 64, "doc": "Readout samples."}]
DEFAULT_TOML = '# The source registry\n\n[[sources]]\nname = "pypulseq_examples"\n'
CAS_FUNCTIONS = {PY: ["seq_mine"], TWO: ["a", "b"]}


class FakeGateway:
    def __init__(self):
        self.calls = []

    async def __call__(self, tool, arguments):
        self.calls.append((tool, arguments))
        if tool == "files_list":
            return files_list(USER_FILES, arguments)
        if tool == "files_info":
            return files_info(USER_FILES, arguments)
        if tool == "seq_list_sources":
            return {"result": SOURCES}
        if tool == "seq_get_default_sources":
            return {"toml": DEFAULT_TOML}
        if tool == "seq_list_sequences":
            if "sha256" in arguments:
                functions = CAS_FUNCTIONS.get(arguments["sha256"])
                if functions is None:
                    raise ToolError("unknown hash")
                return {"result": [{"name": "f", "type": "py", "functions": functions, "docs": {}}]}
            if arguments["source"] not in FILES:
                raise ToolError("Unknown source")
            if arguments.get("doc_format") == "markdown":
                return {
                    "result": [
                        {**f, "docs": {k: f"**{v}**" for k, v in f.get("docs", {}).items()}}
                        for f in FILES[arguments["source"]]
                    ]
                }
            return {"result": FILES[arguments["source"]]}
        if tool == "seq_get_code":
            if arguments["url"] == "https://x/broken.py":
                return {"files": [{"name": "broken.py", "error": "larger than 1 MB"}]}
            return {
                "files": [
                    {"name": "write_gre.py", "type": "py", "url": arguments["url"], "text": "def main(): ..."}
                ]
            }
        if tool == "seq_get_params":
            doc = "#### Create a GRE." if arguments.get("doc_format") == "markdown" else "Create a GRE."
            return {"func": arguments["func"], "doc": doc, "summary": "Create a GRE.", "params": PARAMS}
        raise ToolError(tool)


@pytest.fixture
def gateway():
    return FakeGateway()


@pytest.fixture
async def client(as_user, gateway):
    as_user("alice")
    mcp = build(
        MemoryStore(),
        "https://anyfield.test",
        files=UserFiles(gateway, "https://gw.test"),
        sequences=SequenceCatalog(gateway),
    )
    async with Client(mcp) as c:
        c.key = (await c.call_tool("create_project", {})).structured_content["key"]
        yield c


async def call(c, tool, **args):
    r = (await c.call_tool(tool, args)).structured_content
    return r["result"] if isinstance(r, dict) and set(r) == {"result"} else r


async def test_sources_and_sequences_come_from_the_gateway(client, gateway):
    assert await call(client, "list_sequence_sources") == SOURCES
    files = await call(client, "list_sequences", source="pypulseq_examples")
    assert [f["name"] for f in files] == ["write_gre.py", "two.py", "broken.py", "ready.seq"]
    assert files[0]["docs"] == {"main": "A GRE."} and files[2]["error"] == "SyntaxError"
    # Cached: a second listing does not ask the gateway again
    await call(client, "list_sequences", source="pypulseq_examples")
    assert sum(t == "seq_list_sequences" for t, _ in gateway.calls) == 1
    assert await call(client, "list_sequences", sha256=PY) == [{"functions": ["seq_mine"], "docs": {}}]
    with pytest.raises(ToolError, match="Unknown source"):
        await call(client, "list_sequences", source="nope")
    with pytest.raises(ToolError, match="exactly one"):
        await call(client, "list_sequences")


async def test_default_sources_come_from_the_gateway_as_toml(client, gateway):
    assert await call(client, "get_default_sequence_sources") == {"toml": DEFAULT_TOML}
    await call(client, "get_default_sequence_sources")
    assert sum(t == "seq_get_default_sources" for t, _ in gateway.calls) == 1


async def test_select_a_source_sequence(client):
    alone = await call(client, "select_sequence", source="pypulseq_examples", name="write_gre.py")
    assert alone["sequence"]["func"] == "main" and alone["sequence"]["url"] == GRE_URL
    r = await call(
        client,
        "select_sequence",
        session_key=client.key,
        source="mrseq.sequences",
        name="epi2d_se.py",
        func="main",
    )
    state = (await call(client, "get_state", session_key=client.key))["state"]
    assert (
        state["sequence"]
        == r["sequence"]
        == {
            "source": "mrseq.sequences",
            "type": "module",
            "url": "mrseq.sequences.epi2d_se@1",
            "name": "epi2d_se.py",
            "func": "main",
            "params": {},
        }
    )
    seq = await call(client, "select_sequence", source="pypulseq_examples", name="ready.seq")
    assert seq["sequence"]["func"] is None
    with pytest.raises(ToolError, match="no sequence function"):
        await call(client, "select_sequence", source="pypulseq_examples", name="write_gre.py", func="x")
    with pytest.raises(ToolError, match="give one of a, b"):
        await call(client, "select_sequence", source="pypulseq_examples", name="two.py")
    with pytest.raises(ToolError, match="cannot be read"):
        await call(client, "select_sequence", source="pypulseq_examples", name="broken.py")
    with pytest.raises(ToolError, match="No file"):
        await call(client, "select_sequence", source="pypulseq_examples", name="gre.py")


async def test_patch_state_checks_source_sequences(client):
    bad = {
        "source": "pypulseq_examples",
        "type": "py",
        "url": "https://elsewhere/x.py",
        "name": "x.py",
        "func": "f",
    }
    with pytest.raises(ToolError, match="No file"):
        await call(client, "patch_state", session_key=client.key, patch={"sequence": bad})
    moved = {
        "source": "pypulseq_examples",
        "type": "py",
        "url": "https://old/write_gre.py",
        "name": "write_gre.py",
    }
    with pytest.raises(ToolError, match="is not at"):
        await call(
            client, "patch_state", session_key=client.key, patch={"sequence": {**moved, "func": "main"}}
        )
    r = await call(client, "patch_state", session_key=client.key, patch={"sequence": None})
    assert r["state"]["sequence"] is None


async def test_select_a_cas_sequence(client):
    r = await call(client, "select_sequence", session_key=client.key, sha256=SEQ)
    assert r["sequence"] == {"sha256": SEQ, "type": "seq", "name": "my.seq", "func": None, "params": {}}
    # A file with one function: that one
    r = await call(client, "select_sequence", sha256=PY)
    assert r["sequence"] == {"sha256": PY, "type": "py", "name": "mine.py", "func": "seq_mine", "params": {}}
    with pytest.raises(ToolError, match="no sequence function 'x'"):
        await call(client, "select_sequence", sha256=PY, func="x")
    with pytest.raises(ToolError, match="give one of a, b"):
        await call(client, "select_sequence", sha256=TWO)
    with pytest.raises(ToolError, match="give no function"):
        await call(client, "select_sequence", sha256=SEQ, func="f")
    with pytest.raises(ToolError, match="give `name`"):
        await call(client, "select_sequence", sha256="0" * 64)
    with pytest.raises(ToolError, match="no sequence file"):
        await call(client, "select_sequence", sha256="0" * 64, name="x.zip")
    with pytest.raises(ToolError, match="64 hex digits"):
        await call(client, "select_sequence", sha256="nope")


async def test_parameter_values_are_checked(client):
    await call(
        client, "select_sequence", session_key=client.key, source="pypulseq_examples", name="write_gre.py"
    )
    r = await call(
        client, "patch_state", session_key=client.key, patch={"sequence": {"params": {"n_x": 128}}}
    )
    assert r["state"]["sequence"]["params"] == {"n_x": 128}
    with pytest.raises(ToolError, match="no parameter"):
        await call(client, "patch_state", session_key=client.key, patch={"sequence": {"params": {"nope": 1}}})
    with pytest.raises(ToolError, match="must be of type int"):
        await call(
            client, "patch_state", session_key=client.key, patch={"sequence": {"params": {"n_x": 1.5}}}
        )
    with pytest.raises(ToolError, match="must be of type int"):
        await call(
            client, "patch_state", session_key=client.key, patch={"sequence": {"params": {"n_x": True}}}
        )
    r = await call(
        client, "patch_state", session_key=client.key, patch={"sequence": {"params": {"n_x": None}}}
    )
    assert r["state"]["sequence"]["params"] == {}


async def test_another_sequence_starts_from_its_defaults(client):
    await call(
        client, "select_sequence", session_key=client.key, source="pypulseq_examples", name="write_gre.py"
    )
    await call(client, "patch_state", session_key=client.key, patch={"sequence": {"params": {"n_x": 128}}})
    r = await call(
        client,
        "patch_state",
        session_key=client.key,
        patch={
            "sequence": {"func": "seq_mine", "sha256": PY, "name": "mine.py", "source": None, "url": None}
        },
    )
    assert r["state"]["sequence"]["params"] == {}
    r = await call(
        client, "select_sequence", session_key=client.key, source="pypulseq_examples", name="write_gre.py"
    )
    assert r["sequence"]["params"] == {}


async def test_sequence_params(client, gateway):
    r = await call(
        client, "get_sequence_params", source="pypulseq_examples", name="write_gre.py", func="main"
    )
    assert r["doc"] == "Create a GRE." and r["params"] == PARAMS and r["sequence"]["url"] == GRE_URL
    assert gateway.calls[-1] == (
        "seq_get_params",
        {"source": "pypulseq_examples", "url": GRE_URL, "func": "main"},
    )
    await call(client, "get_sequence_params", sha256=PY, name="mine.py")
    assert gateway.calls[-1] == ("seq_get_params", {"sha256": PY, "func": "seq_mine"})
    r = await call(client, "get_sequence_params", sha256=SEQ, name="my.seq")
    assert r["params"] == [] and r["doc"] is None


async def test_doc_format_goes_to_the_gateway(client, gateway):
    args = {"source": "pypulseq_examples", "name": "write_gre.py", "func": "main"}
    r = await call(client, "get_sequence_params", **args, doc_format="markdown")
    assert (r["doc"], r["summary"]) == ("#### Create a GRE.", "Create a GRE.")
    assert gateway.calls[-1] == (
        "seq_get_params",
        {"source": "pypulseq_examples", "url": GRE_URL, "func": "main", "doc_format": "markdown"},
    )
    files = await call(client, "list_sequences", source="pypulseq_examples", doc_format="markdown")
    assert files[0]["docs"] == {"main": "**A GRE.**"}
    assert gateway.calls[-1] == (
        "seq_list_sequences",
        {"source": "pypulseq_examples", "doc_format": "markdown"},
    )
    # The default is the gateway's: not sent, so the listing get_sequence_params
    # resolved the file with is the one cached
    await call(client, "list_sequences", source="pypulseq_examples", doc_format="summary")
    listed = [a for t, a in gateway.calls if t == "seq_list_sequences"]
    assert listed == [
        {"source": "pypulseq_examples"},
        {"source": "pypulseq_examples", "doc_format": "markdown"},
    ]


async def test_sequence_code(client, gateway):
    r = await call(client, "get_sequence_code", source="pypulseq_examples", name="write_gre.py")
    assert r == {"name": "write_gre.py", "type": "py", "url": GRE_URL, "text": "def main(): ..."}
    assert gateway.calls[-1] == ("seq_get_code", {"source": "pypulseq_examples", "url": GRE_URL})
    with pytest.raises(ToolError, match="larger than 1 MB"):
        await call(client, "get_sequence_code", source="pypulseq_examples", name="broken.py")
    with pytest.raises(ToolError, match="No file"):
        await call(client, "get_sequence_code", source="pypulseq_examples", name="nope.py")


async def test_without_gateway(as_user):
    as_user("alice")
    async with Client(build(MemoryStore(), "https://anyfield.test")) as c:
        with pytest.raises(ToolError, match="not available"):
            await c.call_tool("list_sequence_sources", {})


async def test_sequence_files_of_the_user(client):
    listed = await call(client, "list_user_files", folder="tmp", mode="sequence")
    assert sorted(f["name"] for f in listed["files"]) == ["mine.py", "my.seq", "two.ipynb"]


async def test_sequence_browser_is_an_app(client):
    tool = next(t for t in await client.list_tools() if t.name == "open_sequence_browser")
    assert tool.meta["ui"]["resourceUri"] == "ui://anyfield/sequence-browser.html"
    r = await call(client, "open_sequence_browser", session_key=client.key)
    assert r["key"] == client.key and r["state"]["sequence"] is None


async def test_protocol_is_an_app(client):
    tool = next(t for t in await client.list_tools() if t.name == "open_protocol")
    assert tool.meta["ui"]["resourceUri"] == "ui://anyfield/protocol.html"
    await call(
        client, "select_sequence", session_key=client.key, source="pypulseq_examples", name="write_gre.py"
    )
    r = await call(client, "open_protocol", session_key=client.key)
    assert r["key"] == client.key and r["state"]["sequence"]["url"] == GRE_URL
    with pytest.raises(ToolError, match="session's sequence"):
        await call(client, "open_protocol", session_key=client.key, sha256=PY)


async def test_protocol_without_a_session(client):
    r = await call(client, "open_protocol", source="pypulseq_examples", name="write_gre.py")
    assert r["key"] is None and r["state"]["sequence"]["func"] == "main"
    r = await call(client, "open_protocol", sha256=PY)
    assert r["state"]["sequence"] == {
        "sha256": PY,
        "type": "py",
        "name": "mine.py",
        "func": "seq_mine",
        "params": {},
    }
    with pytest.raises(ToolError, match="Give source and name"):
        await call(client, "open_protocol")
