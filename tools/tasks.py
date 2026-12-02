"""Cross-platform task runner, the same targets as the Makefile, for Windows.

    python -m tools.tasks setup | lint | test | docs | mermaid | index | lab-up | lab-down | ci

Ansible linting needs a Linux control node. On Windows ``lint`` runs it in a
Docker container (``ansible-lint`` target) when Docker is available.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
ANSIBLE_LINT_IMAGE = "python:3.11.11-slim-bookworm"


def run(cmd: Sequence[str], **kw: object) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(list(cmd), cwd=ROOT, check=True, **kw)  # type: ignore[call-overload]  # noqa: S603


def setup() -> None:
    run([PY, "-m", "pip", "install", "-e", ".[dev,docs]"])
    run([PY, "-m", "pre_commit", "install"])


def lint() -> None:
    run([PY, "-m", "ruff", "check", "."])
    run([PY, "-m", "black", "--check", "."])
    run([PY, "-m", "mypy"])
    run([PY, "-m", "yamllint", "-s", "."])
    run([PY, "-m", "tools.check_mermaid"])
    run([PY, "-m", "tools.build_index", "--check"])


def ansible_lint() -> None:
    if shutil.which("ansible-lint"):
        run(["ansible-lint", "shared/ansible"])
        return
    if not shutil.which("docker"):
        print("skip: neither ansible-lint nor docker available")
        return
    script = (
        "pip install -q ansible-core==2.17.7 ansible-lint==24.10.0 && "
        "cd shared/ansible && "
        # Windows bind mounts look world-writable, so ansible ignores a cwd ansible.cfg
        "export ANSIBLE_CONFIG=/repo/shared/ansible/ansible.cfg && "
        "ansible-galaxy collection install -r requirements.yml -p collections >/dev/null && "
        # explicit paths: without git in the image, `.` is not expanded into files
        "ansible-lint --offline -c ../../.ansible-lint playbooks/ roles/* inventory/ && "
        "ansible-playbook --syntax-check playbooks/safe_change_example.yml"
    )
    run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{ROOT}:/repo",
            "-w",
            "/repo",
            ANSIBLE_LINT_IMAGE,
            "sh",
            "-c",
            script,
        ]
    )


def test() -> None:
    run([PY, "-m", "pytest", "--cov", "--cov-report=term-missing"])


def index() -> None:
    run([PY, "-m", "tools.build_index"])


def docs() -> None:
    run([PY, "-m", "tools.sync_docs"])
    run([PY, "-m", "mkdocs", "build", "--strict"])


def mermaid() -> None:
    run([PY, "-m", "tools.check_mermaid", "--mmdc"])


def lab_up() -> None:
    run(["docker", "compose", "-f", "shared/lab/compose/mocks.yml", "up", "-d", "--build"])


def lab_down() -> None:
    run(["docker", "compose", "-f", "shared/lab/compose/mocks.yml", "down"])


def ci() -> None:
    lint()
    test()
    docs()


TASKS = {
    "setup": setup,
    "lint": lint,
    "ansible-lint": ansible_lint,
    "test": test,
    "index": index,
    "docs": docs,
    "mermaid": mermaid,
    "lab-up": lab_up,
    "lab-down": lab_down,
    "ci": ci,
}


def main(argv: list[str] | None = None) -> int:
    names = argv if argv is not None else sys.argv[1:]
    if not names or any(n not in TASKS for n in names):
        print(f"usage: python -m tools.tasks [{' | '.join(TASKS)}] ...")
        return 2
    os.environ.setdefault("PYTHONUTF8", "1")
    for n in names:
        TASKS[n]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
