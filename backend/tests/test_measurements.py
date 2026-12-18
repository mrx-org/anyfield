"""Measurements: run a scanner configuration through the gateway's `measure` pipeline
(a fake here), with a session (start and end written to its state) and without."""

import asyncio

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp_types import ResourceLink

from anyfield import measurements, scanner
from anyfield.calllog import CallLog, MemoryKV
from anyfield.feedback import new_entry
from anyfield.measurements import files_of
from anyfield.models import Scanner, State
from anyfield.sequences import SequenceCatalog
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
    out = {"mode": mode, "warnings": ["w1"], "seq": file("gre.seq")}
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
    """The gateway's `measure`: reports its steps as progress (as the gateway does); a
    simulation waits for `release` while it simulates; `fail` makes it fail. Mode
    measure queues a scan job; `measure_result` answers `job_result` (or raises
    `job_error`), `scan_cancel` is recorded."""

    def __init__(self):
        self.calls = []
        self.job_calls = []
        self.release = asyncio.Event()
        self.fail = None
        self.job_result = {
            "status": "queued",
            "job": {"id": "job1", "status": "queued", "message": "2 ahead"},
        }
        self.job_error = None

    async def __call__(self, tool, args, progress=None):
        if tool in ("measure_result", "scan_cancel"):
            self.job_calls.append((tool, args))
            if self.job_error:
                raise ToolError(f"MRX gateway, {tool}: {self.job_error}")
            return self.job_result if tool == "measure_result" else {"cancelled": True}
        assert tool == "measure"
        self.calls.append(args)
        if progress is not None:
            await progress(0, 3, "building the sequence")
        if args["mode"] == "simulate":
            if progress is not None:
                await progress(1, 3, "simulating and extracting the trajectory")
            await self.release.wait()
            if progress is not None:
                await progress(2, 3, "reconstructing")
        if self.fail:
            raise ToolError(f"MRX gateway, measure: {self.fail}")
        out = output(args["mode"])
        if args["mode"] == "measure":
            out["job"] = {"id": "job1", "status": "queued", "message": "queued"}
        return out


GRE_PY = "import pypulseq as pp\n\n\ndef seq_gre(n: int = 64):\n    return pp.Sequence()\n"


class FakeSeqTools:
    """The gateway's sequence tools a measurement's protocol script needs; the scripts
    it stores are in `stored`. Storing waits for `hold` if it is set."""

    def __init__(self):
        self.stored = {}
        self.hold = None

    async def __call__(self, tool, args):
        if tool == "seq_describe":
            return {
                "params": [{"name": "n", "type": "int", "default": 64}],
                "python": "3.12",
                "dependencies": ["numpy", "pypulseq==1.5.0"],
            }
        if tool == "seq_get_code":
            return {"files": [{"file": "gre.py", "type": "py", "text": GRE_PY}]}
        if tool == "seq_build":
            defs = {"FOV": [0.22, 0.22, 0.005], "ReconMatrix": [64, 64, 1]}
            return {"sha256": "b" * 64, "definitions": defs}
        assert tool == "files_upload", tool
        if self.hold is not None:
            await self.hold.wait()
        self.stored[args["name"]] = args["content"]
        return {"sha256": "c" * 64}


@pytest.fixture
def gateway():
    return FakeMeasure()


@pytest.fixture
def seq_tools():
    return FakeSeqTools()


@pytest.fixture(autouse=True)
def no_throttle(monkeypatch):
    """Scan jobs are polled on every call (test_scan_job_polls_are_throttled: not)."""
    monkeypatch.setattr(measurements, "POLL_S", 0)


@pytest.fixture
def log_kv():
    return MemoryKV()


@pytest.fixture
async def c(as_user, gateway, seq_tools, log_kv):
    as_user("alice")
    measure_kv = MemoryKV()
    mcp = build(
        MemoryStore(),
        "https://anyfield.test",
        measure_call=gateway,
        measure_kv=measure_kv,
        call_log=CallLog(log_kv),
        sequences=SequenceCatalog(seq_tools),
    )
    async with Client(mcp) as client:
        client.measure_kv = measure_kv
        client.key = (await call(client, "create_project"))["key"]
        await call(client, "patch_state", session_key=client.key, patch={"sequence": SEQUENCE})
        yield client


async def call(c, tool, /, meta=None, **args):
    return (await c.call_tool(tool, args, meta=meta)).structured_content


async def state(c):
    return (await call(c, "get_state", session_key=c.key))["state"]


async def run_jobs():
    """Let the jobs (asyncio tasks here) go as far as they can."""
    for _ in range(50):
        await asyncio.sleep(0)


async def settle(gateway):
    if gateway is not None:
        gateway.release.set()
    await run_jobs()


async def ended(c, gateway, mid):
    """The measurement once its job is done (polled)."""
    await settle(gateway)
    return (await call(c, "get_measurement", measurement_id=mid))["measurement"]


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


async def test_poll_tools_are_idempotent_not_read_only(c):
    # Their poll writes a measurement's end into the session's state
    tools = {t.name: t for t in await c.list_tools()}
    for name in ("get_measurement", "list_measurements"):
        a = tools[name].annotations
        assert a is not None and a.readOnlyHint is None and a.idempotentHint is True
        assert not a.destructiveHint


FOV = {"center_mm": [1.0, 2.0, 3.0], "rotation_deg": [0.0, 0.0, 0.0], "size_mm": [200.0, 200.0, 100.0]}


async def test_measurement_gets_the_geometry(as_user, gateway):
    """The job completes the pipeline's arguments: the user's FoV as a box (relative:
    the sequence's own FoV from its definitions, scaled and shifted), the transform
    the sequence is loaded with, the Field of Crop and the simulation grid."""
    as_user("alice")
    tools = FakeSeqTools()
    mcp = build(
        MemoryStore(), "https://anyfield.test", measure_call=gateway, sequences=SequenceCatalog(tools)
    )
    async with Client(mcp) as client:
        key = (await call(client, "create_project"))["key"]
        fov = {
            "mode": "relative",
            "transform": {"position_mm": [1, 2, 3], "rotation_deg": [0, 0, 0], "scale": 2},
        }
        config = {"name": "Simulation", "mode": "simulate", "grid": {"mode": "sequence"}}
        await call(client, "patch_state", session_key=key, patch={"sequence": SEQUENCE, "fov": fov})
        await call(client, "patch_state", session_key=key, patch={"scanner": {"config": config}})
        r = await call(client, "run_measurement", session_key=key)
        done = await ended(client, gateway, r["measurement"]["id"])
    args = gateway.calls[0]
    assert args["fov"] == {"center_mm": [1, 2, 3], "rotation_deg": [0, 0, 0], "size_mm": [440, 440, 10]}
    assert args["transform"] == {"position": [0.001, 0.002, 0.003], "rotation": [1, 0, 0, 0], "scale": 2}
    assert args["crop"] == {"foe_fraction": 0.95}
    # The sequence's voxel (definitions: 220 mm / 64, slice 5 mm), scaled with the FoV
    assert args["grid"]["voxel_mm"] == pytest.approx([2 * 220 / 64, 2 * 220 / 64, 10])
    assert any("ignores the Field of Crop" in w for w in done["warnings"])


async def test_an_absolute_box_scaling_per_axis_is_its_geometric_mean(as_user, gateway):
    as_user("alice")
    mcp = build(
        MemoryStore(),
        "https://anyfield.test",
        measure_call=gateway,
        sequences=SequenceCatalog(FakeSeqTools()),
    )
    async with Client(mcp) as client:
        key = (await call(client, "create_project"))["key"]
        box = {"center_mm": [0, 0, 0], "rotation_deg": [0, 0, 90], "size_mm": [440, 220, 5]}
        await call(
            client,
            "patch_state",
            session_key=key,
            patch={"sequence": SEQUENCE, "fov": {"mode": "absolute", "box": box, "transform": None}},
        )
        r = await call(client, "run_measurement", session_key=key)
        done = await ended(client, gateway, r["measurement"]["id"])
    args = gateway.calls[0]
    assert args["transform"]["scale"] == pytest.approx(2 ** (1 / 3))
    assert args["transform"]["rotation"] == pytest.approx([2**-0.5, 0, 0, 2**-0.5])
    assert args["fov"] == box
    assert any("geometric mean" in w for w in done["warnings"])
    assert any("ignores the FoV's rotation" in w for w in done["warnings"])


async def test_simulation_start_poll_end(c, gateway):
    head = (await call(c, "get_state", session_key=c.key))["head"]
    r = await call(c, "run_measurement", session_key=c.key)
    MeasurementResult.model_validate(r)
    m = r["measurement"]
    assert m["status"] == "running" and m["mode"] == "simulate" and m["config"] == "Simulation"
    assert m["node"] == head and m["ended_at"] is None and m["pending"] == ["protocol"]
    # It answers without a gateway call: the job makes them
    assert r["progress"] == {"status": "preparing", "message": None}
    (entry,) = (await call(c, "get_session_log", session_key=c.key, tool="run_measurement"))["entries"]
    assert not entry.get("gateway")
    await run_jobs()
    # The pipeline's arguments: the session's choices
    args = gateway.calls[0]
    assert args["mode"] == "simulate" and "name" not in args and "anyfield" not in args
    assert args["sequence"] == {"source": {"type": "cas", "path": SEQ_HASH}, "func": "seq_gre"}
    assert args["phantom"] == {"collection": "endres-brainweb-002", "file_name": "subj04-3T-1mm.json"}
    assert args["matrix"] == [128, 128, 1] and args["fov"]["size_mm"] == [220.0, 220.0, 5.0]

    # Start: one write
    s = await call(c, "get_state", session_key=c.key)
    assert [x["status"] for x in s["state"]["measurements"]] == ["running"]
    rev = s["rev"]

    # Polling while it runs writes nothing; it tells the job's stage
    polled = await call(c, "get_measurement", measurement_id=m["id"])
    assert polled["measurement"]["status"] == "running" and polled["rev"] is None
    assert polled["progress"] == {
        "status": "simulating",
        "message": "simulating and extracting the trajectory",
    }
    listed = await call(c, "list_measurements", session_key=c.key)
    assert listed["progress"][m["id"]]["status"] == "simulating"
    assert (await call(c, "get_state", session_key=c.key))["rev"] == rev

    # The end: the poll that sees it writes it
    await settle(gateway)
    raw = await c.call_tool("get_measurement", {"measurement_id": m["id"]})
    done = raw.structured_content["measurement"]
    assert done["status"] == "done" and done["ended_at"] >= done["started_at"] and done["pending"] == []
    assert raw.structured_content["rev"] == rev + 1 and raw.structured_content["progress"] is None
    assert set(done["files"]) == {
        "seq",
        "protocol",
        "phantom",
        "signal",
        "reco_npy",
        "reco_magnitude",
        "reco_phase",
    }
    assert done["warnings"][-1] == "w1"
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
    assert listed["progress"] == {}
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


async def test_dry_run_is_a_job_too(c, gateway):
    rev = (await call(c, "get_state", session_key=c.key))["rev"]
    m = (await call(c, "run_measurement", session_key=c.key, config="Dry-Run"))["measurement"]
    assert m["status"] == "running" and m["mode"] == "dry_run" and m["config"] == "Dry-Run"
    await run_jobs()
    raw = await c.call_tool("get_measurement", {"measurement_id": m["id"]})
    m = raw.structured_content["measurement"]
    assert m["status"] == "done" and set(m["files"]) == {"seq", "protocol"} and m["pending"] == []
    assert "phantom" not in gateway.calls[0]
    assert len([b for b in raw.content if isinstance(b, ResourceLink)]) == 2
    s = await call(c, "get_state", session_key=c.key)
    assert s["rev"] == rev + 2 and s["state"]["measurements"][0]["status"] == "done"


async def test_the_protocol_script_may_come_after_the_end(c, gateway, seq_tools):
    """The results show as soon as they are there; the protocol script is pending
    until it is stored, then written in a write of its own."""
    seq_tools.hold = asyncio.Event()
    m = (await call(c, "run_measurement", session_key=c.key, config="Dry-Run"))["measurement"]
    done = await ended(c, gateway, m["id"])
    assert done["status"] == "done" and done["pending"] == ["protocol"] and set(done["files"]) == {"seq"}
    st = await call(c, "get_state", session_key=c.key)
    assert st["state"]["measurements"][0]["pending"] == ["protocol"]
    rev = st["rev"]
    # Polled while pending: nothing written
    listed = await call(c, "list_measurements", session_key=c.key)
    assert listed["rev"] is None and listed["progress"] == {}
    seq_tools.hold.set()
    await run_jobs()
    listed = await call(c, "list_measurements", session_key=c.key)
    assert listed["rev"] == rev + 1
    got = (await state(c))["measurements"][0]
    assert got["pending"] == [] and set(got["files"]) == {"seq", "protocol"} and got["status"] == "done"
    # Then nothing more
    assert (await call(c, "list_measurements", session_key=c.key))["rev"] is None


async def test_a_job_that_dies_fails(c, gateway):
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    await run_jobs()
    (job,) = [t for t in asyncio.all_tasks() if t.get_coro().__qualname__ == "TaskRunner._run"]
    job.cancel()
    await run_jobs()
    r = (await call(c, "get_measurement", measurement_id=m["id"]))["measurement"]
    assert r["status"] == "failed" and r["error"] == "Cancelled." and r["pending"] == []
    assert any(w.startswith("No protocol script") for w in r["warnings"]) or "protocol" in r["files"]


def test_stages_of_the_gateway_progress():
    from anyfield.runner import stage_of

    assert stage_of("building the sequence") == "building"
    assert stage_of("simulating and extracting the trajectory") == "simulating"
    assert stage_of("Reconstructing") == "reconstructing"
    assert stage_of("submitting the sequence to the scanner") == "submitting"
    assert stage_of("something else") is None and stage_of(None) is None


async def test_failed_measurement(c, gateway):
    gateway.fail = "rapisim: out of memory"
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    await settle(gateway)
    r = await call(c, "get_measurement", measurement_id=m["id"])
    assert r["measurement"]["status"] == "failed" and "out of memory" in r["measurement"]["error"]
    assert (await state(c))["measurements"][0]["status"] == "failed"

    # A dry run that fails
    r = await call(c, "run_measurement", session_key=c.key, config="Dry-Run")
    assert (await ended(c, gateway, r["measurement"]["id"]))["status"] == "failed"


async def test_cancel(c, gateway):
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    await run_jobs()
    r = await call(c, "cancel_measurement", measurement_id=m["id"])
    assert r["measurement"]["status"] == "cancelled" and r["rev"] is not None
    assert r["measurement"]["pending"] == []
    assert (await state(c))["measurements"][0]["status"] == "cancelled"
    # Stays cancelled
    assert (await call(c, "get_measurement", measurement_id=m["id"]))["measurement"]["status"] == "cancelled"


async def test_modes_that_cannot_run(c, gateway):
    for mode, match in [("mrzero", "planned"), ("seq_check", "planned"), ("measure", "no token")]:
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
    assert m["status"] == "running" and m["node"] is None and raw.structured_content["rev"] is None
    done = await c.call_tool("get_measurement", {"measurement_id": m["id"]}, meta=meta)
    await run_jobs()
    done = await c.call_tool("get_measurement", {"measurement_id": m["id"]}, meta=meta)
    assert done.structured_content["measurement"]["status"] == "done"
    assert any(isinstance(b, ResourceLink) for b in done.content)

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


def test_measure_args_have_no_token_but_for_measure():
    st = State.model_validate(
        {"sequence": SEQUENCE, "scanner": {"config": {"name": "S", "mode": "measure", "token": "t0k"}}}
    )
    assert "t0k" not in str(scanner.measure_args(st, "dry_run"))
    assert scanner.measure_args(st, "measure", "t0k")["scanner"] == "t0k"


def test_a_seq_file_cannot_be_measured():
    st = State.model_validate({"sequence": {"sha256": SEQ_HASH, "type": "seq", "name": "my.seq"}})
    with pytest.raises(ToolError, match="is a .seq file"):
        scanner.measure_args(st, "dry_run")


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
    state = {
        "sequence": SEQUENCE,
        "matrix": [32, 32, 1],
        "scanner": {"config": {"name": "Dry-Run", "mode": "dry_run"}},
    }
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


# --- measuring at a scanner (mode measure): a scan job at the gateway --------------

TOKEN = "scn_very-secret"
MEASURE = {"mode": "measure", "scanner": "Prisma 1", "token": TOKEN}


async def use_scanner(c):
    await call(
        c,
        "patch_state",
        session_key=c.key,
        patch={"scanner": {"config": {"name": "Prisma", **MEASURE}, "configs": {"Prisma": MEASURE}}},
    )


def job(status, message=None, **extra):
    return {
        "status": status,
        "job": {"id": "job1", "status": status, "message": message},
        "warnings": [],
    } | extra


async def test_scan_job_start_poll_end(c, gateway):
    await use_scanner(c)
    head = (await call(c, "get_state", session_key=c.key))["head"]
    raw = await c.call_tool("run_measurement", {"session_key": c.key})
    r = MeasurementResult.model_validate(raw.structured_content)
    m = r.measurement
    # Started: running, with its job and the file seq
    assert m.status == "running" and m.mode == "measure" and m.job == "job1" and m.node == head
    assert set(m.files) == {"seq", "protocol"} and m.warnings[-1] == "w1"
    assert r.progress is not None and r.progress.status == "queued"
    # The gateway got the token as `scanner`, no phantom
    args = gateway.calls[0]
    assert args["mode"] == "measure" and args["scanner"] == TOKEN and "phantom" not in args
    s = await call(c, "get_state", session_key=c.key)
    rev = s["rev"]
    assert s["state"]["measurements"][0]["job"] == "job1"

    # Polls with its progress: nothing written
    for status in ("queued", "measuring", "converting"):
        gateway.job_result = job(status, f"{status} now")
        polled = await call(c, "get_measurement", measurement_id=m.id)
        assert polled["measurement"]["status"] == "running" and polled["rev"] is None
        assert polled["progress"] == {"status": status, "message": f"{status} now"}
        listed = MeasurementList.model_validate(await call(c, "list_measurements", session_key=c.key))
        assert listed.progress[m.id].status == status and listed.rev is None
    assert (await call(c, "get_state", session_key=c.key))["rev"] == rev
    tool, a = gateway.job_calls[0]
    assert tool == "measure_result" and a["job"] == "job1" and a["wait"] == 0
    assert a["matrix"] == args["matrix"] and a["fov"] == args["fov"]

    # Done: the reconstruction's files, written once
    gateway.job_result = job(
        "done",
        warnings=["w2"],
        signal=file("signal.npy"),
        kspace=file("kspace.npy"),
        reco={
            "npy": file("reco.npy"),
            "magnitude": file("reco-magnitude.nii.gz", "application/x-nifti"),
            "phase": file("reco-phase.nii.gz", "application/x-nifti"),
        },
    )
    done = await call(c, "get_measurement", measurement_id=m.id)
    assert done["measurement"]["status"] == "done" and done["rev"] == rev + 1 and done["progress"] is None
    assert set(done["measurement"]["files"]) == {
        "seq",
        "protocol",
        "signal",
        "kspace",
        "reco_npy",
        "reco_magnitude",
        "reco_phase",
    }
    assert done["measurement"]["warnings"] == ["w1", "w2"]
    st = await state(c)
    assert st["measurements"][0]["status"] == "done"
    # Ended: no more gateway calls
    n = len(gateway.job_calls)
    await call(c, "list_measurements", session_key=c.key)
    assert len(gateway.job_calls) == n
    # The token is nowhere but in the configuration
    stored = [x for k, x in c.measure_kv.data.items() if k.startswith("mr:")]
    assert stored and TOKEN not in str(stored) and TOKEN not in str(st["measurements"])


@pytest.mark.parametrize(
    ("status", "error"),
    [("cancelled", None), ("failed", "scanner offline"), ("expired", None)],
)
async def test_scan_job_ends_without_images(c, gateway, status, error):
    await use_scanner(c)
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    gateway.job_result = job(status, **({"error": error} if error else {}))
    r = (await call(c, "get_measurement", measurement_id=m["id"]))["measurement"]
    want = "cancelled" if status == "cancelled" else "failed"
    assert r["status"] == want and set(r["files"]) == {"seq", "protocol"}
    if status == "failed":
        assert r["error"] == "scanner offline"
    if status == "expired":
        assert "expired" in r["error"]
    assert (await state(c))["measurements"][0]["status"] == want


async def test_scan_job_polls_are_throttled(c, gateway, monkeypatch):
    monkeypatch.setattr(measurements, "POLL_S", 2.5)
    now = [1000.0]
    monkeypatch.setattr(measurements.time, "time", lambda: now[0])
    await use_scanner(c)
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    gateway.job_result = job("measuring")
    for _ in range(3):
        await call(c, "get_measurement", measurement_id=m["id"])
        await call(c, "list_measurements", session_key=c.key)
    assert gateway.job_calls == []
    now[0] += 2.6
    r = await call(c, "get_measurement", measurement_id=m["id"])
    assert r["progress"]["status"] == "measuring" and len(gateway.job_calls) == 1
    # Within the next POLL_S the last answer stands
    now[0] += 1
    r = await call(c, "list_measurements", session_key=c.key)
    assert r["progress"][m["id"]]["status"] == "measuring" and len(gateway.job_calls) == 1


async def test_scan_job_poll_errors(c, gateway):
    await use_scanner(c)
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    gateway.job_error = "unknown job"
    for _ in range(measurements.MAX_POLL_ERRORS - 1):
        assert (await call(c, "get_measurement", measurement_id=m["id"]))["measurement"][
            "status"
        ] == "running"
    r = (await call(c, "get_measurement", measurement_id=m["id"]))["measurement"]
    assert r["status"] == "failed" and "unknown job" in r["error"]


async def test_cancel_a_scan_job(c, gateway):
    await use_scanner(c)
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    r = await call(c, "cancel_measurement", measurement_id=m["id"])
    assert r["measurement"]["status"] == "cancelled" and r["rev"] is not None
    assert gateway.job_calls[-1] == ("scan_cancel", {"job": "job1"})
    assert (await state(c))["measurements"][0]["status"] == "cancelled"
    # A gateway that refuses: an error, the measurement keeps running
    m = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    gateway.job_error = "no such job"
    with pytest.raises(ToolError, match="could not be cancelled"):
        await c.call_tool("cancel_measurement", {"measurement_id": m["id"]})


async def test_scan_job_that_does_not_start(c, gateway):
    await use_scanner(c)
    gateway.fail = f"invalid scanner token {TOKEN}"
    r = (await call(c, "run_measurement", session_key=c.key))["measurement"]
    assert r["status"] == "failed" and TOKEN not in r["error"] and scanner.MASK in r["error"]
    assert r["job"] is None


async def test_the_scanner_token_is_masked_in_the_log(c, gateway, log_kv):
    await use_scanner(c)
    gateway.fail = f"invalid scanner token {TOKEN}"
    await call(c, "run_measurement", session_key=c.key)
    gateway.fail = None
    await call(c, "run_measurement", session_key=c.key)
    entries = (await call(c, "get_session_log", session_key=c.key))["entries"]
    gw = [g for e in entries for g in e.get("gateway", [])]
    # (polls without a session_key are not in a session's log)
    assert {g["tool"] for g in gw} == {"measure"} and len(gw) == 2
    assert any(g["tool"] == "measure" and g["args"]["scanner"] == scanner.MASK for g in gw)
    assert TOKEN not in str(entries) and TOKEN not in str(log_kv.data)


async def test_scan_job_without_a_session(c, gateway):
    meta = {"anyfield/instance": "tab1"}
    st = {"sequence": SEQUENCE, "scanner": {"config": {"name": "Prisma", **MEASURE}}}
    r = await call(c, "run_measurement", meta=meta, state=st)
    m = r["measurement"]
    assert m["status"] == "running" and m["job"] == "job1" and r["progress"]["status"] == "queued"
    gateway.job_result = job("measuring", "slice 3")
    listed = await call(c, "list_measurements", meta=meta)
    assert listed["progress"] == {m["id"]: {"status": "measuring", "message": "slice 3"}}
    gateway.job_result = job("done", reco={"magnitude": file("m.nii.gz")})
    listed = await call(c, "list_measurements", meta=meta)
    assert listed["measurements"][0]["status"] == "done" and listed["progress"] == {}
    assert "reco_magnitude" in listed["measurements"][0]["files"]
    # The record's protocol has no token
    assert TOKEN not in str(c.measure_kv.data)
    p = await call(c, "apply_measurement_protocol", measurement_id=m["id"])
    assert p["protocol"]["config"]["token"] == "" and p["protocol"]["config"]["scanner"] == "Prisma 1"


async def test_traced_gateway_calls_mask_the_scanner_token():
    from anyfield import calllog

    async def gw(tool, args):
        raise ToolError(f"bad token {args.get('scanner')}")

    entry = {}
    calllog._current.set(entry)
    try:
        with pytest.raises(ToolError):
            await calllog.traced(gw)("measure", {"mode": "measure", "scanner": TOKEN})
        await calllog.traced(lambda t, a: asyncio.sleep(0))("measure_result", {"job": "job1"})
    finally:
        calllog._current.set(None)
    assert entry["gateway"][0]["args"]["scanner"] == scanner.MASK and TOKEN not in str(entry)
    assert entry["gateway"][1]["args"] == {"job": "job1"}


async def test_a_measurement_starts_with_its_protocol_script(c, seq_tools):
    await call(c, "patch_state", session_key=c.key, patch={"sequence": {"params": {"n": 32}}})
    m = (await call(c, "run_measurement", session_key=c.key, config="Dry-Run"))["measurement"]
    m = await ended(c, None, m["id"])
    got = m["files"]["protocol"]
    assert (got["sha256"], got["file_name"], got["mime"]) == ("c" * 64, "prot_gre.py", "text/x-python")
    assert got["url"].endswith("/files/" + "c" * 64)
    script = seq_tools.stored["prot_gre.py"]
    assert '"pypulseq==1.5.0",' in script and "def prot_gre(\n    n=32,\n):" in script
    assert "def seq_gre(n: int = 64):" in script and "_anyfield_base_callable = seq_gre" in script
    meta = script.split("_anyfield_json = r'''", 1)[1].split("'''", 1)[0]
    assert '"seq_origin": "cas:' + SEQ_HASH + '"' in meta and '"matrix": [128, 128, 1]' in meta
    assert '"name": "Dry-Run"' in meta
    compile(script, "prot_gre.py", "exec")


async def test_a_measurement_without_its_protocol_script_still_runs(c, seq_tools):
    async def broken(tool, args):
        raise ToolError(f"MRX gateway, {tool}: down")

    seq_tools.__class__ = type("Broken", (FakeSeqTools,), {"__call__": lambda self, t, a: broken(t, a)})
    m = (await call(c, "run_measurement", session_key=c.key, config="Dry-Run"))["measurement"]
    m = await ended(c, None, m["id"])
    assert m["status"] == "done" and "protocol" not in m["files"] and m["pending"] == []
    assert any(w.startswith("No protocol script:") for w in m["warnings"])


async def test_the_modal_job_reports_what_it_got(monkeypatch, seq_tools):
    """The body of the Modal function: its gateway calls with the token, the stages and
    the protocol script reported into the measurements' KV."""
    from anyfield import gateway as gateway_module
    from anyfield.runner import modal_job, report_key

    fake = FakeMeasure()
    fake.release.set()
    tokens = []

    async def call_tool_with(self, token, name, args, progress=None):
        tokens.append(token)
        if name == "measure":
            return await fake(name, args, progress)
        return await seq_tools(name, args)

    monkeypatch.setattr(gateway_module.GatewayClient, "call_tool_with", call_tool_with)
    kv = MemoryKV()
    st = State.model_validate({"sequence": SEQUENCE})
    spec = {
        "id": "m_job",
        "args": scanner.measure_args(st, "simulate"),
        "sequence": SEQUENCE,
        "context": scanner.protocol_context(st, {"name": "Simulation", "mode": "simulate"}),
    }
    outcome = await modal_job("https://gw.test", "tok", spec, kv, MemoryKV())
    assert outcome["ok"] and set(tokens) == {"tok"}
    report = kv.data[report_key("m_job")]
    assert report["stage"] == "reconstructing" and report["outcome"] == outcome
    assert report["protocol"]["file"]["url"] == "https://gw.test/files/" + "c" * 64
