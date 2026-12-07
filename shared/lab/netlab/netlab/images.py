"""Resolve which Docker image each device uses, and build images from vendor files.

You download vendor files (qcow2, IOL binaries, cEOS tarballs) with your own accounts.
``netlab image-build`` turns one into a local Docker image with vrnetlab or
``docker import`` and records the resulting tag in ``.local/netlab/images.yml``.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from . import host
from .models import Catalog, Device


def overrides_path(state_dir: Path) -> Path:
    return state_dir / "images.yml"


def load_overrides(state_dir: Path) -> dict[str, str]:
    p = overrides_path(state_dir)
    if not p.exists():
        return {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {str(k): str(v) for k, v in data.items()}


def save_override(state_dir: Path, device_id: str, image: str) -> None:
    data = load_overrides(state_dir)
    data[device_id] = image
    state_dir.mkdir(parents=True, exist_ok=True)
    overrides_path(state_dir).write_text(
        "# written by `netlab image-build`; edit freely\n" + yaml.safe_dump(data, sort_keys=True),
        encoding="utf-8",
    )


def _version_key(tag: str) -> list[tuple[int, object]]:
    return [(0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"[.\-_]", tag)]


def resolve(dev_id: str, dev: Device, local: set[str], overrides: dict[str, str]) -> str:
    if dev_id in overrides:
        return overrides[dev_id]
    tags = [
        img.split(":", 1)[1]
        for img in local
        if img.rsplit(":", 1)[0] == dev.image_repo and ":" in img
    ]
    tags = [t for t in tags if t != "<none>" and dev.tag_matches(t)]
    if tags:
        return f"{dev.image_repo}:{max(tags, key=_version_key)}"
    return dev.default_image


def resolve_all(catalog: Catalog, local: set[str], overrides: dict[str, str]) -> dict[str, str]:
    return {i: resolve(i, d, local, overrides) for i, d in catalog.devices.items()}


def is_present(image: str, dev: Device, local: set[str]) -> bool:
    """Public images count as present: containerlab pulls them on deploy."""
    return image in local or dev.build.method == "pull"


def build(
    dev_id: str, dev: Device, vendor_file: Path | None, repo_root: Path, state_dir: Path
) -> str:
    """Build a local image from ``vendor_file``; returns the image name it produced.

    ``repo`` images are built from this repository and need no vendor file.
    """
    method = dev.build.method
    if method == "pull":
        raise host.HostError(f"{dev_id} is a public image; nothing to build")
    if method == "repo":
        compose = host.to_linux_path(repo_root / dev.build.dir)
        host.run(["docker", "compose", "-f", compose, "build"], capture=False)
        return dev.default_image
    if vendor_file is None or not vendor_file.is_file():
        raise host.HostError(
            f"{dev_id} needs the downloaded vendor file: {vendor_file or 'none given'}"
        )
    src = host.to_linux_path(vendor_file.resolve())
    if method == "docker-import":
        tag = _ceos_tag(vendor_file.name) or dev.default_tag
        image = f"{dev.image_repo}:{tag}"
        host.run(["docker", "import", src, image], capture=False)
        save_override(state_dir, dev_id, image)
        return image
    # vrnetlab: copy the file next to the Makefile and run it, then pick up the new tag
    workdir = f"{host.vrnetlab_dir()}/{dev.build.dir}"
    host.sh(f"test -f {workdir}/Makefile || {{ echo 'vrnetlab missing: {workdir}'; exit 1; }}")
    before = host.local_images()
    host.run(["cp", src, f"{workdir}/"])
    host.sh(f"cd {workdir} && make docker-image", capture=False)
    after = host.local_images()
    new = sorted(
        i
        for i in after - before
        if i.rsplit(":", 1)[0] == dev.image_repo and dev.tag_matches(i.rsplit(":", 1)[1])
    )
    if not new:
        raise host.HostError(
            f"vrnetlab finished but no new {dev.image_repo} image appeared. "
            f"Check the file name against {workdir}/README.md"
        )
    save_override(state_dir, dev_id, new[-1])
    return new[-1]


def _ceos_tag(filename: str) -> str:
    m = re.search(r"(\d+\.\d+\.\d+[A-Z]?)", filename)
    return m.group(1) if m else ""
