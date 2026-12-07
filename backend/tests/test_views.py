"""The models of views.py (and schema.py, the source of the frontend's generated
types) describe what the tools really return."""

from anyfield import schema
from anyfield.views import FovChange, History, ProjectSummary, SessionView


async def call(c, tool, **args):
    r = (await c.call_tool(tool, args)).structured_content
    return r["result"] if isinstance(r, dict) and set(r) == {"result"} else r


async def test_tool_results_match_the_views(client, as_user):
    as_user("alice")
    created = await call(client, "create_project", name="P")
    SessionView.model_validate(created)
    key = created["key"]

    patched = await call(
        client,
        "patch_state",
        session_key=key,
        patch={"sequence": {"sha256": "a" * 64, "type": "seq", "name": "x.seq"}, "tissues": ["GM"]},
    )
    view = SessionView.model_validate(patched)
    # every field of the state is there (the generated types mark them all required)
    assert set(patched["state"]) == set(type(view.state).model_fields)
    assert set(patched["state"]["sequence"]) == {"sha256", "type", "name", "func", "params"}

    SessionView.model_validate(await call(client, "get_state", session_key=key))
    SessionView.model_validate(await call(client, "undo", session_key=key))
    SessionView.model_validate(await call(client, "open_fov_planner", session_key=key))
    FovChange.model_validate(await call(client, "move_fov", session_key=key, delta_mm=[1, 0, 0]))
    History.model_validate(await call(client, "get_history", session_key=key))
    ProjectSummary.model_validate(await call(client, "list_sessions", session_key=key))
    for p in await call(client, "list_projects"):
        ProjectSummary.model_validate(p)
    deleted = await call(client, "delete_session", session_key=key)
    SessionView.model_validate(deleted["next"])


def test_schema_has_the_models_with_tuples_as_items():
    defs = schema.schema()["definitions"]
    assert {"State", "SessionView", "ProjectSummary", "History", "FovChange"} <= set(defs)
    assert set(defs["State"]["required"]) == set(defs["State"]["properties"])
    center = defs["Fov"]["properties"]["center_mm"]
    assert len(center["items"]) == 3 and "prefixItems" not in center and "title" not in center
