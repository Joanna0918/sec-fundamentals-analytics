"""Final portfolio-repository hygiene contracts."""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_recipe(target: str) -> str:
    makefile = (PROJECT_ROOT / "Makefile").read_text(encoding="utf-8")
    match = re.search(
        rf"(?m)^{re.escape(target)}:[^\n]*\n(?P<recipe>(?:\t[^\n]*\n)+)",
        makefile,
    )
    assert match is not None, f"missing Make target: {target}"
    return match.group("recipe")


def test_completed_product_make_workflows_are_explicit_and_safe() -> None:
    verify = _make_recipe("verify-demo")
    demo = _make_recipe("demo")
    reproduce = _make_recipe("reproduce-fixtures")

    assert "scripts.verify_live_demo" in verify
    assert "API_DUCKDB_PATH" in demo
    assert "SEC_DATA_MODE=fixtures" in reproduce
    assert "DBT_DATA_MODE=fixtures" in reproduce
    assert "SEC_USER_AGENT" not in verify + demo + reproduce


def test_only_frontend_npm_lockfile_exists() -> None:
    assert not (PROJECT_ROOT / "package-lock.json").exists()
    assert (PROJECT_ROOT / "frontend" / "package-lock.json").is_file()


def test_local_plans_and_specs_are_not_part_of_the_repository() -> None:
    planning_root = PROJECT_ROOT / "docs" / "superpowers"
    assert not planning_root.exists() or not any(
        path.is_file() for path in planning_root.rglob("*")
    )
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "docs/superpowers/" in gitignore


def test_populated_directories_do_not_retain_scaffold_placeholders() -> None:
    redundant = (
        ".github/workflows/.gitkeep",
        "docs/decisions/.gitkeep",
        "docs/metrics/.gitkeep",
        "docs/operations/.gitkeep",
        "tests/contract/.gitkeep",
        "tests/integration/.gitkeep",
        "warehouse/macros/.gitkeep",
        "warehouse/models/.gitkeep",
        "warehouse/seeds/.gitkeep",
        "warehouse/tests/.gitkeep",
    )
    assert not [path for path in redundant if (PROJECT_ROOT / path).exists()]
    for path in (
        "data/raw/.gitkeep",
        "data/metadata/.gitkeep",
        "data/parquet/.gitkeep",
        "data/warehouse/.gitkeep",
    ):
        assert (PROJECT_ROOT / path).is_file()


def test_frontend_readme_and_environment_example_are_project_specific() -> None:
    frontend = (PROJECT_ROOT / "frontend" / "README.md").read_text(encoding="utf-8")
    environment = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")

    assert "SEC Fundamentals Analytics frontend" in frontend
    assert "React + TypeScript + Vite" not in frontend
    assert "API_DUCKDB_PATH" in environment
    assert "SEC_ACTIVE_WAREHOUSE" not in environment
