"""Sequence tool: the sources of a session (a sources.toml in the CAS), sequences from the gateway, the parameters of a
sequence, selection of a source sequence or a CAS file, the sequence browser app."""

import hashlib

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

EXAMPLES = {
    "type": "folder",
    "path": "https://github.com/pulseq/pypulseq/tree/master/examples/scripts",
    "dependencies": ["pypulseq"],
    "python": "3.12",
}
EXAMPLES_PINNED = {
    **EXAMPLES,
    "path": "https://github.com/pulseq/pypulseq/tree/" + "a" * 40 + "/examples/scripts",
}
MRSEQ = {"type": "module", "path": "mrseq.sequences", "dependencies": ["mrseq"], "python": "3.12"}
MRSEQ_PINNED = {**MRSEQ, "dependencies": ["mrseq==0.4.1"]}
SOURCES = [
    {"name": "pypulseq_examples", "description": "Examples", "source": EXAMPLES},
    {"name": "mrseq", "description": "", "source": MRSEQ},
]
FILES = {
    EXAMPLES["path"]: (
        EXAMPLES_PINNED,
        [
            {"file": "write_gre.py", "type": "py", "functions": ["main"], "docs": {"main": "A GRE."}},
            {"file": "two.py", "type": "py", "functions": ["a", "b"], "docs": {}},
            {"file": "broken.py", "type": "py", "functions": [], "error": "SyntaxError"},
        ],
    ),
    MRSEQ["path"]: (MRSEQ_PINNED, [{"file": "epi2d_se.py", "type": "module", "functions": ["main"]}]),
}
for pinned, files in list(FILES.values()):
    FILES[pinned["path"]] = (pinned, files)
PARAMS = [{"name": "n_x", "type": "int", "default": 64, "doc": "Readout samples."}]
DEFAULT_TOML = '# The sequence sources\n\n[[sources]]\nname = "pypulseq_examples"\n'
CAS_FUNCTIONS = {PY: ["seq_mine"], TWO: ["a", "b"]}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class FakeGateway:
    def __init__(self):
        self.calls = []
        self.stored = {}

    async def __call__(self, tool, arguments):
        self.calls.append((tool, arguments))
        if tool == "files_list":
            return files_list(USER_FILES, arguments)
        if tool == "files_info":
            return files_info(USER_FILES, arguments)
        if tool == "files_upload":
            h = sha(arguments["content"])
            self.stored[h] = arguments["content"]
            return {"sha256": h, "name": arguments["name"], "path": f"tmp/{h}"}
        if tool == "seq_get_default_sources":
            return {"toml": DEFAULT_TOML}
        if tool == "seq_list_sources":
            text = self.stored.get(arguments["sha256"])
            if text is None:
                raise ToolError("not in the CAS")
            if "invalid" in text:
                raise ToolError("not valid TOML")
            return {"result": SOURCES[:1] if "only examples" in text else SOURCES}
        if tool == "seq_list_sequences":
            source = arguments["source"]
            if source["type"] == "cas":
                functions = CAS_FUNCTIONS.get(source["path"])
                if functions is None:
                    raise ToolError("unknown hash")
                return {"source": source, "files": [{"file": "f", "type": "py", "functions": functions}]}
            if source["path"] not in FILES:
                raise ToolError("Unknown source")
            pinned, files = FILES[source["path"]]
            return {"source": pinned, "files": files}
        if tool == "seq_get_code":
            if arguments.get("file") == "broken.py":
                return {"files": [{"file": "broken.py", "error": "larger than 1 MB"}]}
            return {"files": [{"file": "write_gre.py", "type": "py", "text": "def main(): ..."}]}
        if tool == "seq_describe":
            doc = "#### Create a GRE." if arguments.get("doc_format") == "markdown" else "Create a GRE."
            return {"func": arguments["func"], "doc": doc, "summary": "Create a GRE.", "params": PARAMS}
        raise ToolError(tool)


@pytest.fixture
def gateway():
    return FakeGateway()


@pytest.fixture
async def client(as_user, gateway):
    as_user("alice")

    async def read(sha256):
        return gateway.stored[sha256]

    mcp = build(
        MemoryStore(),
        "https://anyfield.test",
        files=UserFiles(gateway, "https://gw.test"),
        sequences=SequenceCatalog(gateway, read=read),
    )
    async with Client(mcp) as c:
        c.key = (await c.call_tool("create_project", {})).structured_content["key"]
        yield c


async def call(c, tool, **args):
    r = (await c.call_tool(tool, args)).structured_content
    return r["result"] if isinstance(r, dict) and set(r) == {"result"} else r


GRE = {
    "source": "pypulseq_examples",
    "pinned": EXAMPLES_PINNED,
    "type": "py",
    "name": "write_gre.py",
    "func": "main",
    "params": {},
}


async def test_a_new_project_has_the_default_sources_in_the_cas(client, gateway):
    state = (await call(client, "get_state", session_key=client.key))["state"]
    assert state["sources"] == {"sha256": sha(DEFAULT_TOML)}
    assert gateway.stored[sha(DEFAULT_TOML)] == DEFAULT_TOML
    assert gateway.calls[1] == ("files_upload", {"name": "sources.toml", "content": DEFAULT_TOML})


async def test_sources_and_sequences_come_from_the_gateway(client, gateway):
    listed = await call(client, "list_sequence_sources", session_key=client.key)
    assert listed == {"sha256": sha(DEFAULT_TOML), "sources": SOURCES}
    # Without a session: the default sources too
    assert (await call(client, "list_sequence_sources"))["sha256"] == sha(DEFAULT_TOML)
    r = await call(client, "list_sequences", source="pypulseq_examples", session_key=client.key)
    assert r["source"] == EXAMPLES_PINNED
    assert [f["name"] for f in r["files"]] == ["write_gre.py", "two.py", "broken.py"]
    assert r["files"][0]["docs"] == {"main": "A GRE."} and r["files"][2]["error"] == "SyntaxError"
    # Cached: a second listing does not ask the gateway again
    await call(client, "list_sequences", source="pypulseq_examples")
    assert sum(t == "seq_list_sequences" for t, _ in gateway.calls) == 1
    assert (await call(client, "list_sequences", pinned=EXAMPLES_PINNED))["source"] == EXAMPLES_PINNED
    assert await call(client, "list_sequences", sha256=PY) == {"functions": ["seq_mine"], "docs": {}}
    with pytest.raises(ToolError, match="No sequence source 'nope'"):
        await call(client, "list_sequences", source="nope")
    with pytest.raises(ToolError, match="Give source"):
        await call(client, "list_sequences")


async def test_default_sources_come_from_the_gateway_as_toml(client, gateway):
    assert await call(client, "get_default_sequence_sources") == {"toml": DEFAULT_TOML}
    await call(client, "get_default_sequence_sources")
    assert sum(t == "seq_get_default_sources" for t, _ in gateway.calls) == 1


async def test_save_the_sources_of_a_session(client, gateway):
    assert await call(client, "get_sequence_sources", session_key=client.key) == {
        "sha256": sha(DEFAULT_TOML),
        "toml": DEFAULT_TOML,
    }
    mine = DEFAULT_TOML + "# only examples\n"
    r = await call(client, "save_sequence_sources", toml=mine, session_key=client.key)
    assert r["sha256"] == sha(mine) and r["sources"] == SOURCES[:1]
    state = (await call(client, "get_state", session_key=client.key))["state"]
    assert state["sources"] == {"sha256": sha(mine)}
    assert (await call(client, "get_sequence_sources", session_key=client.key))["toml"] == mine
    listed = await call(client, "list_sequence_sources", session_key=client.key)
    assert [s["name"] for s in listed["sources"]] == ["pypulseq_examples"]
    with pytest.raises(ToolError, match="No sequence source 'mrseq'"):
        await call(client, "list_sequences", source="mrseq", session_key=client.key)
    # Without a session: stored and checked, nothing chosen
    other = DEFAULT_TOML + "# another\n"
    assert (await call(client, "save_sequence_sources", toml=other))["sha256"] == sha(other)
    state = (await call(client, "get_state", session_key=client.key))["state"]
    assert state["sources"] == {"sha256": sha(mine)}
    with pytest.raises(ToolError, match="not valid TOML"):
        await call(client, "save_sequence_sources", toml="invalid", session_key=client.key)
    with pytest.raises(ToolError, match="not in the CAS"):
        await call(client, "patch_state", session_key=client.key, patch={"sources": {"sha256": "0" * 64}})


async def test_select_a_source_sequence(client):
    alone = await call(client, "select_sequence", source="pypulseq_examples", name="write_gre.py")
    assert alone["sequence"] == GRE
    r = await call(
        client,
        "select_sequence",
        session_key=client.key,
        source="mrseq",
        name="epi2d_se.py",
        func="main",
    )
    state = (await call(client, "get_state", session_key=client.key))["state"]
    assert (
        state["sequence"]
        == r["sequence"]
        == {
            "source": "mrseq",
            "pinned": MRSEQ_PINNED,
            "type": "module",
            "name": "epi2d_se.py",
            "func": "main",
            "params": {},
        }
    )
    with pytest.raises(ToolError, match="no sequence function"):
        await call(client, "select_sequence", source="pypulseq_examples", name="write_gre.py", func="x")
    with pytest.raises(ToolError, match="give one of a, b"):
        await call(client, "select_sequence", source="pypulseq_examples", name="two.py")
    with pytest.raises(ToolError, match="cannot be read"):
        await call(client, "select_sequence", source="pypulseq_examples", name="broken.py")
    with pytest.raises(ToolError, match="No file"):
        await call(client, "select_sequence", source="pypulseq_examples", name="gre.py")


async def test_patch_state_checks_source_sequences(client):
    with pytest.raises(ToolError, match="No file"):
        await call(client, "patch_state", session_key=client.key, patch={"sequence": {**GRE, "name": "x.py"}})
    with pytest.raises(ToolError, match="not pinned"):
        await call(
            client, "patch_state", session_key=client.key, patch={"sequence": {**GRE, "pinned": EXAMPLES}}
        )
    r = await call(client, "patch_state", session_key=client.key, patch={"sequence": GRE})
    assert r["state"]["sequence"] == GRE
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
            "sequence": {"func": "seq_mine", "sha256": PY, "name": "mine.py", "source": None, "pinned": None}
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
    assert r["doc"] == "Create a GRE." and r["params"] == PARAMS and r["sequence"] == GRE
    assert gateway.calls[-1] == (
        "seq_describe",
        {"source": EXAMPLES_PINNED, "file": "write_gre.py", "func": "main"},
    )
    await call(client, "get_sequence_params", source="mrseq", name="epi2d_se.py", pinned=MRSEQ_PINNED)
    assert gateway.calls[-1] == (
        "seq_describe",
        {"source": MRSEQ_PINNED, "file": "epi2d_se.py", "func": "main"},
    )
    await call(client, "get_sequence_params", sha256=PY, name="mine.py")
    assert gateway.calls[-1] == ("seq_describe", {"source": {"type": "cas", "path": PY}, "func": "seq_mine"})
    r = await call(client, "get_sequence_params", sha256=SEQ, name="my.seq")
    assert r["params"] == [] and r["doc"] is None


async def test_doc_format_goes_to_the_gateway(client, gateway):
    args = {"source": "pypulseq_examples", "name": "write_gre.py", "func": "main"}
    r = await call(client, "get_sequence_params", **args, doc_format="markdown")
    assert (r["doc"], r["summary"]) == ("#### Create a GRE.", "Create a GRE.")
    assert gateway.calls[-1] == (
        "seq_describe",
        {"source": EXAMPLES_PINNED, "file": "write_gre.py", "func": "main", "doc_format": "markdown"},
    )


async def test_sequence_code(client, gateway):
    r = await call(client, "get_sequence_code", source="pypulseq_examples", name="write_gre.py")
    assert r == {"name": "write_gre.py", "type": "py", "text": "def main(): ..."}
    assert gateway.calls[-1] == ("seq_get_code", {"source": EXAMPLES_PINNED, "file": "write_gre.py"})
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
    assert r["key"] == client.key and r["state"]["sequence"] == GRE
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
