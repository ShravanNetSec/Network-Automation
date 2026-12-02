"""Load projects/catalog.yml and each project's project.yml.

``project.yml`` (one per project folder) records the build status and the honest
validation status::

    id: P17
    status: done            # planned | in_progress | done
    validation:
      - check: Unit tests against mock Panorama
        result: tested      # tested | written | n/a
      - check: Real PAN-OS 11.1 VM
        result: written
        notes: run `make apply` against your own eval VM (steps in README section 12)
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "projects"

Level = Literal["beginner", "intermediate", "advanced", "capstone"]
Status = Literal["planned", "in_progress", "done"]
Result = Literal["tested", "written", "n/a"]

LEVEL_ICON = {"beginner": "🟢", "intermediate": "🟡", "advanced": "🔴", "capstone": "⚫"}
STATUS_ICON = {"planned": "⏳ planned", "in_progress": "🚧 in progress", "done": "✅ done"}
RESULT_ICON = {"tested": "✅", "written": "🧪", "n/a": "➖"}


class Validation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check: str
    result: Result
    notes: str = ""


class ProjectMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    status: Status = "planned"
    validation: list[Validation] = Field(default_factory=list)


class Project(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^P\d{2}$")
    tier: int
    level: Level
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str
    tools: list[str]
    meta: ProjectMeta | None = None

    @property
    def folder(self) -> str:
        return f"{self.id}-{self.slug}"

    @property
    def status(self) -> Status:
        return self.meta.status if self.meta else "planned"

    def validation_badge(self) -> str:
        if not self.meta or not self.meta.validation:
            return "—"
        seen = []
        for v in self.meta.validation:
            icon = RESULT_ICON[v.result]
            if icon not in seen:
                seen.append(icon)
        return " ".join(seen)


class Catalog(BaseModel):
    tiers: dict[int, str]
    projects: list[Project]

    def get(self, pid: str) -> Project:
        for p in self.projects:
            if p.id == pid:
                return p
        raise KeyError(pid)


def load_catalog(root: Path = ROOT) -> Catalog:
    raw = yaml.safe_load((root / "projects" / "catalog.yml").read_text(encoding="utf-8"))
    cat = Catalog(**raw)
    ids = [p.id for p in cat.projects]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate project ids in catalog.yml")
    for p in cat.projects:
        meta_file = root / "projects" / p.folder / "project.yml"
        if meta_file.exists():
            meta = ProjectMeta(**yaml.safe_load(meta_file.read_text(encoding="utf-8")))
            if meta.id != p.id:
                raise ValueError(f"{meta_file}: id {meta.id} != {p.id}")
            p.meta = meta
    return cat
