"""Exercise the generated host as a script and through the public runtime contract."""

import json
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from importlib.resources import files

import pytest

from aced import (
    AgentTask,
    ApprovalMode,
    ApprovalStatus,
    EvidenceRequest,
    StopRequest,
    VerificationStatus,
)
from aced import _init_host as host
from aced.reference import DemoIdentity, DemoRunner, demo_project


@pytest.fixture
def draft(tmp_path, monkeypatch):
    plan = tmp_path / "plan.json"
    plan.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "goal": "Improve activation",
                "metric": "activation",
                "constraints": ["Staging only"],
                "revision": "accepted-1",
                "agent": "cursor",
                "inventory": {"checks": ["touch executed"]},
            }
        )
    )
    monkeypatch.setattr(host, "PLAN_FILE", plan)
    return plan


@pytest.fixture
def bindings(tmp_path, draft):
    workspace = tmp_path / "product"
    workspace.mkdir()
    return dict(
        project_id="shop",
        resource_id="shop-staging",
        workspace=workspace,
        source_revision="accepted-1",
        database=tmp_path / "state.sqlite3",
        plan=demo_project(workspace).plan,
        required_checks=("ci/unit", "ci/integration"),
        approvers=("ops",),
        runners={"cursor": DemoRunner()},
        infrastructure=host.ProductInfrastructure(),
        identity_provider=DemoIdentity(),
        auth_context=None,
    )


def test_standalone_check(draft, tmp_path):
    script = tmp_path / "host.py"
    script.write_bytes(files("aced").joinpath("_init_host.py").read_bytes())
    other = tmp_path / "unrelated"
    other.mkdir()

    def run():
        return subprocess.run(
            [sys.executable, str(script), "--check"],
            cwd=other,
            capture_output=True,
            text=True,
            timeout=60,
        )

    result = run()
    assert result.returncode == 0, result.stderr
    assert "Synthetic ACED conformance passed" in result.stdout
    assert "Product readiness unverified" in result.stdout
    assert not (other / "executed").exists()
    assert not (tmp_path / "executed").exists()
    draft.write_text("{}")
    result = run()
    assert result.returncode == 2
    assert "plan.json" in result.stderr


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", True),
        ("goal", " "),
        ("metric", None),
        ("constraints", "prod"),
        ("inventory", {"checks": [None]}),
        ("agent", "not-a-provider"),
    ],
)
def test_invalid_draft(draft, field, value):
    draft.write_text(json.dumps({**json.loads(draft.read_text()), field: value}))
    with pytest.raises(ValueError):
        host.load_plan()


async def test_compose_requires_review_and_denies_dispatch(bindings):
    runtime, goal = host.compose(**bindings)
    async with runtime:
        cfg = runtime.projects["shop"]
        assert goal.objective == "Improve activation"
        assert cfg.constraints == ("Staging only",)
        assert cfg.max_cycles == 1 and cfg.default_agent == "cursor"
        assert cfg.required_checks == ("ci/unit", "ci/integration")
        assert cfg.approvals.approvers == ("ops",)
        for scope in ("research", "preparation_canary", "main_exposure", "disposition"):
            assert cfg.approvals.mode(scope) is ApprovalMode.REVIEW
        run = await runtime.start(goal, key="trial")
        for _ in range(3):
            run = await runtime.advance(run.id)
            if run.blocker:
                break
        assert "authorization denied" in run.blocker
        assert not bindings["runners"]["cursor"].starts


async def test_unconfigured_host_never_reports_success(bindings):
    infra = bindings["infrastructure"]
    principal = await bindings["identity_provider"].authenticate(None)
    task = AgentTask(
        "id",
        "run",
        1,
        "implement",
        1,
        "cursor",
        "step",
        {},
        {},
        bindings["workspace"],
        datetime.now(UTC),
        0,
        "default",
    )
    auth = await infra.authorize(task, principal, purpose="handoff")
    assert auth.status is ApprovalStatus.DENIED
    read = await infra.read_evidence(
        EvidenceRequest(task, expected={"candidate": "unverified"}), principal
    )
    assert read.status is VerificationStatus.UNKNOWN and not read.facts and not read.evidence
    health = await infra.safety("shop", "run", principal)
    assert not health.healthy and not health.independent_stop_ready
    assert health.exposure_active is None and not health.zero_confirmed
    request = StopRequest("id", "shop", "run", "shop-staging", "operator")
    stop = await infra.request_stop(request, principal)
    assert stop.request_id == "id" and not stop.accepted


async def test_stale_or_unsafe_bindings_and_offline_choice(bindings, draft):
    for invalid in [
        {"plan": replace(bindings["plan"], metric="other")},
        {"source_revision": "stale"},
        {"agent": "claude"},
        {"runners": {}},
        {"resource_id": ""},
        {"approvers": ()},
        {"database": bindings["workspace"] / "db"},
        {"required_checks": ()},
    ]:
        with pytest.raises(ValueError):
            host.compose(**{**bindings, **invalid})
    draft.write_text(
        json.dumps({**json.loads(draft.read_text()), "agent": "none", "revision": "unknown"})
    )
    with pytest.raises(ValueError, match="runner"):
        host.compose(**bindings)
    with pytest.raises(ValueError, match="revision"):
        host.compose(**{**bindings, "source_revision": "unknown"}, agent="cursor")
    runtime, _ = host.compose(**bindings, agent="cursor")
    async with runtime:
        assert runtime.projects["shop"].source_revision == "accepted-1"


async def test_development_runner_can_differ_from_planner(bindings):
    bindings["runners"] = {"claude": DemoRunner()}
    runtime, _ = host.compose(**bindings, agent="claude")
    async with runtime:
        assert runtime.projects["shop"].default_agent == "claude"
