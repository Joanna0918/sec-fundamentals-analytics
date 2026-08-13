"""Safety contracts for fixture CI and the manual live ingestion smoke workflow."""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CI_WORKFLOW = PROJECT_ROOT / ".github" / "workflows" / "ci.yml"
LIVE_WORKFLOW = PROJECT_ROOT / ".github" / "workflows" / "live-sec-smoke.yml"


def _workflow(path: Path) -> dict[str, object]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    if True in document:
        document["on"] = document.pop(True)
    return cast(dict[str, object], document)


def _jobs(workflow: dict[str, object]) -> dict[str, object]:
    jobs = workflow["jobs"]
    assert isinstance(jobs, dict)
    return cast(dict[str, object], jobs)


def _steps(workflow: dict[str, object]) -> list[dict[str, object]]:
    steps: list[dict[str, object]] = []
    for job in _jobs(workflow).values():
        assert isinstance(job, dict)
        job_steps = job["steps"]
        assert isinstance(job_steps, list)
        steps.extend(cast(list[dict[str, object]], job_steps))
    return steps


def _commands(workflow: dict[str, object]) -> str:
    return "\n".join(str(step.get("run", "")) for step in _steps(workflow))


def _serialized_steps(workflow: dict[str, object]) -> str:
    return yaml.safe_dump(_steps(workflow), sort_keys=True)


def _make_recipe(target: str) -> str:
    makefile = (PROJECT_ROOT / "Makefile").read_text(encoding="utf-8")
    match = re.search(
        rf"(?m)^{re.escape(target)}:\s*\n(?P<recipe>(?:\t[^\n]*\n)+)",
        makefile,
    )
    assert match is not None, f"missing Make target: {target}"
    return match.group("recipe")


def test_normal_ci_is_fixture_only_and_read_only() -> None:
    workflow = _workflow(CI_WORKFLOW)
    triggers = workflow["on"]
    permissions = workflow["permissions"]
    environment = workflow["env"]

    assert isinstance(triggers, dict)
    assert set(triggers) == {"pull_request", "push"}
    assert triggers["push"] == {"branches": ["main"]}
    assert permissions == {"contents": "read"}
    assert environment == {"SEC_DATA_MODE": "fixtures", "DBT_DATA_MODE": "fixtures"}
    jobs = _jobs(workflow)
    assert set(jobs) == {"backend", "frontend"}
    backend = jobs["backend"]
    assert isinstance(backend, dict)
    assert "env" not in backend
    configure_paths = cast(list[dict[str, object]], backend["steps"])[0]
    assert configure_paths == {
        "name": "Configure isolated fixture paths",
        "run": (
            'echo "SEC_DATA_ROOT=$RUNNER_TEMP/sec-data" >> "$GITHUB_ENV"\n'
            'echo "DAGSTER_HOME=$RUNNER_TEMP/dagster" >> "$GITHUB_ENV"\n'
        ),
    }
    assert "SEC_USER_AGENT" not in CI_WORKFLOW.read_text(encoding="utf-8")

    commands = _commands(workflow)
    for command in ("make lint", "make test-python", "make test-integration", "make test-api"):
        assert command in commands
    assert "npm --prefix frontend ci" in commands
    assert "make test-frontend" in commands


def test_live_smoke_is_manual_ingestion_only() -> None:
    workflow = _workflow(LIVE_WORKFLOW)
    triggers = workflow["on"]
    permissions = workflow["permissions"]

    assert triggers == {"workflow_dispatch": None}
    assert permissions == {"contents": "read"}
    live_step = next(step for step in _steps(workflow) if step.get("run") == "make live-sec-smoke")
    environment = live_step["env"]
    assert isinstance(environment, dict)
    assert environment == {
        "SEC_DATA_MODE": "live",
        "SEC_USER_AGENT": "${{ secrets.SEC_USER_AGENT }}",
        "SEC_MAX_REQUESTS_PER_SECOND": "2",
        "SEC_DATA_ROOT": "${{ runner.temp }}/sec-data",
        "DAGSTER_HOME": "${{ runner.temp }}/dagster",
    }
    assert "make live-sec-smoke" in _commands(workflow)

    recipe = _make_recipe("live-sec-smoke")
    for asset in (
        "company_universe",
        "sec_submissions_raw",
        "sec_companyfacts_raw",
        "normalized_parquet",
    ):
        assert asset in recipe
    for asset in ("dbt_models", "warehouse_validation", "api_ready_snapshot"):
        assert asset not in recipe
    assert "$${SEC_USER_AGENT:-}" in recipe


def test_workflows_cannot_publish_or_persist_generated_data() -> None:
    ci = _workflow(CI_WORKFLOW)
    live = _workflow(LIVE_WORKFLOW)
    serialized_steps = (_serialized_steps(ci) + _serialized_steps(live)).lower()
    forbidden = (
        "actions/upload-artifact",
        "git commit",
        "git push",
        "refresh-fixtures",
        "publish-existing-live",
        "api_ready_snapshot",
        "warehouse_validation",
        "dbt_models",
        "deploy",
    )
    for value in forbidden:
        assert value not in serialized_steps
