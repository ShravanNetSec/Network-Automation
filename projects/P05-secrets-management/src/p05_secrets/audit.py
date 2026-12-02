"""Report-only audit of a repository for secret-handling mistakes.

Complements gitleaks/detect-secrets (which look for secret *values*). This looks for
*practices*, the mistakes a learner makes with Ansible Vault and env files:

* ``env-file`` (high): a real ``.env`` / ``*.env`` file (only ``*.env.example`` belongs in Git)
* ``private-key`` (high): PEM private-key material
* ``unencrypted-vault`` (high): ``vault*.yml`` in a vars location without ``$ANSIBLE_VAULT;``
* ``plaintext-var`` (medium): ``password:``/``secret:``/``token:``/``api_key:`` with a literal
  value in group_vars / host_vars / inventory / vars
* ``gitignore-env`` (low): ``.gitignore`` doesn't ignore ``.env``

It never modifies anything. Values are never printed, only file:line.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "site",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    "collections",
    ".local",
}
PEM = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----")
SECRET_KEY = re.compile(
    r"^\s*([A-Za-z0-9_]*(?:password|passwd|secret|token|api_key|apikey)[A-Za-z0-9_]*)"
    r"\s*:\s*(.+?)\s*$",
    re.IGNORECASE,
)
SAFE_VALUE = re.compile(
    r"""^(?:["']?\{\{.*\}\}["']?|!vault\b.*|""|''|~|null|CHANGE_ME.*|<.*>)$""", re.IGNORECASE
)


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    severity: str
    detail: str


def _git_files(root: Path) -> list[Path] | None:
    """In a Git repo, audit what could be committed: tracked + untracked-but-not-ignored.
    A gitignored local .env on disk is correct practice, not a finding."""
    git = shutil.which("git")
    if git is None or not (root / ".git").exists():
        return None
    proc = subprocess.run(  # noqa: S603 - fixed argv
        [git, "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    names = [n for n in proc.stdout.decode("utf-8", "replace").split("\0") if n]
    return sorted(root / n for n in names if (root / n).is_file())


def _files(root: Path) -> list[Path]:
    from_git = _git_files(root)
    if from_git is not None:
        return from_git
    return sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and not (SKIP_DIRS & set(p.relative_to(root).parts))
    )


def _is_vars_file(rel: str) -> bool:
    """Places Ansible loads variables from: group_vars/, host_vars/, inventory/, roles' vars/."""
    parts = rel.replace("\\", "/").split("/")
    return any(
        x in parts for x in ("group_vars", "host_vars", "inventory", "vars")
    ) and rel.endswith((".yml", ".yaml"))


def audit(root: str | Path) -> list[Finding]:
    base = Path(root)
    findings: list[Finding] = []
    for f in _files(base):
        rel = f.relative_to(base).as_posix()
        name = f.name
        if (name == ".env" or name.endswith(".env")) and not name.endswith(".env.example"):
            findings.append(Finding(rel, 0, "env-file", "high", "real env file in the tree"))
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if PEM.search(text):
            findings.append(Finding(rel, 0, "private-key", "high", "PEM private key material"))
        # only where Ansible reads vars: a HashiCorp Vault compose file is not Ansible Vault
        if (
            re.match(r"^vault[\w.-]*\.ya?ml$", name)
            and _is_vars_file(rel)
            and not text.startswith("$ANSIBLE_VAULT;")
        ):
            findings.append(
                Finding(
                    rel,
                    1,
                    "unencrypted-vault",
                    "high",
                    "named like a vault file but not encrypted (ansible-vault encrypt it)",
                )
            )
        elif _is_vars_file(rel) and not text.startswith("$ANSIBLE_VAULT;"):
            for i, line in enumerate(text.splitlines(), 1):
                m = SECRET_KEY.match(line)
                if (
                    m
                    and not SAFE_VALUE.match(m.group(2))
                    and not m.group(2).startswith(("lookup(", "{{"))
                ):
                    if m.group(1).lower().endswith(("_env", "_file", "_path")):
                        continue  # the NAME of an env var / file, not a secret
                    findings.append(
                        Finding(
                            rel,
                            i,
                            "plaintext-var",
                            "medium",
                            f"literal value for '{m.group(1)}' (use !vault or a lookup)",
                        )
                    )
    gi = base / ".gitignore"
    if gi.exists() and not re.search(
        r"(?m)^\s*(?:\*?\.env|\.env\*?)\s*$", gi.read_text(encoding="utf-8")
    ):
        findings.append(Finding(".gitignore", 0, "gitignore-env", "low", ".env is not ignored"))
    return findings
