"""Mock PAN-OS firewall / Panorama: XML API (``/api/``) and REST API (``/restapi/``).

Supported XML API calls
-----------------------
=========  ================================================================
type       actions / commands
=========  ================================================================
keygen     user + password -> API key
version    software version
config     get (candidate), show (running), set, edit, delete, rename, move
commit     ``<commit/>`` (firewall or Panorama), ``action=all`` + ``<commit-all>``
op         show system info | show jobs id N | show jobs all |
           show rule-hit-count ... | show devices connected |
           show high-availability state | request system external-list refresh |
           revert config | save config to X | load config from X
export     category=configuration (running config, used for backups)
=========  ================================================================

Realistic behaviour that client code has to handle:

* Commits are asynchronous. The first ``show jobs`` poll returns ``ACT``,
  and later polls return ``FIN``.
* "There are no changes to commit" comes back with no job id, which is the idempotent path.
* Candidate and running configs are separate. ``revert config`` discards candidate changes.
* Faults you can inject via ``POST /_mock/faults``: ``commit_fail``, ``commit_lock``,
  ``rate_limit``, ``server_error``.

This mock approximates PAN-OS 11.1 responses. It is not a PAN-OS emulator.
Commit validation and rule-hit-count output are simplified (see the README).
"""

from __future__ import annotations

import copy
import os
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import parse_qs
from xml.etree.ElementTree import Element, SubElement, tostring

from defusedxml.ElementTree import ParseError
from defusedxml.ElementTree import fromstring as safe_fromstring
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from ..common import Faults, check_credentials, install_mock_controls, load_json, load_text
from . import xpath as xp

Mode = Literal["firewall", "panorama"]
DEVICE = "/config/devices/entry[@name='localhost.localdomain']"
XML = "application/xml"


# ------------------------------------------------------------------ helpers
def _resp(status: str = "success", code: str | None = None, body: Element | None = None) -> str:
    root = Element("response", status=status)
    if code:
        root.set("code", code)
    if body is not None:
        root.append(body)
    return tostring(root, encoding="unicode")


def _msg(text: str, status: str = "success", code: str | None = None) -> str:
    msg = Element("msg")
    SubElement(msg, "line").text = text
    return _resp(status, code, msg)


def _error(text: str, code: str) -> str:
    return _msg(text, "error", code)


def _result(*children: Element, **attrs: str) -> Element:
    r = Element("result")
    r.attrib.update(attrs)
    r.extend(children)
    return r


def _text(tag: str, value: object) -> Element:
    e = Element(tag)
    e.text = str(value)
    return e


@dataclass
class Job:
    id: int
    type: str
    will_fail: bool
    pending_config: Element | None
    details: list[str]
    polls: int = 0
    enqueued: str = field(default_factory=lambda: time.strftime("%Y/%m/%d %H:%M:%S"))

    @property
    def finished(self) -> bool:
        return self.polls >= 2


class PanosState:
    def __init__(self, mode: Mode) -> None:
        self.mode = mode
        self.reset()

    def reset(self) -> None:
        fixture = "panorama.xml" if self.mode == "panorama" else "firewall.xml"
        self.running: Element = safe_fromstring(load_text("panos", fixture))
        self.candidate: Element = copy.deepcopy(self.running)
        self.saved: dict[str, Element] = {}
        self.keys: set[str] = set()
        self.jobs: dict[int, Job] = {}
        self.next_job = 1
        self.hitcounts: dict[str, dict[str, dict[str, int]]] = load_json("panos", "hitcounts.json")
        self.system: dict[str, str] = load_json("panos", "system_info.json")[self.mode]
        self.pushed: list[str] = []

    # -- jobs
    def new_job(
        self, jtype: str, will_fail: bool, pending: Element | None, details: list[str]
    ) -> Job:
        job = Job(self.next_job, jtype, will_fail, pending, details)
        self.jobs[job.id] = job
        self.next_job += 1
        return job

    def poll(self, job: Job) -> None:
        job.polls += 1
        if job.finished and job.pending_config is not None:
            if not job.will_fail:
                self.running = job.pending_config
            job.pending_config = None

    def dirty(self) -> bool:
        return tostring(self.running) != tostring(self.candidate)


def _job_xml(job: Job) -> Element:
    j = Element("job")
    for tag, val in (("tenq", job.enqueued), ("id", job.id), ("type", job.type)):
        j.append(_text(tag, val))
    if job.finished:
        j.append(_text("status", "FIN"))
        j.append(_text("result", "FAIL" if job.will_fail else "OK"))
        j.append(_text("progress", 100))
    else:
        j.append(_text("status", "ACT"))
        j.append(_text("result", "PEND"))
        j.append(_text("progress", 50))
    details = Element("details")
    for line in job.details if job.finished else []:
        details.append(_text("line", line))
    j.append(details)
    return j


def _tokens(cmd: Element) -> tuple[list[str], str]:
    """``<show><jobs><id>5</id></jobs></show>`` -> (['show','jobs','id'], '5')."""
    toks = [cmd.tag]
    node = cmd
    while len(node):
        node = node[0]
        toks.append(node.tag)
    return toks, (node.text or "").strip()


# ------------------------------------------------------------------ app factory
def create_app(mode: Mode | None = None) -> FastAPI:
    resolved: Mode = mode or (
        "panorama" if os.environ.get("MOCK_PANOS_MODE") == "panorama" else "firewall"
    )
    state = PanosState(resolved)
    faults = Faults()
    app = FastAPI(title=f"mock-panos-{resolved}", version="11.1-mock")
    app.state.panos = state
    install_mock_controls(app, faults, state.reset)

    def authed(params: dict[str, str], request: Request) -> bool:
        key = params.get("key") or request.headers.get("x-pan-key")
        return bool(key) and key in state.keys

    async def params_of(request: Request) -> dict[str, str]:
        params = dict(request.query_params)
        if request.method == "POST":
            body = (await request.body()).decode("utf-8", errors="replace")
            for k, v in parse_qs(body, keep_blank_values=True).items():
                params[k] = v[-1]
        return params

    # -------------------------------------------------------------- XML API
    @app.api_route("/api/", methods=["GET", "POST"])
    @app.api_route("/api", methods=["GET", "POST"], include_in_schema=False)
    async def xml_api(request: Request) -> Response:
        params = await params_of(request)
        rtype = params.get("type", "")

        if rtype == "keygen":
            if not check_credentials(params.get("user"), params.get("password")):
                return Response(_error("Invalid Credential", "403"), 403, media_type=XML)
            key = secrets.token_urlsafe(32)
            state.keys.add(key)
            return Response(_resp(body=_result(_text("key", key))), media_type=XML)

        if not authed(params, request):
            return Response(_error("Invalid credentials.", "403"), 403, media_type=XML)

        handler = {
            "version": _version,
            "config": _config,
            "commit": _commit,
            "op": _op,
            "export": _export,
        }.get(rtype)
        if handler is None:
            return Response(_error(f"Invalid type {rtype!r}", "17"), 400, media_type=XML)
        try:
            return handler(params)
        except (xp.XPathError, ParseError) as exc:
            return Response(_error(str(exc), "17"), 400, media_type=XML)

    def _version(_p: dict[str, str]) -> Response:
        s = state.system
        body = _result(
            _text("sw-version", s["sw-version"]),
            _text("multi-vsys", "off"),
            _text("model", s["model"]),
            _text("serial", s["serial"]),
        )
        return Response(_resp(body=body), media_type=XML)

    def _config(p: dict[str, str]) -> Response:
        action = p.get("action", "")
        path = p.get("xpath", "")
        if action in {"get", "show"}:
            tree = state.candidate if action == "get" else state.running
            node = xp.get(tree, path)
            if node is None:
                return Response(_resp(code="7", body=_result()), media_type=XML)
            body = _result(copy.deepcopy(node), **{"total-count": "1", "count": "1"})
            return Response(_resp(code="19", body=body), media_type=XML)
        if action == "set":
            frag = safe_fromstring(f"<wrap>{p.get('element', '')}</wrap>")
            xp.set_(state.candidate, path, frag)
            return Response(_msg("command succeeded", code="20"), media_type=XML)
        if action == "edit":
            xp.edit(state.candidate, path, safe_fromstring(p.get("element", "")))
            return Response(_msg("command succeeded", code="20"), media_type=XML)
        if action == "delete":
            if not xp.delete(state.candidate, path):
                return Response(_msg("Object doesn't exist", code="7"), media_type=XML)
            return Response(_msg("command succeeded", code="20"), media_type=XML)
        if action == "rename":
            node = xp.get(state.candidate, path)
            if node is None:
                return Response(_error("Object doesn't exist", "7"), 404, media_type=XML)
            node.set("name", p["newname"])
            return Response(_msg("command succeeded", code="20"), media_type=XML)
        if action == "move":
            return _move(path, p.get("where", ""), p.get("dst"))
        return Response(_error(f"unsupported action {action!r}", "12"), 400, media_type=XML)

    def _move(path: str, where: str, dst: str | None) -> Response:
        parent, node = xp.find_parent(state.candidate, xp.split(path))
        if parent is None or node is None:
            return Response(_error("Object doesn't exist", "7"), 404, media_type=XML)
        siblings = list(parent)
        parent.remove(node)
        if where == "top":
            parent.insert(0, node)
        elif where == "bottom":
            parent.append(node)
        elif where in {"before", "after"} and dst:
            others = [c for c in parent if c.get("name") == dst]
            if not others:
                parent.insert(siblings.index(node), node)
                return Response(_error(f"{dst} not found", "7"), 404, media_type=XML)
            idx = list(parent).index(others[0]) + (1 if where == "after" else 0)
            parent.insert(idx, node)
        else:
            parent.insert(siblings.index(node), node)
            return Response(
                _error("where must be top|bottom|before|after", "12"), 400, media_type=XML
            )
        return Response(_msg("command succeeded", code="20"), media_type=XML)

    def _commit(p: dict[str, str]) -> Response:
        if faults.consume("commit_lock"):
            return Response(
                _error("Commit lock is currently held by admin2 (injected fault)", "14"),
                media_type=XML,
            )
        cmd = safe_fromstring(p.get("cmd", "<commit/>"))
        if p.get("action") == "all" or cmd.tag == "commit-all":
            if state.mode != "panorama":
                return Response(
                    _error("commit-all is only valid on Panorama", "12"), 400, media_type=XML
                )
            dgs = [e.get("name", "") for e in cmd.iter("entry")] or ["all"]
            fail = faults.consume("commit_fail")
            details = [
                f"Push to device-group {dg}: {'failed' if fail else 'succeeded'}" for dg in dgs
            ]
            job = state.new_job("CommitAll", fail, None, details)
            if not fail:
                state.pushed.extend(dgs)
        else:
            if not state.dirty():
                return Response(_msg("There are no changes to commit.", code="19"), media_type=XML)
            fail = faults.consume("commit_fail")
            details = (
                ["Validation Error:", " rulebase -> security -> rules is invalid (injected fault)"]
                if fail
                else ["Configuration committed successfully"]
            )
            job = state.new_job("Commit", fail, copy.deepcopy(state.candidate), details)
        body = _result(
            _text("msg", f"Commit job enqueued with jobid {job.id}"), _text("job", job.id)
        )
        return Response(_resp(code="19", body=body), media_type=XML)

    def _export(p: dict[str, str]) -> Response:
        if p.get("category") != "configuration":
            return Response(
                _error("only category=configuration is mocked", "12"), 400, media_type=XML
            )
        return Response(tostring(state.running, encoding="unicode"), media_type=XML)

    def _op(p: dict[str, str]) -> Response:
        cmd = safe_fromstring(p.get("cmd", ""))
        toks, leaf = _tokens(cmd)
        key = " ".join(toks[:3])

        if key == "show system info":
            info = Element("system")
            for k, v in state.system.items():
                info.append(_text(k, v))
            return Response(_resp(body=_result(info)), media_type=XML)

        if key == "show system resources":
            # real PAN-OS returns `top` output as text inside <result>
            body = _result()
            body.text = load_text("panos", "system_resources.txt")
            return Response(_resp(body=body), media_type=XML)

        if toks[:3] == ["show", "jobs", "id"]:
            job = state.jobs.get(int(leaf)) if leaf.isdigit() else None
            if job is None:
                return Response(_error(f"job {leaf} not found", "7"), media_type=XML)
            state.poll(job)
            return Response(_resp(body=_result(_job_xml(job))), media_type=XML)

        if toks[:3] == ["show", "jobs", "all"]:
            return Response(
                _resp(body=_result(*[_job_xml(j) for j in state.jobs.values()])), media_type=XML
            )

        if toks[:2] == ["show", "rule-hit-count"]:
            return Response(_resp(body=_result(_hit_counts(cmd))), media_type=XML)

        if key == "show devices connected":
            devices = Element("devices")
            for dev in load_json("panos", "managed_devices.json"):
                e = SubElement(devices, "entry", name=dev["serial"])
                for k, v in dev.items():
                    e.append(_text(k, v))
            return Response(_resp(body=_result(devices)), media_type=XML)

        if toks[:2] == ["show", "high-availability"]:
            ha = load_json("panos", "ha_state.json")
            group = Element("group")
            for section, values in ha.items():
                s = SubElement(group, section)
                for k, v in values.items():
                    s.append(_text(k, v))
            body = _result(_text("enabled", "yes"), group)
            return Response(_resp(body=body), media_type=XML)

        if toks[:4] == ["request", "system", "external-list", "refresh"]:
            job = state.new_job("EDLRefresh", False, None, [f"EDL {leaf or 'all'} refreshed"])
            return Response(_resp(body=_result(_text("job", job.id))), media_type=XML)

        if toks[:2] == ["revert", "config"]:
            state.candidate = copy.deepcopy(state.running)
            return Response(_msg("Candidate configuration reverted"), media_type=XML)

        if toks[:3] == ["save", "config", "to"]:
            state.saved[leaf] = copy.deepcopy(state.candidate)
            return Response(_msg(f"Config saved to {leaf}"), media_type=XML)

        if toks[:3] == ["load", "config", "from"]:
            if leaf not in state.saved:
                return Response(_error(f"{leaf} not found", "7"), media_type=XML)
            state.candidate = copy.deepcopy(state.saved[leaf])
            return Response(_msg(f"Config loaded from {leaf}"), media_type=XML)

        return Response(_error(f"Unknown command: {' '.join(toks)}", "17"), 400, media_type=XML)

    def _hit_counts(cmd: Element) -> Element:
        dg = cmd.find(".//device-group/entry")
        vs = cmd.find(".//vsys-name/entry")
        if dg is not None:
            loc_tag, loc = "device-group", dg.get("name", "")
            rules_xpath = f"{DEVICE}/device-group/entry[@name='{loc}']/pre-rulebase/security/rules"
        else:
            loc_tag, loc = "vsys", vs.get("name", "vsys1") if vs is not None else "vsys1"
            rules_xpath = f"{DEVICE}/vsys/entry[@name='{loc}']/rulebase/security/rules"
        wanted = {m.text for m in cmd.iter("member")}
        rules = xp.get(state.running, rules_xpath)
        names = [r.get("name", "") for r in (rules if rules is not None else [])]
        stats = state.hitcounts.get(loc, {})

        out = Element("rule-hit-count")
        loc_el = SubElement(SubElement(out, loc_tag), "entry", name=loc)
        rules_el = SubElement(
            SubElement(SubElement(loc_el, "rule-base"), "entry", name="security"), "rules"
        )
        for name in names:
            if wanted and name not in wanted:
                continue
            s = stats.get(name, {})
            e = SubElement(rules_el, "entry", name=name)
            e.append(_text("latest", "yes"))
            e.append(_text("hit-count", s.get("hit_count", 0)))
            e.append(_text("last-hit-timestamp", s.get("last_hit", 0)))
            e.append(_text("last-reset-timestamp", 0))
            e.append(_text("first-hit-timestamp", s.get("first_hit", 0)))
            e.append(_text("rule-creation-timestamp", s.get("created", 1700000000)))
            e.append(_text("rule-modification-timestamp", s.get("modified", 1700000000)))
        return out

    # -------------------------------------------------------------- REST API
    rest_paths = {
        "Objects/Addresses": "address",
        "Objects/AddressGroups": "address-group",
        "Objects/Services": "service",
        "Objects/ServiceGroups": "service-group",
        "Objects/Tags": "tag",
        "Policies/SecurityRules": "rulebase/security/rules",
        "Policies/NatRules": "rulebase/nat/rules",
        "Policies/SecurityPreRules": "pre-rulebase/security/rules",
        "Policies/SecurityPostRules": "post-rulebase/security/rules",
        "Policies/NatPreRules": "pre-rulebase/nat/rules",
    }

    def rest_err(code: str, message: str, http: int) -> JSONResponse:
        return JSONResponse({"@status": "error", "@code": code, "message": message}, http)

    def location_base(params: dict[str, str]) -> tuple[str, dict[str, str]] | None:
        loc = params.get("location", "")
        if loc == "shared":
            return "/config/shared", {"@location": "shared"}
        if loc == "vsys":
            vsys = params.get("vsys", "vsys1")
            return f"{DEVICE}/vsys/entry[@name='{vsys}']", {"@location": "vsys", "@vsys": vsys}
        if loc == "device-group" and params.get("device-group"):
            dg = params["device-group"]
            return f"{DEVICE}/device-group/entry[@name='{dg}']", {
                "@location": "device-group",
                "@device-group": dg,
            }
        return None

    @app.api_route(
        "/restapi/{version}/{category}/{resource}", methods=["GET", "POST", "PUT", "DELETE"]
    )
    async def rest_api(version: str, category: str, resource: str, request: Request) -> Response:
        params = dict(request.query_params)
        if not authed(params, request):
            return rest_err("16", "Unauthorized", 401)
        rel = rest_paths.get(f"{category}/{resource}")
        if rel is None:
            return rest_err("17", f"{category}/{resource} is not mocked", 404)
        base = location_base(params)
        if base is None:
            return rest_err("18", "invalid or missing location", 400)
        base_xpath, meta = base
        container_xpath = base_xpath + "".join(f"/{p}" for p in rel.split("/"))
        name = params.get("name")
        tag = "entry"

        if request.method == "GET":
            node = xp.get(state.candidate, container_xpath)
            entries = [
                e for e in (node if node is not None else []) if not name or e.get("name") == name
            ]
            if name and not entries:
                return rest_err("7", "Object Not Present", 404)
            items = [{"@name": e.get("name"), **meta, **_as_dict(xp.to_json(e))} for e in entries]
            n = str(len(items))
            return JSONResponse(
                {
                    "@status": "success",
                    "@code": "19",
                    "result": {"@total-count": n, "@count": n, "entry": items},
                }
            )

        if not name:
            return rest_err("18", "name query parameter is required", 400)
        entry_xpath = f"{container_xpath}/entry[@name='{name}']"
        exists = xp.get(state.candidate, entry_xpath) is not None

        if request.method == "DELETE":
            if not exists:
                return rest_err("7", "Object Not Present", 404)
            xp.delete(state.candidate, entry_xpath)
            return JSONResponse({"@status": "success", "@code": "20", "msg": "command succeeded"})

        body: dict[str, Any] = await request.json()
        entry = body.get("entry")
        if isinstance(entry, list):
            entry = entry[0] if entry else None
        if not isinstance(entry, dict) or entry.get("@name") != name:
            return rest_err("12", "body.entry.@name must match ?name=", 400)
        if request.method == "POST" and exists:
            return rest_err("8", "Object Not Unique", 409)
        if request.method == "PUT" and not exists:
            return rest_err("7", "Object Not Present", 404)
        xp.edit(state.candidate, entry_xpath, xp.from_json(tag, entry))
        return JSONResponse({"@status": "success", "@code": "20", "msg": "command succeeded"})

    return app


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
