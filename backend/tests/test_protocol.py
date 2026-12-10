"""Protocol scripts (protocol.py) and the tool export_protocol, from what the gateway's
sequence tools answer (a fake here)."""

import ast
import json

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from anyfield import protocol
from anyfield.models import CasSequence, SeqSource, SourceSequence
from anyfield.sequences import SequenceCatalog
from anyfield.server import build
from anyfield.store import MemoryStore

SHA = "a" * 64
TINY = '''# -*- coding: utf-8 -*-
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pypulseq==1.5.0.post1"]
# ///
"""A tiny sequence."""
import numpy as np
import pypulseq as pp


def seq_tiny(n_adc: int = 64, flip_angle_deg: float = 10.0, label: str = "tiny", shape=np.ones(3)):
    seq = pp.Sequence()
    seq.set_definition("name", label)
    return seq


if __name__ == "__main__":
    seq_tiny().write("tiny.seq")
'''
DESCRIBED = {
    "params": [
        {"name": "n_adc", "type": "int", "default": 64},
        {"name": "flip_angle_deg", "type": "float", "default": 10.0},
        {"name": "label", "type": "str", "default": "tiny"},
        {"name": "shape", "type": "unknown", "default": "np.ones(3)"},
    ],
    "python": "3.12",
    "dependencies": ["numpy", "pypulseq==1.5.0.post1"],
}
CONTEXT = {
    "phantom": {"collection": "c", "file_name": "p.json"},
    "matrix": [64, 64, 1],
    "note": "it's '''x'''",
}


def anyfield_json(script: str) -> dict:
    """The `_anyfield_json` block, read as anyfield v3 reads it (`extract_anyfield_json`)."""
    block = script.split(protocol.META_BEGIN, 1)[1].split(protocol.META_END, 1)[0]
    for node in ast.parse(block).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "_anyfield_json":
            return json.loads(node.value.value)
    raise AssertionError("no _anyfield_json")


def cas_file(text=TINY, name="tiny_seq.py", **code):
    seq = CasSequence(sha256=SHA, type="py" if name.endswith(".py") else "ipynb", name=name, func="seq_tiny")
    return protocol.seq_file(seq, {"text": text, **code})


def test_a_cas_file():
    prot = protocol.export(cas_file(), "seq_tiny", DESCRIBED, {"n_adc": 32, "label": "e2e"}, CONTEXT)
    script = prot.text
    assert (prot.name, prot.file_name, prot.warnings) == ("prot_tiny", "prot_tiny.py", [])
    # The v3 layers, in order
    assert script.startswith('# /// script\n# requires-python = ">=3.12"\n')
    order = ["# /// script", "# --- Notebook setup", protocol.META_BEGIN, "import pypulseq as pp"]
    order += ["# --- inline defined sequence", "def seq_tiny(", "_anyfield_base_callable = seq_tiny"]
    order += ["def prot_tiny(", 'if __name__ == "__main__":']
    positions = [script.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert '"pypulseq==1.5.0.post1",' in script
    # The chosen values, the others' defaults; `shape` (no plain default) keeps the function's
    assert "def prot_tiny(\n    n_adc=32,\n    flip_angle_deg=10.0,\n    label='e2e',\n):" in script
    # One PEP 723 block, the file's own header and demo gone
    assert script.count("# /// script") == 1 and script.count('if __name__ == "__main__":') == 1
    assert "-*- coding" not in script and 'seq_tiny().write("tiny.seq")' not in script
    # The shell's imports are not repeated
    assert script.count("import numpy as np") == 1
    assert (
        anyfield_json(script)
        == prot.metadata
        == {
            "kind": "protocol",
            "prot_func": "prot_tiny",
            "seq_definition": "inline",
            "seq_func": "tiny_seq:seq_tiny",
            "seq_origin": f"cas:{SHA}",
            "params": {"n_adc": 32, "label": "e2e"},
            **CONTEXT,
        }
    )
    assert '"matrix": [64, 64, 1]' in script
    compile(script, "prot_tiny.py", "exec")


def test_the_own_keys_win_over_the_context():
    prot = protocol.export(
        cas_file(), "seq_tiny", DESCRIBED, {}, {"prot_func": "x", "params": {"a": 1}, "fov": 1}
    )
    assert (prot.metadata["prot_func"], prot.metadata["params"], prot.metadata["fov"]) == ("prot_tiny", {}, 1)


def test_names_and_bad_parameters():
    assert protocol.export(cas_file(), "seq_tiny", DESCRIBED, {}, name="My Scan 2").name == "prot_my_scan_2"
    with pytest.raises(protocol.ProtocolError, match="no letters or digits"):
        protocol.export(cas_file(), "seq_tiny", DESCRIBED, {}, name="--")
    with pytest.raises(protocol.ProtocolError, match="has no parameter 'nope'"):
        protocol.export(cas_file(), "seq_tiny", DESCRIBED, {"nope": 1})


def test_a_folder_source():
    pinned = SeqSource(type="folder", path="https://github.com/o/r/tree/" + "1" * 40 + "/anyseq")
    seq = SourceSequence(source="anyseq", pinned=pinned, type="py", name="tiny_seq.py", func="seq_tiny")
    prot = protocol.export(protocol.seq_file(seq, {"text": TINY}), "seq_tiny", DESCRIBED, {})
    meta = prot.metadata
    assert meta["seq_source"] == "anyseq"
    assert meta["seq_origin"] == "https://github.com/o/r/blob/" + "1" * 40 + "/anyseq/tiny_seq.py"


def test_a_module_source_imports_its_package():
    pinned = SeqSource(type="module", path="mrseq.sequences", dependencies=["mrseq==0.1.0"])
    seq = SourceSequence(source="mrseq", pinned=pinned, type="module", name="gre_2d.py", func="main")
    described = {
        "params": [{"name": "fov", "type": "float", "default": 0.25}],
        "dependencies": ["mrseq==0.1.0"],
    }
    prot = protocol.export(protocol.seq_file(seq, {"text": "def main(fov=0.25): ..."}), "main", described, {})
    assert "from mrseq.sequences.gre_2d import main\n\n_anyfield_base_callable = main" in prot.text
    assert prot.name == "prot_gre_2d" and '"mrseq==0.1.0",' in prot.text
    assert (prot.metadata["seq_definition"], prot.metadata["seq_func"]) == (
        "package",
        "mrseq.sequences.gre_2d:main",
    )
    compile(prot.text, "prot.py", "exec")


def notebook(*cells):
    return json.dumps(
        {
            "cells": [
                {"cell_type": "code", "source": src, "metadata": {"tags": tags} if tags else {}}
                for src, tags in cells
            ]
        }
    )


def test_a_whole_notebook_reads_its_parameters_after_its_parameters_cell():
    text = notebook(("%matplotlib inline", None), ("n_adc = 64", ["parameters"]), ("seq = make(n_adc)", None))
    script = "n_adc = 64\n\nseq = make(n_adc)"  # seq_get_code: the magic cell is gone
    described = {"params": [{"name": "n_adc", "type": "int", "default": 64}]}
    file = cas_file(text, "nb.ipynb", script=script)
    prot = protocol.export(file, protocol.NOTEBOOK_FUNC, described, {"n_adc": 8})
    assert prot.name == "prot_nb"
    assert "__mrx_params__ = {'n_adc': 8}" in prot.text
    assert "n_adc = 64\n\nglobals().update(__mrx_params__)\n\nseq = make(n_adc)" in prot.text
    assert "seq.write(out)" in prot.text
    compile(prot.text, "prot.py", "exec")


def test_a_notebook_function_keeps_only_the_definitions():
    script = "import numpy as np\nN = 3\n\ndef seq_tiny(n: int = 1):\n    return n\n\nplot(seq_tiny())"
    file = cas_file(notebook((script, None)), "nb.ipynb", script=script)
    prot = protocol.export(file, "seq_tiny", {"params": [{"name": "n", "type": "int", "default": 1}]}, {})
    assert "N = 3" in prot.text and "def seq_tiny(n: int = 1):" in prot.text
    assert "plot(seq_tiny())" not in prot.text


def test_future_imports_come_first_and_neighbour_imports_are_warned():
    code = (
        "from __future__ import annotations\nimport numpy as np\nfrom .helpers import h\nimport utils\n\n"
        "def seq_a(n: int = 1):\n    import numpy as np\n    return n\n"
    )
    file = cas_file(code, "a.py")
    prot = protocol.export(file, "seq_a", {"params": []}, {}, neighbours={"utils", "a"})
    compile(prot.text, "prot_a.py", "exec")  # a misplaced __future__ import is a SyntaxError
    assert prot.text.index("from __future__ import annotations") < prot.text.index("# --- Notebook setup")
    assert prot.warnings == [
        "the sequence imports .helpers from its source folder; the script needs that next to it to run",
        "the sequence imports utils from its source folder; the script needs that next to it to run",
    ]
    # the shell's numpy import is not repeated; the one inside the function stays
    assert prot.text.count("import numpy as np") == 2


class FakeSeqTools:
    def __init__(self):
        self.stored = {}

    async def __call__(self, tool, args):
        if tool == "seq_describe":
            return DESCRIBED
        if tool == "seq_get_code":
            return {"files": [{"file": "tiny_seq.py", "type": "py", "text": TINY}]}
        if tool == "seq_list_sequences":
            files = [{"file": "tiny_seq.py", "type": "py", "functions": ["seq_tiny"]}]
            return {"source": args["source"], "files": files}
        if tool == "files_info":
            return {"name": "tiny_seq.py"}
        assert tool == "files_upload", tool
        self.stored[args["name"]] = args["content"]
        return {"sha256": "c" * 64}


@pytest.fixture
async def c(as_user):
    as_user("alice")
    tools = FakeSeqTools()
    async with Client(
        build(MemoryStore(), "https://anyfield.test", sequences=SequenceCatalog(tools))
    ) as client:
        client.tools = tools
        client.key = (await client.call_tool("create_project", {})).structured_content["key"]
        yield client


async def test_export_the_sessions_sequence(c):
    sequence = {
        "sha256": SHA,
        "type": "py",
        "name": "tiny_seq.py",
        "func": "seq_tiny",
        "params": {"n_adc": 16},
    }
    patch = {"sequence": sequence, "scanner": {"config": {"name": "S", "mode": "measure", "token": "t0k"}}}
    await c.call_tool("patch_state", {"session_key": c.key, "patch": patch})
    r = (await c.call_tool("export_protocol", {"session_key": c.key})).structured_content
    assert (r["sha256"], r["file_name"], r["prot_func"]) == ("c" * 64, "prot_tiny.py", "prot_tiny")
    assert r["url"].endswith("/files/" + "c" * 64) and c.tools.stored["prot_tiny.py"] == r["script"]
    meta = anyfield_json(r["script"])
    assert meta["params"] == {"n_adc": 16} and meta["sequence"]["params"] == {"n_adc": 16}
    assert meta["scanner"]["config"]["token"] != "t0k" and "t0k" not in r["script"]
    assert "matrix" in meta and "measurements" not in meta
    # Other values, and another name
    r = (
        await c.call_tool(
            "export_protocol", {"session_key": c.key, "params": {"n_adc": 8}, "protocol_name": "fast"}
        )
    ).structured_content
    assert r["prot_func"] == "prot_fast" and "    n_adc=8,\n" in r["script"]


async def test_export_a_named_sequence_without_a_session(c):
    r = (
        await c.call_tool("export_protocol", {"sha256": SHA, "name": "tiny_seq.py", "func": "seq_tiny"})
    ).structured_content
    assert anyfield_json(r["script"])["sequence"]["sha256"] == SHA
    with pytest.raises(ToolError, match="Name a sequence"):
        await c.call_tool("export_protocol", {})
    with pytest.raises(ToolError, match="has no sequence"):
        await c.call_tool("export_protocol", {"session_key": c.key})
    with pytest.raises(ToolError, match="has no parameter 'nope'"):
        await c.call_tool(
            "export_protocol",
            {"sha256": SHA, "name": "tiny_seq.py", "func": "seq_tiny", "params": {"nope": 1}},
        )
