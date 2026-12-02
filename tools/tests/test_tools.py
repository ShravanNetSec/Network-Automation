from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tools import build_index, check_mermaid, new_project, sync_docs
from tools.catalog import ROOT, load_catalog


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Minimal copy of the repo layout the tools operate on."""
    (tmp_path / "projects").mkdir()
    shutil.copy2(ROOT / "projects" / "catalog.yml", tmp_path / "projects" / "catalog.yml")
    shutil.copytree(ROOT / "projects" / "_template", tmp_path / "projects" / "_template")
    (tmp_path / "docs").mkdir()
    marker = f"# x\n{build_index.BEGIN}\nold\n{build_index.END}\ntail\n"
    (tmp_path / "README.md").write_text(marker, encoding="utf-8")
    return tmp_path


def test_real_catalog_is_valid() -> None:
    cat = load_catalog()
    assert len(cat.projects) == 50
    assert cat.get("P17").level == "intermediate"
    assert all(p.tier in cat.tiers for p in cat.projects)
    with pytest.raises(KeyError):
        cat.get("P99")


def test_scaffold_render_index_and_sync(repo: Path) -> None:
    created = new_project.scaffold("P20", root=repo)
    folder = repo / "projects" / "P20-rule-hygiene-analyzer"
    assert folder / "README.md" in created
    readme = (folder / "README.md").read_text(encoding="utf-8")
    for n in range(1, 21):
        assert f"## {n}. " in readme, f"section {n} missing"
    assert "🔴 **Advanced**" in readme
    assert new_project.scaffold("P20", root=repo) == []  # never overwrites

    cat = load_catalog(repo)
    assert cat.get("P20").status == "in_progress"
    assert cat.get("P20").validation_badge() == "🧪"
    assert cat.get("P01").validation_badge() == "—"

    assert build_index.main(["--check"], root=repo) == 1
    assert build_index.main([], root=repo) == 0
    assert build_index.main(["--check"], root=repo) == 0
    text = (repo / "README.md").read_text(encoding="utf-8")
    assert "[Firewall rule hygiene analyzer" in text and text.endswith("tail\n")

    files = sync_docs.sync(root=repo)
    assert repo / "docs" / "projects" / "P20-rule-hygiene-analyzer" / "README.md" in files
    assert (repo / "docs" / "projects" / "index.md").exists()

    blocks = check_mermaid.find_blocks(repo)
    assert len(blocks) == 4  # template README diagrams (docs/projects copy is skipped)
    assert check_mermaid.main([], root=repo) == 0


def test_rewrite_links_for_site() -> None:
    md = (
        "see [ch 5](../../docs/00-foundations/05-source-of-truth.md), "
        "[lab](lab/README.md) and [code](../../shared/lab/compose/netbox.yml)"
    )
    out = sync_docs.rewrite_links(md)
    assert "](../../00-foundations/05-source-of-truth.md)" in out
    assert "](lab/README.md)" in out and "`code`" in out


def test_catalog_id_mismatch(repo: Path) -> None:
    folder = repo / "projects" / "P01-netbox-source-of-truth"
    folder.mkdir()
    (folder / "project.yml").write_text("id: P02\n", encoding="utf-8")
    with pytest.raises(ValueError, match="id P02"):
        load_catalog(repo)


def test_replace_block_requires_markers() -> None:
    with pytest.raises(ValueError):
        build_index.replace_block("no markers", "x")


@pytest.mark.parametrize(
    ("src", "expected"),
    [
        ("flowchart TD\n  a[A] --> b{B}\n", []),
        ("---\ntitle: x\n---\nsequenceDiagram\n  A->>B: hi\n", []),
        ("%% comment\ngraph LR\n  a-->b\n", []),
        ("", ["empty mermaid block"]),
        ("flowchrt TD\n a-->b\n", ["unknown diagram type: 'flowchrt'"]),
        ("flowchart TD\n a[A --> b\n", ["unclosed bracket(s): ]"]),
        ("flowchart TD\n a[A]] --> b\n", ["unbalanced ']'"]),
        ('flowchart TD\n a["A --> b\n', ["unbalanced double quote"]),
        ("flowchart TD\n\ta --> b\n", ["tab character (use spaces)"]),
        ("---\ntitle: x\n", ["unterminated front-matter"]),
    ],
)
def test_structural_checks(src: str, expected: list[str]) -> None:
    assert check_mermaid.structural_errors(src) == expected


def test_mermaid_main_reports_failures(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "bad.md").write_text("# t\n\n```mermaid\nnope\n```\n", encoding="utf-8")
    assert check_mermaid.main([], root=tmp_path) == 1
    assert "bad.md:3: unknown diagram type" in capsys.readouterr().out
