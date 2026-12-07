"""Measurements: run a scanner configuration through the gateway's `measure` pipeline
(a fake here), with a session (start and end written to its state) and without."""

import asyncio

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp_types import ResourceLink

from anyfield import scanner
from anyfield.calllog import CallLog, MemoryKV
from anyfield.feedback import new_entry
from anyfield.measurements import files_of
from anyfield.models import Scanner, State
from anyfield.server import build
from anyfield.store import MemoryStore
from anyfield.views import AppliedProtocol, MeasurementList, MeasurementResult

SEQ_HASH = "a" * 64
SEQUENCE = {"sha256": SEQ_HASH, "type": "py", "name": "gre.py", "func": "seq_gre", "params": {}}
GW = "https://gw.test/files"


def file(name, mime="application/octet-stream"):
    h = (name.encode().hex() * 64)[:64]
    return {"sha256": h, "url": f"{GW}/{h}", "file_name": name, "mime": mime}


def output(mode):
    out = {"mode": mode, "warnings": ["w1"], "seq": file("gre.seq"), "protocol": file("prot_gre.py")}
    if mode == "simulate":
        out |= {
            "phantom": file("phantom.zip"),
            "signal": file("signal.npy"),
            "reco": {
                "npy": file("reco-nufft.npy"),
                "magnitude": file("reco-nufft-magnitude.nii.gz", "application/x-nifti"),
                "phase": file("reco-nufft-phase.nii.gz", "application/x-nifti"),
            },
        }
    return out


class FakeMeasure:
    """The gateway's `measure`: a simulation waits for `release`; `fail` makes it fail."""

    def __init__(self):
        self.calls = []
        self.release = asyncio.Event()
        self.fail = None

    async def __call__(self, tool, args):
        assert tool == "measure"
        self.calls.append(args)
        if args["mode"] == "simulate":
            await self.release.wait()
        if self.fail:
            raise ToolError(f"MRX gateway, measure: {self.fail}")
        return output(args["mode"])


@pytest.fixture
def gateway():
    return FakeMeasure()


@pytest.fixture
def log_kv():
    return MemoryKV()


@pytest.fixture
async def c(as_user, gateway, log_kv):
    as_user("alice")
    mcp = build(MemoryStore(), "https://anyfield.test", measure_call=gateway, call_log=CallLog(log_kv))
    async with Client(mcp) as client:
        client.key = (await call(client, "create_project"))["key"]
        await call(client, "patch_state", session_key=client.key, patch={"sequence": SEQUENCE})
        yield client


async def call(c, tool, /, meta=None, **args):
    return (await c.call_tool(tool, args, meta=meta)).structured_content


async def state(c):
    return (await call(c, "get_state", session_key=c.key))["state"]


async def settle(gateway):
    gateway.release.set()
    for _ in range(5):
        await asyncio.sleep(0)


def test_default_scanner_configs():
    s = State().scanner
    assert s.config.name == "Simulation" and s.config.mode == "simulate"
    assert set(s.configs) == {"Dry-Run", "Simulation"}
    assert scanner.selected(s) == "Simulation"
    # An unsaved change of it: not the chosen entry any more
    changed = Scanner.model_validate(
        {"config": {"name": "Simulation", "mode": "dry_run"}, "configs": s.model_dump()["configs"]}
    )
    assert scanner.selected(changed) is None


async def test_simulation_start_poll_end(c, gateway):
    head = (await call(c, "get_state", session_key=c.key))["head"]
    r = await call(c, "run_measurement", session_key=c.key, name="t1")
    MeasurementResult.model_validate(r)
    m = r["measurement"]
    assert m["status"] == "running" and m["mode"] == "simulate" and m["config"] == "Simulation"
    assert m["node"] == head and m["ended_at"] is None
    # The pipeline's arguments: the session's choices
    args = gateway.calls[0]
    assert args["mode"] == "simulate" and args["name"] == "t1"
    assert args["sequence"] == {"sha256": SEQ_HASH, "func": "seq_gre"}
    assert args["phantom"] == {"collection": "endres-brainweb-001", "file_name": "subj04-3T-1mm.json"}
    assert args["matrix"] == [128, 128, 1] and args["fov"]["size_mm"] == [200.0, 200.0, 100.0]
    assert args["anyfield"]["sequence"]["func"] == "seq_gre" and "measurements" not in args["anyfield"]

    # Start: one write
    s = await call(c, "get_state", session_key=c.key)
    assert [x["status"] for x in s["state"]["measurements"]] == ["running"]
    rev = s["rev"]

    # Polling while it runs writes nothing
    polled = await call(c, "get_measurement", measurement_id=m["id"])
    assert polled["measurement"]["status"] == "running" and polled["rev"] is None
    assert (await call(c, "get_state", session_key=c.key))["rev"] == rev

    # The end: the poll that sees it writes it
    await settle(gateway)
    raw = await c.call_tool("get_measurement", {"measurement_id": m["id"]})
    done = raw.structured_content["measurement"]
    assert done["status"] == "done" and done["ended_at"] >= done["started_at"]
    assert raw.structured_content["rev"] == rev + 1
    assert set(done["files"]) == {
        "seq",
        "protocol",
        "phantom",
        "signal",
        "reco_npy",
        "reco_magnitude",
        "reco_phase",
    }
    assert done["warnings"] == ["w1"]
    links = [b for b in raw.content if isinstance(b, ResourceLink)]
    assert len(links) == 7 and {str(link.uri) for link in links} == {f["url"] for f in done["files"].values()}

    s = await call(c, "get_state", session_key=c.key)
    assert s["rev"] == rev + 1 and s["state"]["measurements"][0]["status"] == "done"
    # Another poll does not write again
    await call(c, "get_measurement", measurement_id=m["id"])
    assert (await call(c, "get_state", session_key=c.key))["rev"] == rev + 1

    # Each write is its own node of the history (not merged): start, end
    history = await call(c, "get_history", session_key=c.key)
    assert [st["change"] for st in history["states"][:2]] == [["measurements"], ["measurements"]]
    assert history["states"][2]["hash"] == head


async def test_list_measurements_polls_and_writes_the_end(c, gateway):
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    await settle(gateway)
    listed = await call(c, "list_measurements", session_key=c.key)
    MeasurementList.model_validate(listed)
    assert [x["id"] for x in listed["measurements"]] == [m["id"]]
    assert listed["measurements"][0]["status"] == "done" and listed["rev"] is not None
    assert (await state(c))["measurements"][0]["status"] == "done"


async def test_undo_before_the_end_writes_nothing(c, gateway):
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    undone = await call(c, "undo", session_key=c.key)
    assert undone["state"]["measurements"] == []
    await settle(gateway)
    r = await call(c, "get_measurement", measurement_id=m["id"])
    assert r["measurement"]["status"] == "done" and r["rev"] is None
    s = await call(c, "get_state", session_key=c.key)
    assert s["rev"] == undone["rev"] and s["state"]["measurements"] == []
    # Redo to its start: the next poll writes the end there
    await call(c, "redo", session_key=c.key)
    r = await call(c, "get_measurement", measurement_id=m["id"])
    assert r["rev"] is not None and (await state(c))["measurements"][0]["status"] == "done"


async def test_dry_run_is_one_write(c, gateway):
    rev = (await call(c, "get_state", session_key=c.key))["rev"]
    raw = await c.call_tool("run_measurement", {"session_key": c.key, "config": "Dry-Run"})
    m = raw.structured_content["measurement"]
    assert m["status"] == "done" and m["mode"] == "dry_run" and m["config"] == "Dry-Run"
    assert set(m["files"]) == {"seq", "protocol"}
    assert "phantom" not in gateway.calls[0]
    assert len([b for b in raw.content if isinstance(b, ResourceLink)]) == 2
    s = await call(c, "get_state", session_key=c.key)
    assert s["rev"] == rev + 1 and s["state"]["measurements"][0]["status"] == "done"


async def test_failed_measurement(c, gateway):
    gateway.fail = "rapisim: out of memory"
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    await settle(gateway)
    r = await call(c, "get_measurement", measurement_id=m["id"])
    assert r["measurement"]["status"] == "failed" and "out of memory" in r["measurement"]["error"]
    assert (await state(c))["measurements"][0]["status"] == "failed"

    # A dry run that fails is one write too, already failed
    r = await call(c, "run_measurement", session_key=c.key, config="Dry-Run")
    assert r["measurement"]["status"] == "failed"


async def test_cancel(c, gateway):
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    r = await call(c, "cancel_measurement", measurement_id=m["id"])
    assert r["measurement"]["status"] == "cancelled" and r["rev"] is not None
    assert (await state(c))["measurements"][0]["status"] == "cancelled"
    # Stays cancelled
    assert (await call(c, "get_measurement", measurement_id=m["id"]))["measurement"]["status"] == "cancelled"


async def test_modes_that_cannot_run(c, gateway):
    for mode, match in [("mrzero", "planned"), ("seq_check", "planned"), ("measure", "not yet supported")]:
        await call(
            c, "patch_state", session_key=c.key, patch={"scanner": {"config": {"name": "X", "mode": mode}}}
        )
        with pytest.raises(ToolError, match=match):
            await c.call_tool("run_measurement", {"session_key": c.key})
    with pytest.raises(ToolError, match="No configuration"):
        await c.call_tool("run_measurement", {"session_key": c.key, "config": "Nope"})
    assert gateway.calls == [] and (await state(c))["measurements"] == []


async def test_needs_a_sequence(c):
    await call(c, "patch_state", session_key=c.key, patch={"sequence": None})
    with pytest.raises(ToolError, match="No sequence"):
        await c.call_tool("run_measurement", {"session_key": c.key})


async def test_without_a_session(c, gateway):
    meta = {"anyfield/instance": "tab1", "anyfield/client": "anyfield-measure"}
    raw = await c.call_tool(
        "run_measurement",
        {"state": {"sequence": SEQUENCE, "scanner": {"config": {"name": "Dry-Run", "mode": "dry_run"}}}},
        meta=meta,
    )
    m = raw.structured_content["measurement"]
    assert m["status"] == "done" and m["node"] is None and raw.structured_content["rev"] is None
    assert any(isinstance(b, ResourceLink) for b in raw.content)

    sim = (await call(c, "run_measurement", meta=meta, state={"sequence": SEQUENCE}))["measurement"]
    await settle(gateway)
    listed = await call(c, "list_measurements", meta=meta)
    assert [x["id"] for x in listed["measurements"]] == [sim["id"], m["id"]]
    assert listed["measurements"][0]["status"] == "done"
    # Another instance sees none of them; the session is untouched
    assert (await call(c, "list_measurements", meta={"anyfield/instance": "tab2"}))["measurements"] == []
    assert (await state(c))["measurements"] == []
    with pytest.raises(ToolError, match="leave out `state`"):
        await c.call_tool("run_measurement", {"session_key": c.key, "state": {}})
    with pytest.raises(ToolError, match="Unknown measurement"):
        await c.call_tool("get_measurement", {"measurement_id": "m_nope"})


async def test_the_token_is_masked_in_the_log(c, gateway, log_kv):
    secret = "tok-very-secret"
    cfg = {"mode": "measure", "scanner": "s1", "token": secret}
    await call(
        c,
        "patch_state",
        session_key=c.key,
        patch={"scanner": {"config": {"name": "Scanner", **cfg}, "configs": {"Scanner": cfg}}},
    )
    st = await state(c)
    assert st["scanner"]["config"]["token"] == secret and scanner.selected(
        Scanner.model_validate(st["scanner"])
    )
    with pytest.raises(ToolError):
        await c.call_tool("run_measurement", {"session_key": c.key, "state": {"scanner": {"config": cfg}}})
    entries = (await call(c, "get_session_log", session_key=c.key))["entries"]
    assert entries and secret not in str(entries) and scanner.MASK in str(entries)
    assert secret not in str(log_kv.data)
    # Feedback snapshots and contexts are masked too
    assert secret not in str(new_entry("x", None, {}, "a", context=st, snapshot={"state": st}))


def test_protocol_state_has_no_token():
    st = State.model_validate(
        {"sequence": SEQUENCE, "scanner": {"config": {"name": "S", "mode": "measure", "token": "t0k"}}}
    )
    assert "t0k" not in str(scanner.measure_args(st, "dry_run"))


def test_files_of_skips_what_is_no_file():
    assert files_of({"seq": file("a.seq"), "signal": None, "reco": {"npy": "x"}}).keys() == {"seq"}
    assert files_of("text") == {}


async def test_apply_the_protocol_of_a_measurement(c, gateway):
    patch = {"matrix": [64, 64, 1], "tissues": ["GM"]}
    await call(c, "patch_state", session_key=c.key, patch=patch)
    m = (await call(c, "run_measurement", session_key=c.key, config="Dry-Run"))["measurement"]
    # Changed afterwards: another matrix, no sequence, another active configuration
    await call(
        c,
        "patch_state",
        session_key=c.key,
        patch={"matrix": [32, 32, 1], "sequence": None, "scanner": {"config": {"name": "Simulation"}}},
    )
    before = await call(c, "get_state", session_key=c.key)
    r = await call(c, "apply_measurement_protocol", session_key=c.key, measurement_id=m["id"])
    AppliedProtocol.model_validate(r)
    st = r["session"]["state"]
    assert st["matrix"] == [64, 64, 1] and st["tissues"] == ["GM"]
    assert st["sequence"] == SEQUENCE
    # The configuration it ran with (a saved one, not the active), named after the sequence
    assert st["scanner"]["config"] == {"name": "Dry-Run@seq_gre", "mode": "dry_run"}
    assert set(st["scanner"]["configs"]) == {"Dry-Run", "Simulation"}
    assert [x["id"] for x in st["measurements"]] == [m["id"]]
    # A new change after the current state, not a jump back
    assert r["session"]["rev"] > before["rev"]
    history = await call(c, "get_history", session_key=c.key)
    assert history["states"][1]["hash"] == before["head"]
    # Again: the name keeps only its configuration part
    await call(c, "patch_state", session_key=c.key, patch={"sequence": None})
    r = await call(c, "apply_measurement_protocol", session_key=c.key, measurement_id=m["id"])
    assert r["session"]["state"]["scanner"]["config"]["name"] == "Dry-Run@seq_gre"


async def test_apply_the_protocol_without_a_session(c, gateway):
    meta = {"anyfield/instance": "tab1"}
    cfg = {"name": "Scanner", "mode": "measure", "scanner": "s1", "token": "secret"}
    state = {"sequence": SEQUENCE, "matrix": [32, 32, 1], "scanner": {"config": cfg}}
    with pytest.raises(ToolError):  # measure cannot run yet: use a dry run with the record
        await c.call_tool("run_measurement", {"state": state}, meta=meta)
    state["scanner"] = {"config": {"name": "Dry-Run", "mode": "dry_run"}}
    m = (await call(c, "run_measurement", meta=meta, state=state))["measurement"]
    r = await call(c, "apply_measurement_protocol", measurement_id=m["id"])
    AppliedProtocol.model_validate(r)
    assert r["session"] is None
    assert r["protocol"]["matrix"] == [32, 32, 1] and r["protocol"]["sequence"]["sha256"] == SEQ_HASH
    assert r["protocol"]["config"] == {"name": "Dry-Run@seq_gre", "mode": "dry_run"}


def test_the_protocol_without_a_session_has_no_token():
    from anyfield.measurements import protocol_of, ran_with, without_secrets
    from anyfield.models import Measurement

    st = State.model_validate(
        {"sequence": SEQUENCE, "scanner": {"config": {"name": "S", "mode": "measure", "token": "t0k"}}}
    )
    m = Measurement(id="m_x", mode="measure", config="S", status="done", started_at=0)
    p = protocol_of(st, m, without_secrets(ran_with(st, "measure", "S")))
    assert p["config"] == {"name": "S@seq_gre", "mode": "measure", "scanner": "", "token": ""}
    # With a session (from its node) the token stays: it is the user's own state
    assert protocol_of(st, m)["config"]["token"] == "t0k"


async def test_open_scanner_tools(c):
    s = await call(c, "open_scanner", session_key=c.key)
    assert s["key"] == c.key
    assert (await call(c, "open_scanner_config", session_key=c.key))["key"] == c.key
    local = await call(c, "open_scanner", state={"matrix": [16, 16, 1]})
    assert local["key"] is None and local["state"]["matrix"] == [16, 16, 1]
    with pytest.raises(ToolError, match="leave out `state`"):
        await c.call_tool("open_scanner", {"session_key": c.key, "state": {}})
