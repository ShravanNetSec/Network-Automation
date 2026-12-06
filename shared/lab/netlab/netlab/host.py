"""Run lab commands on the Linux side, whether netlab itself runs on Windows or in WSL.

containerlab, Docker Engine and KVM live in WSL2. From Windows every command is sent
through ``wsl -d <distro> -u root --``; inside Linux, containerlab runs through sudo
when we are not root. Paths are translated (D:\\x -> /mnt/d/x) on the way.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

DISTRO_ENV = "NETLAB_WSL_DISTRO"
DEFAULT_DISTRO = "Ubuntu"
VRNETLAB_ENV = "NETLAB_VRNETLAB_DIR"
DEFAULT_VRNETLAB = "/opt/vrnetlab"
# containerlab's per-lab runtime folders (clab-<lab>/) must be on a Linux filesystem:
# on /mnt/<drive> (Windows NTFS) chmod fails and SR Linux, cEOS etc. refuse to start.
LABDIR_BASE = "/var/lib/netlab"


class HostError(RuntimeError):
    """A command on the lab host failed or the host is not set up."""


def on_windows() -> bool:
    return os.name == "nt"


def distro() -> str:
    return os.environ.get(DISTRO_ENV, DEFAULT_DISTRO)


def vrnetlab_dir() -> str:
    return os.environ.get(VRNETLAB_ENV, DEFAULT_VRNETLAB)


def to_linux_path(path: Path | str) -> str:
    r"""``D:\a\b`` -> ``/mnt/d/a/b`` on Windows; unchanged on Linux."""
    text = str(path)
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", text)
    if not m:
        return text.replace("\\", "/")
    drive, rest = m.group(1).lower(), PureWindowsPath(m.group(2)).as_posix()
    return f"/mnt/{drive}/{rest}" if rest and rest != "." else f"/mnt/{drive}"


@dataclass
class Result:
    code: int
    out: str
    err: str


def _prefix(root: bool) -> list[str]:
    if on_windows():
        p = ["wsl", "-d", distro()]
        if root:
            p += ["-u", "root"]
        return [*p, "--"]
    if root and hasattr(os, "geteuid") and os.geteuid() != 0:
        return ["sudo"]
    return []


def run(
    cmd: Sequence[str],
    *,
    root: bool = True,
    check: bool = True,
    capture: bool = True,
    timeout: float | None = None,
) -> Result:
    """Run ``cmd`` on the lab host. ``capture=False`` streams output to this terminal."""
    full = [*_prefix(root), *cmd]
    if on_windows() and not shutil.which("wsl"):
        raise HostError("wsl.exe not found: install WSL2 (see docs/lab-platform.md)")
    try:
        proc = subprocess.run(  # noqa: S603 - argv list, no shell
            full,
            capture_output=capture,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise HostError(f"cannot run {full[0]}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise HostError(f"timed out after {timeout}s: {' '.join(cmd)}") from exc
    res = Result(proc.returncode, proc.stdout or "", proc.stderr or "")
    if check and res.code != 0:
        detail = (res.err or res.out).strip().splitlines()[-5:]
        raise HostError(f"failed ({res.code}): {' '.join(cmd)}\n" + "\n".join(detail))
    return res


def stream(
    cmd: Sequence[str], on_line: Callable[[str], None], *, root: bool = True, check: bool = True
) -> int:
    """Run ``cmd`` on the lab host, handing each output line (stdout+stderr) to ``on_line``."""
    full = [*_prefix(root), *cmd]
    if on_windows() and not shutil.which("wsl"):
        raise HostError("wsl.exe not found: install WSL2 (see docs/lab-platform.md)")
    try:
        proc = subprocess.Popen(  # noqa: S603 - argv list, no shell
            full,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as exc:
        raise HostError(f"cannot run {full[0]}: {exc}") from exc
    assert proc.stdout is not None
    tail: list[str] = []
    for raw in proc.stdout:
        line = ANSI_RE.sub("", raw.rstrip("\r\n"))
        tail = [*tail[-4:], line]
        on_line(line)
    code = proc.wait()
    if check and code != 0:
        raise HostError(f"failed ({code}): {' '.join(cmd)}\n" + "\n".join(tail))
    return code


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def console_argv(container: str, cli: Sequence[str], rows: int, cols: int) -> list[str]:
    """argv for an interactive console on a lab node, with a real terminal on the Linux side.

    ``script`` allocates the pseudo-terminal (Python cannot on Windows), sized to the browser.
    """
    if not re.fullmatch(r"clab-[a-z0-9-]+", container):
        raise HostError(f"not a lab container: {container!r}")
    rows, cols = max(5, min(rows, 300)), max(20, min(cols, 500))
    command = " ".join(shlex.quote(c) for c in ["docker", "exec", "-it", container, *cli])
    inner = f"stty rows {rows} cols {cols}; exec {command}"
    return [*_prefix(True), "script", "-qfec", inner, "/dev/null"]


def keep_wsl_awake() -> subprocess.Popen[bytes] | None:
    """Hold a WSL session open so Windows does not stop the idle VM (and every lab with it).

    WSL shuts its VM down about a minute after the last ``wsl`` process exits, whatever runs
    inside. ``vmIdleTimeout=-1`` in .wslconfig (setup-host.ps1) fixes that for good; this
    covers the portal's lifetime either way. Returns None off Windows.
    """
    if not on_windows() or not shutil.which("wsl"):
        return None
    return subprocess.Popen(  # noqa: S603 - fixed argv
        ["wsl", "-d", distro(), "--", "sleep", "infinity"],  # noqa: S607 - wsl.exe from PATH
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def clab(*args: str, **kw: object) -> Result:
    """Run containerlab with its runtime folders kept on the Linux filesystem."""
    return run(["env", f"CLAB_LABDIR_BASE={LABDIR_BASE}", "containerlab", *args], **kw)  # type: ignore[arg-type]


def sh(script: str, **kw: object) -> Result:
    """Run a bash snippet on the lab host."""
    return run(["bash", "-lc", script], **kw)  # type: ignore[arg-type]


def available_memory_mb() -> int | None:
    """MemAvailable on the lab host (the WSL2 VM), or None when it cannot be read."""
    try:
        res = run(["cat", "/proc/meminfo"], root=False, timeout=30)
    except HostError:
        return None
    return parse_meminfo(res.out)


def parse_meminfo(text: str) -> int | None:
    m = re.search(r"^MemAvailable:\s+(\d+)\s+kB", text, re.MULTILINE)
    return int(m.group(1)) // 1024 if m else None


def local_images() -> set[str]:
    """``repo:tag`` of every image the lab host's Docker Engine has."""
    res = run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], timeout=60)
    return {line.strip() for line in res.out.splitlines() if line.strip()}
