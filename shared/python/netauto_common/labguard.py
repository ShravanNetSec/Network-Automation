"""Lab guard: the library may only talk to lab/mock targets.

Rule 1.1 of the library says *never connect to a real device*. This module
enforces that rule in code rather than relying on discipline:

* Allowed by default: loopback, RFC1918, RFC6598 (CGNAT, used by
  containerlab), the documentation ranges (RFC5737/RFC3849), unique-local
  IPv6, link-local, and hostnames ending in ``.lab``, ``.test``,
  ``.localhost``, ``.example`` or that are plain ``localhost``. Docker
  service names with no dot (e.g. ``mock-panos``) are allowed too.
* Anything else raises :class:`NonLabTargetError`.

When you deploy a project to your own lab or production, you opt out explicitly with
``NETAUTO_ALLOW_NONLAB=I_UNDERSTAND`` (an exact value, so it can't be set by accident).
RFC1918 being allowed does not make a target a lab. Production networks also use
RFC1918, so this is a seatbelt, not a guarantee.
"""

from __future__ import annotations

import ipaddress
import os
from urllib.parse import urlparse

OVERRIDE_ENV = "NETAUTO_ALLOW_NONLAB"
OVERRIDE_VALUE = "I_UNDERSTAND"

_LAB_NETWORKS = [
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "192.0.2.0/24",
        "198.51.100.0/24",
        "203.0.113.0/24",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
        "2001:db8::/32",
    )
]
_LAB_SUFFIXES = (".lab", ".test", ".localhost", ".example", ".invalid")


class NonLabTargetError(ValueError):
    """Raised when code tries to reach something that does not look like a lab.

    Subclasses ValueError so pydantic validators surface it as a validation error."""


def override_enabled() -> bool:
    return os.environ.get(OVERRIDE_ENV) == OVERRIDE_VALUE


def _host_from(target: str) -> str:
    if "://" in target:
        host = urlparse(target).hostname or ""
    else:
        host = target
        if host.startswith("[") and "]" in host:  # [v6]:port
            host = host[1 : host.index("]")]
        elif host.count(":") == 1:  # host:port
            host = host.split(":", 1)[0]
    return host.strip().lower().rstrip(".")


def is_lab_target(target: str) -> bool:
    """Return True if *target* (IP, hostname, host:port or URL) is lab-safe."""
    host = _host_from(target)
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if host == "localhost" or host.endswith(_LAB_SUFFIXES):
            return True
        # bare docker/containerlab service names such as "mock-panos" or "clab-core-r1"
        return "." not in host
    return any(ip in net for net in _LAB_NETWORKS)


def assert_lab_target(target: str) -> None:
    """Raise :class:`NonLabTargetError` unless *target* is lab-safe or overridden."""
    if is_lab_target(target) or override_enabled():
        return
    raise NonLabTargetError(
        f"Refusing to connect to {target!r}: it is not a lab/mock address. "
        f"Set {OVERRIDE_ENV}={OVERRIDE_VALUE} only when you deliberately target "
        "your own lab or production equipment."
    )
