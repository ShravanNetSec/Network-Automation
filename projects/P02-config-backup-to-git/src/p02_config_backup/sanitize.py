"""Remove secrets and volatile lines before a config goes into Git.

Why: a backup repo is read by many people and copied into CI systems. A config that holds
`enable secret`, SNMP communities, RADIUS keys or PAN-OS password hashes turns the
repo into a credential store. Sanitized configs keep their **structure** (every line is
still there, so diffs stay meaningful) but lose the secret **values**.

Each rule is a regex plus a replacement that keeps the "label" groups and swaps the
value for ``[removed]``.

Trade-off: a sanitized config can't be restored verbatim. Change projects keep their
own *unsanitized* pre-change backups locally (``netauto_common.backup.BackupStore``),
outside Git, for rollback.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from netauto_common.diff import normalise

MASK = "[removed]"  # XML-safe: "<removed>" would itself be parsed as a tag
Rule = tuple[re.Pattern[str], str]


def _r(pattern: str, replacement: str = r"\1" + MASK) -> Rule:
    return re.compile(pattern, re.MULTILINE | re.IGNORECASE), replacement


# Cisco IOS/IOS-XE/NX-OS and Arista EOS share most syntax.
CLI_RULES = [
    _r(r"^(\s*enable (?:secret|password)(?: level \d+)?(?: \d+| sha512)? )\S+"),
    _r(r"^(\s*username \S+ .*?(?:secret|password)(?: \d+| sha512)? )\S+"),
    _r(r"^(\s*snmp-server community )\S+"),
    _r(r"^(\s*snmp-server user \S+ \S+ .*?auth \S+ )\S+"),
    _r(r"^(\s*snmp-server user \S+ \S+ .*?\bpriv \S+(?: \d+)? )\S+"),  # SNMPv3 privacy key
    _r(r"^(\s*(?:tacacs-server|radius-server)\b.*? key(?: \d+)? )\S+"),
    _r(r"^(\s*key(?: \d+)? )\S+\s*$"),  # key under 'tacacs server'/'radius server' blocks
    _r(r"^(\s*neighbor \S+ password(?: \d+)? )\S+"),
    _r(r"^(\s*ip ospf (?:authentication-key|message-digest-key \d+ md5)(?: \d+)? )\S+"),
    _r(r"^(\s*(?:pre-shared-key|crypto isakmp key)(?: \d+)? )\S+"),
    _r(r"^(\s*password(?: \d+)? )\S+"),
    _r(r"^(\s*secret(?: \d+)? )\S+"),
]

ASA_RULES = [
    _r(r"^(\s*(?:enable )?passwd )\S+"),
    _r(r"^(\s*enable password )\S+"),
    _r(r"^(\s*username \S+ password )\S+"),
    _r(r"^(\s*(?:ikev1 |ikev2 (?:local|remote)-authentication )pre-shared-key )\S+"),
    _r(r"^(\s*snmp-server host \S+ \S+ community )\S+"),
    _r(r"^(\s*key )\S+"),
]

JUNOS_RULES = [
    _r(
        r"((?:encrypted-password|secret|authentication-key|pre-shared-key ascii-text|"
        r'community|key) ")[^"]*(")',
        r"\1" + MASK + r"\2",
    ),
]

# PAN-OS XML: mask the text of secret-bearing elements, keep the elements.
PANOS_RULES = [
    _r(
        r"(<(phash|password|secret|private-key|auth-key|authentication-password|privacy-password|"
        r"pre-shared-key|key|community|bind-password)>)[^<]*(</\2>)",
        r"\1" + MASK + r"\3",
    ),
]

FRR_RULES = [
    _r(r"^(\s*(?:enable )?password )\S+"),
    _r(r"^(\s*neighbor \S+ password )\S+"),
    _r(r"^(\s*ip ospf (?:authentication-key|message-digest-key \d+ md5) )\S+"),
]

RULES: dict[str, list[Rule]] = {
    "ios": CLI_RULES,
    "iosxe": CLI_RULES,
    "nxos": CLI_RULES,
    "eos": CLI_RULES,
    "srlinux": CLI_RULES,
    "asa": ASA_RULES,
    "junos": JUNOS_RULES,
    "panos": PANOS_RULES,
    "panorama": PANOS_RULES,
    "frr": FRR_RULES,
}


@dataclass(frozen=True)
class Sanitized:
    text: str
    secrets_masked: int


def pretty_xml(text: str) -> str:
    """One element per line, 2-space indent, so Git diffs point at the changed object.
    Exports from different PAN-OS versions/APIs differ in whitespace; this makes them stable."""
    from defusedxml.minidom import parseString

    pretty = parseString(text.encode("utf-8")).toprettyxml(indent="  ")
    lines = [ln for ln in pretty.splitlines() if ln.strip()]
    return "\n".join(lines[1:] if lines and lines[0].startswith("<?xml") else lines)


def sanitize(platform: str, config: str) -> Sanitized:
    """Normalise (pretty-print XML, drop volatile lines), then mask every known secret."""
    if platform in ("panos", "panorama"):
        config = pretty_xml(config)
    text = "\n".join(normalise(config)).lstrip("\n") + "\n"
    total = 0
    for pattern, replacement in RULES.get(platform, CLI_RULES):
        text, n = pattern.subn(replacement, text)
        total += n
    return Sanitized(text, total)
