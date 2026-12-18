"""JSON schema of the models the frontend uses, for its generated TypeScript types
(`pnpm gen` in frontend/ runs `uv run python -m anyfield.schema` and turns the
output into src/lib/generated/backend.ts).

Mode "serialization": the shapes as tools return them (every field of the state
is there). Tuples become `items` arrays (draft 7), which json-schema-to-typescript
turns into TypeScript tuples."""

from __future__ import annotations

import json
import sys
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from . import views
from .models import (
    CasPhantom,
    CasSequence,
    FileRef,
    Fov,
    Layout,
    Measurement,
    Panel,
    PhantomChoice,
    Scanner,
    SourceSequence,
    State,
    View,
)

MODELS: list[type[BaseModel]] = [
    State,
    Fov,
    PhantomChoice,
    CasPhantom,
    SourceSequence,
    CasSequence,
    View,
    Layout,
    Panel,
    views.SessionView,
    views.SessionSummary,
    views.ProjectSummary,
    views.HistoryState,
    views.History,
    views.FovChange,
    views.SequenceGeometryView,
    views.EncodedFovView,
    Scanner,
    Measurement,
    FileRef,
    views.JobProgress,
    views.MeasurementResult,
    views.MeasurementList,
    views.AppliedProtocol,
    views.ChatEntry,
    views.ChatList,
    views.ChatTranscript,
]


def _clean(node: Any) -> Any:
    """`prefixItems` (draft 2020-12) as `items: [...]` with `additionalItems: false`;
    no `title` on fields (it would become a type alias of its own)."""
    if isinstance(node, list):
        return [_clean(v) for v in node]
    if not isinstance(node, dict):
        return node
    out = {k: _clean(v) for k, v in node.items()}
    if "prefixItems" in out:
        out["items"] = out.pop("prefixItems")
        out["additionalItems"] = False
    for field in out.get("properties", {}).values():
        field.pop("title", None)
    return out


def schema() -> dict[str, Any]:
    """One schema whose `definitions` are the models (and what they use), sorted by name."""
    _, defs = models_json_schema([(m, "serialization") for m in MODELS], ref_template="#/definitions/{model}")
    definitions = _clean(defs["$defs"])
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "anyfield",
        "definitions": dict(sorted(definitions.items())),
    }


def main() -> None:
    sys.stdout.write(json.dumps(schema(), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
