"""Run a command set across an inventory and save raw + parsed results.

Output layout (one directory per run)::

    <out>/<run_id>/<device>/<command-slug>.txt     raw output
    <out>/<run_id>/<device>/<command-slug>.json    parsed (if a parser is configured)
    <out>/<run_id>/<command-slug>.csv              all devices, one row per parsed record
    <out>/<run_id>/summary.json                    per device/command: ok / error
"""

from __future__ import annotations

import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from netauto_common.inventory import Device, Inventory
from pydantic import BaseModel, ConfigDict, Field

from .guard import enforce
from .parsers import Parsed, ParseError, parse
from .transport import NETMIKO_TYPES, Transport


class CommandSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command: str
    parser: Literal["raw", "json", "textfsm", "ttp", "genie"] = "raw"
    template: str | None = None  # TTP template text, or a path relative to the commands file


class CommandSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platforms: dict[str, list[CommandSpec]] = Field(default_factory=dict)


def load_commands(path: str | Path) -> CommandSet:
    p = Path(path)
    cs = CommandSet(**(yaml.safe_load(p.read_text(encoding="utf-8")) or {}))
    for specs in cs.platforms.values():
        for s in specs:
            enforce(s.command)  # refuse unsafe command files before connecting anywhere
            if s.template and (p.parent / s.template).is_file():
                s.template = (p.parent / s.template).read_text(encoding="utf-8")
    return cs


@dataclass
class Result:
    device: str
    command: str
    ok: bool
    raw: str = ""
    parsed: Parsed | None = None
    error: str = ""


@dataclass
class Run:
    run_id: str
    results: list[Result] = field(default_factory=list)

    @property
    def failed(self) -> list[Result]:
        return [r for r in self.results if not r.ok]


def slug(command: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", command.lower()).strip("-")[:80]


def _one(device: Device, specs: list[CommandSpec], transport: Transport) -> list[Result]:
    try:
        raw = transport.run(device, [s.command for s in specs])
    except Exception as exc:  # whole device failed: report every command as failed
        first = next((ln for ln in str(exc).splitlines() if ln.strip()), "")
        return [
            Result(device.name, s.command, False, error=f"{type(exc).__name__}: {first}")
            for s in specs
        ]
    out = []
    for s in specs:
        text = raw.get(s.command.strip(), "")
        try:
            parsed = parse(
                s.parser,
                text,
                netmiko_platform=NETMIKO_TYPES.get(device.platform, device.platform),
                command=s.command,
                template=s.template,
            )
            out.append(Result(device.name, s.command, True, text, parsed))
        except ParseError as exc:
            out.append(Result(device.name, s.command, False, text, None, f"parse: {exc}"))
    return out


def run(
    inventory: Inventory,
    commands: CommandSet,
    transports: dict[str, Transport],
    workers: int = 10,
    run_id: str | None = None,
) -> Run:
    r = Run(run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
    jobs: list[tuple[Device, list[CommandSpec], Transport]] = []
    for d in inventory:
        specs = commands.platforms.get(d.platform, [])
        if not specs:
            continue
        t = transports.get(d.platform)
        if t is None:
            r.results += [
                Result(d.name, s.command, False, error="no transport for platform") for s in specs
            ]
            continue
        jobs.append((d, specs, t))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for res in pool.map(lambda j: _one(*j), jobs):
            r.results.extend(res)
    r.results.sort(key=lambda x: (x.command, x.device))
    return r


def write(run_: Run, out_dir: str | Path) -> Path:
    base = Path(out_dir) / run_.run_id
    base.mkdir(parents=True, exist_ok=True)
    tables: dict[str, list[dict[str, Any]]] = {}
    for res in run_.results:
        d = base / res.device
        d.mkdir(exist_ok=True)
        s = slug(res.command)
        if res.raw:
            (d / f"{s}.txt").write_text(res.raw, encoding="utf-8")
        if res.ok and not isinstance(res.parsed, str):
            (d / f"{s}.json").write_text(json.dumps(res.parsed, indent=2), encoding="utf-8")
        if res.ok and isinstance(res.parsed, list):
            tables.setdefault(res.command, []).extend(
                {"device": res.device, **row} for row in res.parsed
            )
    for command, rows in tables.items():
        cols = list(dict.fromkeys(k for row in rows for k in row))
        with (base / f"{slug(command)}.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(
                {k: (json.dumps(v) if isinstance(v, list | dict) else v) for k, v in row.items()}
                for row in rows
            )
    summary = [
        {"device": x.device, "command": x.command, "ok": x.ok, "error": x.error}
        for x in run_.results
    ]
    (base / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return base
