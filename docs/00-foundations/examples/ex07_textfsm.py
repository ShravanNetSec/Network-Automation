"""Chapter 7: turning CLI text into structured data with TextFSM.

In practice you rarely write templates yourself. ntc-templates ships hundreds of them, and
Netmiko's ``use_textfsm=True`` applies them automatically. Writing one by hand once
is still the best way to understand what those templates do.
Run: python docs/00-foundations/examples/ex07_textfsm.py
"""

from __future__ import annotations

import io

import textfsm

OUTPUT = """\
Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet1       10.0.0.1        YES NVRAM  up                    up
GigabitEthernet2       unassigned      YES unset  administratively down down
GigabitEthernet3       10.0.12.1       YES manual up                    down
Loopback0              10.255.0.1      YES manual up                    up
"""

TEMPLATE = r"""Value INTERFACE (\S+)
Value IP_ADDRESS (\S+)
Value STATUS (up|down|administratively down)
Value PROTOCOL (up|down)

Start
  ^Interface\s+IP-Address -> Continue
  ^${INTERFACE}\s+${IP_ADDRESS}\s+\w+\s+\w+\s+${STATUS}\s+${PROTOCOL}\s*$$ -> Record
"""


def parse(output: str) -> list[dict[str, str]]:
    fsm = textfsm.TextFSM(io.StringIO(TEMPLATE))
    rows = fsm.ParseText(output)
    return [dict(zip(fsm.header, row, strict=True)) for row in rows]


def main() -> str:
    rows = parse(OUTPUT)
    # Structured data makes the real question easy: admin-up but protocol-down?
    broken = [r["INTERFACE"] for r in rows if r["STATUS"] == "up" and r["PROTOCOL"] == "down"]
    return f"parsed {len(rows)} interfaces\nup/down (check cabling or the peer): {broken}"


if __name__ == "__main__":
    print(main())
