"""Deployment on Modal (workspace mrx-org): `modal deploy -m anyfield.modal_app`.

Runs `web` in region eu-west. Public URL: PUBLIC_URL (pages, login and
`/mcp`). A Cloudflare worker forwards it to the modal.run URL that `modal
deploy` reports, with X-Original-Host (Modal drops X-Forwarded-Host/-Proto);
pages requested for any other host redirect to PUBLIC_URL.
Login through WorkOS AuthKit: needs the Modal secret `workos-anyfield`
(WORKOS_AUTHKIT_DOMAIN, WORKOS_CLIENT_ID, WORKOS_CLIENT_SECRET), which
also exchanges a user's token for the gateway. `<PUBLIC_URL>/mcp`
must be a Resource Indicator in WorkOS, PUBLIC_URL a CORS origin.
"""

from __future__ import annotations

import os
from pathlib import Path

import modal

APP_NAME = "anyfield"
PUBLIC_URL = os.environ.get("ANYFIELD_PUBLIC_URL", "https://app.anyfield.net")
REGION = "eu-west"
STATE_PATH = Path("/state")
STATIC_DIR = Path("/static")

app = modal.App(APP_NAME)
sessions_dict = modal.Dict.from_name("anyfield-sessions", create_if_missing=True)
state_volume = modal.Volume.from_name("anyfield-state", create_if_missing=True, version=2)
# The call log of each project (calllog.py): not durable, entries expire after 7 days unused
logs_dict = modal.Dict.from_name("anyfield-logs", create_if_missing=True)
# The last known catalog answers of the gateway (cache.py): shown while it starts
gateway_cache_dict = modal.Dict.from_name("anyfield-gateway-cache", create_if_missing=True)
# The records of measurements (measurements.py): every container sees them
measurements_dict = modal.Dict.from_name("anyfield-measurements", create_if_missing=True)

image = modal.Image.debian_slim(python_version="3.13")
if modal.is_local():
    # Local paths only exist where `modal deploy` runs; inside the container the
    # image is already built.
    backend_dir = Path(__file__).resolve().parents[2]
    frontend_dist = backend_dir.parent / "frontend" / "dist"
    if not (frontend_dist / "index.html").exists():
        raise RuntimeError(f"Build the frontend first: {frontend_dist} is missing")
    image = (
        image.uv_sync(str(backend_dir), extra_options="--no-dev")
        .env({"ANYFIELD_PUBLIC_URL": PUBLIC_URL})
        .add_local_dir(frontend_dist, str(STATIC_DIR))
        .add_local_python_source("anyfield")
    )


@app.function(image=image, region=REGION, timeout=3600)
async def measure_job(gateway_url: str, token: str, spec: dict) -> dict:
    """A measurement's job (a dry run or a simulation), in a container of its own: it
    may take minutes, and the web containers are no safe place for it (runner.py). It
    reports into the measurements' Dict, which the web containers poll."""
    from .calllog import ModalKV
    from .runner import modal_job

    return await modal_job(gateway_url, token, spec, ModalKV(measurements_dict), ModalKV(gateway_cache_dict))


@app.function(
    image=image,
    secrets=[modal.Secret.from_name("workos-anyfield")],
    volumes={str(STATE_PATH): state_volume},
    region=REGION,  # where containers run
    routing_region=REGION,  # where requests enter Modal
    min_containers=0,
    scaledown_window=300,
    timeout=900,  # get_phantom_maps waits while the gateway computes new maps
)
@modal.concurrent(max_inputs=100)
@modal.asgi_app()
def web():
    from .auth import authkit_auth
    from .calllog import CallLog, ModalKV
    from .feedback import VolumeFeedback
    from .gateway import GatewayClient
    from .migrations import migrate_modal_store
    from .runner import ModalRunner
    from .server import build, http_app
    from .store import ModalStore

    # Stored sessions of older schema versions to the current one (once per version)
    migrate_modal_store(sessions_dict, state_volume, STATE_PATH / "sessions")
    store = ModalStore(sessions_dict, state_volume, STATE_PATH / "sessions")
    auth = authkit_auth(PUBLIC_URL)
    gateway = GatewayClient.from_env()
    return http_app(
        build(
            store,
            PUBLIC_URL,
            auth=auth,
            static_dir=STATIC_DIR,
            gateway=gateway,
            call_log=CallLog(ModalKV(logs_dict)),
            gateway_cache=ModalKV(gateway_cache_dict),
            # One file per feedback; fetch with `modal volume get anyfield-state feedback`
            feedback_box=VolumeFeedback(state_volume, STATE_PATH / "feedback"),
            measure_kv=ModalKV(measurements_dict),
            measure_runner=ModalRunner(measure_job, gateway.current_token, gateway.url) if gateway else None,
        )
    )
