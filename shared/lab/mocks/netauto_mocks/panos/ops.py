"""PAN-OS behaviour derived from the config tree: commit validation, policy match,
interface/route views, User-ID tag registrations and Panorama device-group views.

Everything here is pure (config ``Element`` in, data out) so it is unit-tested directly.
It approximates PAN-OS 11.1 closely enough for automation practice; it is not an
emulator. Known simplifications are listed in each function's docstring.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from xml.etree.ElementTree import Element

DEVICE = "localhost.localdomain"

# Predefined objects every PAN-OS device has, so rules may reference them.
PREDEFINED_SERVICES: dict[str, list[tuple[str, str]]] = {
    "service-http": [("tcp", "80,8080")],
    "service-https": [("tcp", "443")],
}
SPECIAL_SERVICES = {"any", "application-default"}
PROTOCOLS = {"6": "tcp", "17": "udp", "tcp": "tcp", "udp": "udp"}


# ------------------------------------------------------------------ tree helpers
def _child(el: Element | None, *path: str) -> Element | None:
    for tag in path:
        if el is None:
            return None
        el = el.find(tag)
    return el


def _entries(el: Element | None) -> list[Element]:
    return [] if el is None else el.findall("entry")


def _entry(el: Element | None, name: str) -> Element | None:
    return next((e for e in _entries(el) if e.get("name") == name), None)


def _members(el: Element | None) -> list[str]:
    if el is None:
        return []
    if el.text and el.text.strip() and not len(el):  # NAT <service>any</service>
        return [el.text.strip()]
    return [(m.text or "").strip() for m in el.findall("member")]


def device_node(config: Element) -> Element | None:
    return _entry(_child(config, "devices"), DEVICE)


def vsys_node(config: Element, vsys: str = "vsys1") -> Element | None:
    return _entry(_child(device_node(config), "vsys"), vsys)


def device_group_node(config: Element, dg: str) -> Element | None:
    return _entry(_child(device_node(config), "device-group"), dg)


def scopes_for(config: Element, location: Element | None) -> list[Element]:
    """Where names resolve, most specific first: the vsys or device-group, then shared."""
    out = [location] if location is not None else []
    shared = config.find("shared")
    if shared is not None:
        out.append(shared)
    return out


def _lookup(scopes: Iterable[Element], kind: str, name: str) -> Element | None:
    for scope in scopes:
        found = _entry(scope.find(kind), name)
        if found is not None:
            return found
    return None


# ------------------------------------------------------------------ addresses
Interval = tuple[int, int]


def literal_interval(value: str) -> Interval | None:
    """``10.1.1.1``, ``10.0.0.0/8`` or ``10.0.0.1-10.0.0.9`` -> (first, last) as ints."""
    try:
        if "-" in value:
            a, b = (ipaddress.IPv4Address(x.strip()) for x in value.split("-", 1))
            return int(a), int(b)
        net = ipaddress.IPv4Network(value, strict=False)
        return int(net.network_address), int(net.broadcast_address)
    except ValueError:
        return None


@dataclass
class Registry:
    """User-ID IP-to-tag registrations (what dynamic address groups match on)."""

    tags: dict[str, set[str]] = field(default_factory=dict)  # ip -> tags

    def register(self, ip: str, tags: Iterable[str]) -> None:
        self.tags.setdefault(ip, set()).update(t for t in tags if t)

    def unregister(self, ip: str, tags: Iterable[str]) -> None:
        current = self.tags.get(ip)
        if current is None:
            return
        wanted = set(tags)
        current.difference_update(wanted or current)
        if not current:
            del self.tags[ip]

    def matching(self, tag_filter: str) -> list[str]:
        return sorted(ip for ip, tags in self.tags.items() if dag_filter_matches(tag_filter, tags))


_FILTER_TOKEN = re.compile(r"'([^']*)'|\b(and|or)\b", re.IGNORECASE)


def dag_filter_matches(tag_filter: str, tags: set[str]) -> bool:
    """Dynamic address group filters: ``'a'``, ``'a' and 'b'``, ``'a' or 'b'``.

    Mixed and/or without parentheses is evaluated left to right (PAN-OS requires
    parentheses there; the mock is lenient).
    """
    result: bool | None = None
    op = "or"
    for m in _FILTER_TOKEN.finditer(tag_filter):
        if m.group(2):
            op = m.group(2).lower()
            continue
        hit = m.group(1) in tags
        result = hit if result is None else (result and hit if op == "and" else result or hit)
    return bool(result)


def resolve_address(
    name: str, scopes: list[Element], registry: Registry, _seen: frozenset[str] = frozenset()
) -> list[Interval] | None:
    """IP intervals a rule member covers; None when it cannot be known (FQDN, EDL)."""
    if name == "any":
        return [(0, 2**32 - 1)]
    lit = literal_interval(name)
    if lit is not None:
        return [lit]
    if name in _seen:
        return []
    addr = _lookup(scopes, "address", name)
    if addr is not None:
        for tag in ("ip-netmask", "ip-range"):
            value = _child(addr, tag)
            if value is not None and value.text:
                iv = literal_interval(value.text.strip())
                return [iv] if iv else []
        return None  # fqdn / ip-wildcard: not resolvable offline
    group = _lookup(scopes, "address-group", name)
    if group is not None:
        static = _child(group, "static")
        if static is not None:
            out: list[Interval] = []
            for member in _members(static):
                sub = resolve_address(member, scopes, registry, _seen | {name})
                if sub is None:
                    return None
                out += sub
            return out
        flt = _child(group, "dynamic", "filter")
        ips = registry.matching(flt.text or "") if flt is not None else []
        return [(n, n) for n in (int(ipaddress.IPv4Address(ip)) for ip in ips)]
    return None  # external-list or unknown


def address_exists(name: str, scopes: list[Element]) -> bool:
    if name == "any" or literal_interval(name) is not None:
        return True
    return any(
        _lookup(scopes, kind, name) is not None
        for kind in ("address", "address-group", "external-list")
    )


def service_exists(name: str, scopes: list[Element]) -> bool:
    if name in SPECIAL_SERVICES or name in PREDEFINED_SERVICES:
        return True
    return any(_lookup(scopes, kind, name) is not None for kind in ("service", "service-group"))


# ------------------------------------------------------------------ commit validation
RULEBASES = (
    ("rulebase", "security"),
    ("rulebase", "nat"),
    ("pre-rulebase", "security"),
    ("pre-rulebase", "nat"),
    ("post-rulebase", "security"),
    ("post-rulebase", "nat"),
)


def _rule_errors(
    prefix: str, rule: Element, scopes: list[Element], zones: set[str] | None
) -> Iterator[str]:
    where = f"{prefix} -> {rule.get('name')}"
    for field_ in ("source", "destination"):
        for m in _members(rule.find(field_)):
            if not address_exists(m, scopes):
                yield f"{where} -> {field_} '{m}' is not a valid reference"
    for m in _members(rule.find("service")):
        if not service_exists(m, scopes):
            yield f"{where} -> service '{m}' is not a valid reference"
    if zones is not None:
        for field_ in ("from", "to"):
            for m in _members(rule.find(field_)):
                if m != "any" and m not in zones:
                    yield f"{where} -> {field_} '{m}' is not a valid reference"
    translated = rule.find("destination-translation/translated-address")
    if translated is not None and translated.text and not address_exists(translated.text, scopes):
        target = f"destination-translation -> translated-address '{translated.text}'"
        yield f"{where} -> {target} is not a valid reference"


def _location_errors(
    label: str, location: Element, scopes: list[Element], zones: set[str] | None
) -> list[str]:
    errors: list[str] = []
    for base, kind in RULEBASES:
        rules = _child(location, base, kind, "rules")
        bad = []
        for rule in _entries(rules):
            bad += list(_rule_errors(f"{label}{base} -> {kind} -> rules", rule, scopes, zones))
        if bad:
            errors += [*bad, f"{label}{base} -> {kind} -> rules is invalid"]
    for group in _entries(location.find("address-group")):
        for m in _members(_child(group, "static")):
            if not address_exists(m, scopes):
                where = f"{label}address-group -> {group.get('name')}"
                errors.append(f"{where} -> static '{m}' is not a valid reference")
    return errors


def validate(config: Element) -> list[str]:
    """Reference checks PAN-OS runs at commit. Empty list means the commit can succeed.

    Checks rule source/destination/service references, NAT translated addresses,
    static address-group members and, on a firewall, rule zones. Applications,
    profiles and users are not checked (there is no App-ID database in the mock).
    """
    errors: list[str] = []
    for vsys in _entries(_child(device_node(config), "vsys")):
        zones = {z.get("name", "") for z in _entries(vsys.find("zone"))}
        errors += _location_errors("", vsys, scopes_for(config, vsys), zones)
    for dg in _entries(_child(device_node(config), "device-group")):
        # Panorama cannot check zones: they live in templates, not device groups.
        errors += _location_errors(
            f"device-group -> {dg.get('name')} -> ", dg, scopes_for(config, dg), None
        )
    return errors


# ------------------------------------------------------------------ test security-policy-match
@dataclass
class Flow:
    from_zone: str = ""
    to_zone: str = ""
    source: str = ""
    destination: str = ""
    protocol: str = ""  # "6", "17" or ""
    port: int | None = None
    application: str = ""


def _ip_in(ip: str, intervals: list[Interval] | None) -> bool:
    if intervals is None:
        return False  # FQDN / EDL: unknown offline, so it does not match
    n = int(ipaddress.IPv4Address(ip))
    return any(a <= n <= b for a, b in intervals)


def _port_in(spec: str, port: int) -> bool:
    for raw in spec.split(","):
        part = raw.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            if int(lo) <= port <= int(hi):
                return True
        elif part.isdigit() and int(part) == port:
            return True
    return False


def _service_ports(
    name: str, scopes: list[Element], seen: frozenset[str] = frozenset()
) -> list[tuple[str, str]]:
    if name in PREDEFINED_SERVICES:
        return PREDEFINED_SERVICES[name]
    svc = _lookup(scopes, "service", name)
    if svc is not None:
        out = []
        for proto in ("tcp", "udp"):
            port = _child(svc, "protocol", proto, "port")
            if port is not None and port.text:
                out.append((proto, port.text))
        return out
    group = _lookup(scopes, "service-group", name)
    if group is not None and name not in seen:
        return [
            p
            for m in _members(_child(group, "members"))
            for p in _service_ports(m, scopes, seen | {name})
        ]
    return []


def _service_matches(members: list[str], flow: Flow, scopes: list[Element]) -> bool:
    if not members or "any" in members or "application-default" in members:
        return True  # application-default: the mock has no App-ID default ports
    if flow.port is None:
        return True
    proto = PROTOCOLS.get(flow.protocol, "")
    return any(
        (not proto or p == proto) and _port_in(spec, flow.port)
        for m in members
        for p, spec in _service_ports(m, scopes)
    )


def policy_match(
    config: Element, flow: Flow, registry: Registry, vsys: str = "vsys1"
) -> tuple[int, Element | None]:
    """First security rule matching ``flow`` -> (1-based index, rule), or (0, None).

    Disabled rules are skipped. A field left out of the test matches any rule value,
    as on PAN-OS.
    """
    loc = vsys_node(config, vsys)
    if loc is None:
        return 0, None
    scopes = scopes_for(config, loc)
    rules = _entries(_child(loc, "rulebase", "security", "rules"))
    for idx, rule in enumerate(rules, start=1):
        disabled = rule.find("disabled")
        if disabled is not None and (disabled.text or "").strip() == "yes":
            continue
        checks = [
            (flow.from_zone, _members(rule.find("from"))),
            (flow.to_zone, _members(rule.find("to"))),
        ]
        if any(v and "any" not in ms and v not in ms for v, ms in checks):
            continue
        ok = True
        for value, field_ in ((flow.source, "source"), (flow.destination, "destination")):
            members = _members(rule.find(field_))
            if value and "any" not in members:
                ok = ok and any(
                    _ip_in(value, resolve_address(m, scopes, registry)) for m in members
                )
        apps = _members(rule.find("application"))
        if flow.application and apps and "any" not in apps and flow.application not in apps:
            ok = False
        if ok and _service_matches(_members(rule.find("service")), flow, scopes):
            return idx, rule
    return 0, None


def rule_summary(rule: Element) -> dict[str, str]:
    """The fields ``test security-policy-match`` prints for a rule."""
    out: dict[str, str] = {}
    for field_ in ("from", "to", "source", "destination", "source-user", "application", "service"):
        out[field_] = ";".join(_members(rule.find(field_))) or "any"
    action = rule.find("action")
    out["action"] = (action.text or "allow") if action is not None else "allow"
    return out


# ------------------------------------------------------------------ interfaces and routes
@dataclass
class Interface:
    name: str
    ip: str
    zone: str
    vr: str
    comment: str


def interfaces(config: Element) -> list[Interface]:
    dev = device_node(config)
    zone_of: dict[str, str] = {}
    for vsys in _entries(_child(dev, "vsys")):
        for zone in _entries(vsys.find("zone")):
            for m in _members(_child(zone, "network", "layer3")):
                zone_of[m] = zone.get("name", "")
    vr_of: dict[str, str] = {}
    for vr in _entries(_child(dev, "network", "virtual-router")):
        for m in _members(vr.find("interface")):
            vr_of[m] = vr.get("name", "")
    out = []
    for eth in _entries(_child(dev, "network", "interface", "ethernet")):
        name = eth.get("name", "")
        ips = [e.get("name", "") for e in _entries(_child(eth, "layer3", "ip"))]
        comment = eth.find("comment")
        out.append(
            Interface(
                name,
                ips[0] if ips else "N/A",
                zone_of.get(name, ""),
                vr_of.get(name, ""),
                (comment.text or "") if comment is not None else "",
            )
        )
    return out


@dataclass
class Route:
    vr: str
    destination: str
    nexthop: str
    interface: str
    metric: str
    flags: str  # PAN-OS flag letters: A active, C connected, H host, S static


def routes(config: Element) -> list[Route]:
    """Connected, local-host and static routes per virtual router (no dynamic routing)."""
    dev = device_node(config)
    ifaces = {i.name: i for i in interfaces(config)}
    out: list[Route] = []
    for vr in _entries(_child(dev, "network", "virtual-router")):
        vr_name = vr.get("name", "")
        for member in _members(vr.find("interface")):
            iface = ifaces.get(member)
            if iface is None or iface.ip == "N/A":
                continue
            net = ipaddress.IPv4Interface(iface.ip)
            out.append(Route(vr_name, str(net.network), "0.0.0.0", member, "0", "A C"))
            out.append(Route(vr_name, f"{net.ip}/32", "0.0.0.0", member, "0", "A H"))
        for sr in _entries(_child(vr, "routing-table", "ip", "static-route")):
            dest = _child(sr, "destination")
            hop = _child(sr, "nexthop", "ip-address")
            iface_el = _child(sr, "interface")
            metric = _child(sr, "metric")
            out.append(
                Route(
                    vr_name,
                    (dest.text or "") if dest is not None else "",
                    (hop.text or "") if hop is not None else "discard",
                    (iface_el.text or "") if iface_el is not None else "",
                    (metric.text or "10") if metric is not None else "10",
                    "A S",
                )
            )
    return out


# ------------------------------------------------------------------ Panorama views
def device_groups(config: Element) -> list[tuple[str, list[str]]]:
    return [
        (dg.get("name", ""), [d.get("name", "") for d in _entries(dg.find("devices"))])
        for dg in _entries(_child(device_node(config), "device-group"))
    ]


def template_stacks(config: Element) -> list[tuple[str, list[str], list[str]]]:
    """(stack, templates, device serials) for each template stack."""
    return [
        (
            ts.get("name", ""),
            _members(ts.find("templates")),
            [d.get("name", "") for d in _entries(ts.find("devices"))],
        )
        for ts in _entries(_child(device_node(config), "template-stack"))
    ]


def templates(config: Element) -> list[str]:
    return [t.get("name", "") for t in _entries(_child(device_node(config), "template"))]
