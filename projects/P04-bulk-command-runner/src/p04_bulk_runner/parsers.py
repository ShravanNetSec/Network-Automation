"""Turn raw command output into structured data.

| parser  | when to use | engine |
|---------|-------------|--------|
| json    | the device can emit JSON (`| json`, FRR `... json`, NX-OS, EOS) | stdlib |
| textfsm | common commands with an ntc-templates template | ntc_templates.parse |
| ttp     | config blocks / custom output; template looks like the output | ttp |
| genie   | Cisco, nested output, schema-validated (Linux/macOS only) | pyATS Genie |
| raw     | keep the text | — |

Every parser returns a list of dicts (rows) or a dict, and raises :class:`ParseError`
when the output doesn't match. An empty result is reported, never silently accepted.
"""

from __future__ import annotations

import json
from typing import Any

Parsed = list[dict[str, Any]] | dict[str, Any] | str


class ParseError(ValueError):
    pass


class ParserUnavailableError(ParseError):
    pass


def parse_json(raw: str) -> Parsed:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ParseError(f"not JSON: {exc}") from exc
    if not isinstance(data, list | dict):
        raise ParseError("JSON is not an object or array")
    return data


def parse_textfsm(raw: str, platform: str, command: str) -> Parsed:
    from ntc_templates.parse import parse_output

    try:
        rows = parse_output(platform=platform, command=command, data=raw)
    except Exception as exc:  # ntc_templates raises a generic Exception when no template matches
        raise ParseError(f"textfsm: {exc}") from exc
    if not rows:
        raise ParseError("textfsm: template matched no rows (format change? wrong platform?)")
    return [dict(r) for r in rows]


def parse_ttp(raw: str, template: str) -> Parsed:
    from ttp import ttp

    parser = ttp(data=raw, template=template)
    parser.parse()
    result = parser.result(structure="flat_list")
    # flat_list → [{"<group name>": [row, row, ...]}]: flatten the group lists into rows
    rows: list[dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, dict):
            continue
        for value in item.values():
            if isinstance(value, list):
                rows.extend(v for v in value if isinstance(v, dict))
            elif isinstance(value, dict):
                rows.append(value)
    if not rows:
        raise ParseError("ttp: template matched nothing")
    return rows


def parse_genie(raw: str, platform: str, command: str) -> Parsed:
    try:
        from genie.conf.base import Device
    except ImportError as exc:  # Genie/pyATS: Linux and macOS only
        raise ParserUnavailableError(
            "genie not installed (pip install 'pyats[library]' on Linux/macOS)"
        ) from exc
    os_name = {"cisco_ios": "ios", "cisco_xe": "iosxe", "cisco_nxos": "nxos"}.get(
        platform, platform
    )
    dev = Device("offline", os=os_name)
    dev.custom.setdefault("abstraction", {})["order"] = ["os"]
    result: dict[str, Any] = dev.parse(command, output=raw)
    return result


def parse(
    parser: str, raw: str, *, netmiko_platform: str, command: str, template: str | None = None
) -> Parsed:
    if parser == "raw":
        return raw
    if parser == "json":
        return parse_json(raw)
    if parser == "textfsm":
        return parse_textfsm(raw, netmiko_platform, command)
    if parser == "ttp":
        if not template:
            raise ParseError("ttp parser needs a template")
        return parse_ttp(raw, template)
    if parser == "genie":
        return parse_genie(raw, netmiko_platform, command)
    raise ParseError(f"unknown parser {parser!r}")
