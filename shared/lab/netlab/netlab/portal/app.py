"""The portal's HTTP API and static UI.

Local only: the server binds 127.0.0.1, and every request must carry a localhost Host header
(and, when the browser sends one, a localhost Origin). That stops other web pages you have
open, and DNS-rebinding tricks, from deploying labs or opening consoles.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict
from importlib import resources
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from fastapi import Body, FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .. import host, images, lifecycle
from ..models import Catalog, Lab, load_catalog, load_lab
from ..plan import (
    DEFAULT_RESERVE_MB,
    PlanError,
    check_against_catalog,
    make_plan,
    render_ansible_inventory,
    render_nornir_hosts,
    render_topology,
)
from .console import ConsoleSession, bridge
from .jobs import BusyError, JobManager

LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}


def static_dir() -> Path:
    return Path(str(resources.files("netlab").joinpath("portal/static")))


def _hostname(value: str) -> str:
    """'127.0.0.1:8080' -> '127.0.0.1'; '[::1]:8080' -> '[::1]'."""
    if value.startswith("["):
        return value.split("]")[0] + "]"
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def origin_allowed(host_header: str, origin: str | None, allowed: set[str]) -> bool:
    if _hostname(host_header.lower()) not in allowed:
        return False
    if origin is None:
        return True
    parts = urlsplit(origin.lower())
    return parts.scheme in {"http", "https"} and _hostname(parts.netloc) in allowed


def _error(status: int, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=message)


def _validation_message(exc: ValidationError) -> str:
    out = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e["loc"])
        msg = str(e["msg"]).removeprefix("Value error, ")
        out.append(f"{loc}: {msg}" if loc else msg)
    return "\n".join(out)


def parse_lab(data: Any, catalog: Catalog) -> Lab:
    """Validate a lab sent by the browser: the same rules as the CLI (models + catalog)."""
    if not isinstance(data, dict):
        raise _error(422, "body must be a lab object")
    data = {k: v for k, v in data.items() if k not in {"source", "builtin"}}
    try:
        lab = Lab.model_validate(data)
        check_against_catalog(lab, catalog)
    except ValidationError as exc:
        raise _error(422, _validation_message(exc)) from None
    except (PlanError, ValueError) as exc:
        raise _error(422, str(exc)) from None
    return lab


def lab_json(lab: Lab, builtin: bool) -> dict[str, Any]:
    data = lab.model_dump(mode="json", exclude_none=True)
    data["links"] = [list(link) for link in lab.links]
    data["builtin"] = builtin
    return data


def running_labs() -> set[str]:
    try:
        res = host.run(
            ["docker", "ps", "--format", '{{.Label "containerlab"}}'], check=False, timeout=30
        )
    except host.HostError:
        return set()
    return {x.strip() for x in res.out.splitlines() if x.strip()}


def create_app(  # noqa: PLR0915 - one closure per route keeps the API readable in one place
    catalog: Catalog | None = None, *, allowed_hosts: set[str] | None = None
) -> FastAPI:
    cat = catalog or load_catalog()
    allowed = {h.lower() for h in (allowed_hosts or LOCAL_HOSTS)}
    jobs = JobManager()
    app = FastAPI(title="NetLab portal", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.jobs = jobs

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if not origin_allowed(
            request.headers.get("host", ""), request.headers.get("origin"), allowed
        ):
            return JSONResponse({"detail": "the portal only answers localhost"}, status_code=403)
        return await call_next(request)

    def get_lab(name: str) -> tuple[Lab, bool]:
        try:
            return lifecycle.find_lab(name)
        except FileNotFoundError as exc:
            raise _error(404, str(exc)) from None
        except (ValidationError, ValueError) as exc:
            raise _error(422, f"{name}: {exc}") from None

    # ---------------------------------------------------------------- read-only

    @app.get("/api/catalog")
    def api_catalog() -> dict[str, Any]:
        return {
            "devices": {k: v.model_dump(mode="json") for k, v in cat.devices.items()},
            "planned": {k: v.model_dump(mode="json") for k, v in cat.planned.items()},
            "reserve_mb": DEFAULT_RESERVE_MB,
        }

    @app.get("/api/host")
    def api_host() -> dict[str, Any]:
        free = host.available_memory_mb()
        try:
            local = host.local_images()
            docker_ok, docker_error = True, ""
        except host.HostError as exc:
            local, docker_ok, docker_error = set(), False, str(exc).splitlines()[0]
        resolved = images.resolve_all(cat, local, images.load_overrides(lifecycle.state_dir()))
        imgs = {
            dev_id: {
                "image": resolved[dev_id],
                "ready": docker_ok and images.is_present(resolved[dev_id], dev, local),
            }
            for dev_id, dev in cat.devices.items()
        }
        job = jobs.current()
        return {
            "free_mb": free,
            "reserve_mb": DEFAULT_RESERVE_MB,
            "docker_ok": docker_ok,
            "docker_error": docker_error,
            "images": imgs,
            "running_labs": sorted(running_labs()) if docker_ok else [],
            "job": job.summary() if job else None,
        }

    @app.get("/api/labs")
    def api_labs() -> list[dict[str, Any]]:
        out = []
        for path, builtin in lifecycle.list_lab_files():
            try:
                lab = load_lab(path)
            except (ValidationError, ValueError) as exc:
                out.append({"name": path.stem, "builtin": builtin, "error": str(exc)})
                continue
            devs = [cat.devices.get(n.device) for n in lab.nodes.values()]
            out.append(
                {
                    "name": lab.name,
                    "builtin": builtin,
                    "description": lab.description,
                    "nodes": len(lab.nodes),
                    "ram_mb": sum(d.ram_mb for d in devs if d),
                    "kvm": sum(1 for d in devs if d and d.uses_kvm),
                    "deployed": lifecycle.topology_path(lab).exists(),
                }
            )
        return out

    @app.get("/api/labs/{name}")
    def api_lab(name: str) -> dict[str, Any]:
        lab, builtin = get_lab(name)
        return lab_json(lab, builtin)

    @app.post("/api/import")
    async def api_import(request: Request) -> dict[str, Any]:
        """Parse and validate a lab YAML file from the browser. Nothing is saved."""
        raw = await request.body()
        if len(raw) > 1_000_000:
            raise _error(413, "lab file is larger than 1 MB")
        try:
            data = yaml.safe_load(raw.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError) as exc:
            raise _error(422, f"not valid YAML: {exc}") from None
        return lab_json(parse_lab(data, cat), False)

    @app.post("/api/plan")
    def api_plan(body: Any = Body(...)) -> dict[str, Any]:  # noqa: B008 - FastAPI idiom
        lab = parse_lab(body, cat)
        res = lifecycle.build_plan(cat, lab, need_host=False)
        plan = res.plan
        return {
            "nodes": [
                {
                    "name": pn.name,
                    "device": pn.device_id,
                    "mgmt_ip": pn.mgmt_ip,
                    "ram_mb": pn.device.ram_mb,
                    "image": pn.image,
                }
                for pn in plan.nodes
            ],
            "budget": {
                "required_mb": plan.budget.required_mb,
                "available_mb": plan.budget.available_mb,
                "kvm_nodes": plan.budget.kvm_nodes,
                "fits": plan.budget.fits,
                "warnings": plan.budget.warnings,
            },
            "missing_images": (
                [asdict(m) for m in lifecycle.missing_images(plan, res.local_images)]
                if res.local_images
                else []
            ),
            "note": res.note,
        }

    @app.get("/api/labs/{name}/status")
    def api_status(name: str) -> dict[str, Any]:
        lab, _ = get_lab(name)
        return {"nodes": lifecycle.node_states_json(lifecycle.inspect(lab))}

    @app.get("/api/labs/{name}/export/{kind}")
    def api_export(name: str, kind: Literal["lab", "topology", "ansible", "nornir"]) -> Response:
        lab, _ = get_lab(name)
        if kind == "lab":
            data: Any = {k: v for k, v in lab_json(lab, False).items() if k != "builtin"}
            filename = f"{name}.yml"
        else:
            plan = make_plan(lab, cat)
            if kind == "topology":
                data, filename = render_topology(plan, lifecycle.lab_dir(name)), f"{name}.clab.yml"
            elif kind == "ansible":
                data, filename = render_ansible_inventory(plan), f"{name}-ansible.yml"
            else:
                data, filename = render_nornir_hosts(plan), f"{name}-nornir-hosts.yml"
        return PlainTextResponse(
            yaml.safe_dump(data, sort_keys=False),
            media_type="application/x-yaml",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # ---------------------------------------------------------------- designs

    @app.put("/api/designs/{name}")
    def api_save(name: str, body: Any = Body(...)) -> dict[str, Any]:  # noqa: B008
        lab = parse_lab(body, cat)
        if lab.name != name:
            raise _error(422, f"lab name {lab.name!r} does not match {name!r}")
        try:
            _, builtin = lifecycle.find_lab(name)
        except FileNotFoundError:
            builtin = False
        if builtin:
            raise _error(409, f"{name} is a built-in profile; use Save as with a new name")
        path = lifecycle.save_design(lab)
        return {"saved": str(path), "lab": lab_json(lab, False)}

    @app.delete("/api/designs/{name}")
    def api_delete(name: str) -> dict[str, Any]:
        lab, builtin = get_lab(name)
        if builtin:
            raise _error(409, f"{name} is a built-in profile and cannot be deleted")
        if name in running_labs():
            raise _error(409, f"{name} is running; destroy it first")
        (lifecycle.designs_dir() / f"{lab.name}.yml").unlink()
        return {"deleted": name}

    # ---------------------------------------------------------------- lifecycle jobs

    @app.post("/api/labs/{name}/deploy")
    def api_deploy(name: str, force: bool = False, reconfigure: bool = False) -> dict[str, Any]:
        lab, _ = get_lab(name)
        try:
            res = lifecycle.build_plan(cat, lab, need_host=True)
        except host.HostError as exc:
            raise _error(503, f"lab host not reachable: {exc}") from None
        except PlanError as exc:
            raise _error(422, str(exc)) from None
        missing = lifecycle.missing_images(res.plan, res.local_images)
        if missing:
            names = ", ".join(f"{m.device} ({m.image})" for m in missing)
            raise _error(409, f"images not built yet: {names}")
        if not res.plan.budget.fits and not force:
            b = res.plan.budget
            raise _error(
                409,
                f"not enough RAM: needs {b.required_mb} MB, {b.available_mb} MB free for labs",
            )
        plan = res.plan
        try:
            job = jobs.start(
                name,
                "deploy",
                lambda sink: lifecycle.deploy(plan, reconfigure=reconfigure, on_line=sink),
            )
        except BusyError as exc:
            raise _error(409, str(exc)) from None
        return job.summary()

    @app.post("/api/labs/{name}/destroy")
    def api_destroy(name: str) -> dict[str, Any]:
        lab, _ = get_lab(name)
        if not lifecycle.topology_path(lab).exists():
            raise _error(409, f"{name} has not been deployed from here")
        try:
            job = jobs.start(name, "destroy", lambda sink: lifecycle.destroy(lab, on_line=sink))
        except BusyError as exc:
            raise _error(409, str(exc)) from None
        return job.summary()

    @app.get("/api/jobs/{job_id}")
    def api_job(job_id: str) -> dict[str, Any]:
        job = jobs.get(job_id)
        if not job:
            raise _error(404, "no such job")
        return {**job.summary(), "log": job.lines}

    @app.get("/api/jobs/{job_id}/events")
    async def api_job_events(job_id: str, request: Request) -> StreamingResponse:
        job = jobs.get(job_id)
        if not job:
            raise _error(404, "no such job")
        start = int(request.headers.get("last-event-id") or -1) + 1

        async def events() -> AsyncIterator[str]:
            i = start
            while True:
                while i < len(job.lines):
                    yield f"id: {i}\ndata: {json.dumps(job.lines[i])}\n\n"
                    i += 1
                if job.done and i >= len(job.lines):
                    yield f"event: done\ndata: {json.dumps(job.summary())}\n\n"
                    return
                if await request.is_disconnected():
                    return
                await asyncio.sleep(0.3)

        return StreamingResponse(
            events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    # ---------------------------------------------------------------- consoles

    @app.websocket("/api/console/{name}/{node}")
    async def api_console(ws: WebSocket, name: str, node: str) -> None:
        if not origin_allowed(ws.headers.get("host", ""), ws.headers.get("origin"), allowed):
            await ws.close(code=4403)
            return
        try:
            lab, _ = lifecycle.find_lab(name)
            dev = cat.get(lab.nodes[node].device)
            rows = int(ws.query_params.get("rows", "30"))
            cols = int(ws.query_params.get("cols", "100"))
            argv = host.console_argv(f"clab-{lab.name}-{node}", dev.console, rows, cols)
        except (FileNotFoundError, KeyError, ValueError, host.HostError) as exc:
            await ws.accept()
            await ws.send_text(f"cannot open console: {exc}\r\n")
            await ws.close()
            return
        await ws.accept()
        await bridge(ws, ConsoleSession(argv))

    # ---------------------------------------------------------------- UI

    static = static_dir()
    if (static / "index.html").exists():
        app.mount("/", StaticFiles(directory=static, html=True), name="ui")
    else:

        @app.get("/", response_class=HTMLResponse)
        def no_ui() -> str:
            return (
                "<h1>NetLab portal</h1><p>The UI is not built. In "
                "<code>shared/lab/netlab/portal-ui</code> run <code>npm ci</code> and "
                "<code>npm run build</code>. The API is at <a href='/api/docs'>/api/docs</a>.</p>"
            )

    return app
