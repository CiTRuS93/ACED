"""ACED host starter. Edit a trusted copy outside the product workspace.

Run `python host.py --check` for an offline check. To connect a staging product,
implement ProductInfrastructure and supply reviewed bindings to compose().
Keep credentials, runner records and the stop executor outside agent reach.
"""

import argparse
import asyncio
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from aced import (
    AgentRunner,
    AgentTask,
    ApprovalMode,
    ApprovalPolicy,
    ApprovalStatus,
    Authorization,
    EvidenceRequest,
    ExperimentPlan,
    Goal,
    IdentityProvider,
    Infrastructure,
    Principal,
    ProjectConfig,
    Runtime,
    SafetyStatus,
    StopDelivery,
    StopRequest,
    Verification,
    VerificationStatus,
)
from aced.reference import conformance

PLAN_FILE = Path(__file__).resolve().with_name("plan.json")


def _strings(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(s, str) and s.strip() for s in value)


def load_plan() -> dict[str, Any]:
    """Load only configuration. Neither suggested commands nor advice execute here."""
    draft = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
    if (
        not isinstance(draft, dict)
        or type(draft.get("schema_version")) is not int
        or (draft["schema_version"] != 1)
    ):
        raise ValueError("expected plan.json schema_version 1")
    for field in ("goal", "metric", "revision", "agent"):
        if not isinstance(draft.get(field), str) or not draft[field].strip():
            raise ValueError(f"missing {field}")
    if draft["agent"] not in ("codex", "claude", "cursor", "opencode", "none"):
        raise ValueError("unknown agent")
    if not _strings(draft.get("constraints")):
        raise ValueError("invalid constraints")
    inventory = draft.get("inventory")
    if not isinstance(inventory, dict) or not _strings(inventory.get("checks")):
        raise ValueError("invalid inventory.checks")
    return draft


class ProductInfrastructure:
    """Replace each closed default with a connection to your existing product controls."""

    async def authorize(
        self, task: AgentTask, principal: Principal, *, purpose: str = "dispatch"
    ) -> Authorization:
        # TODO: Verify approver, scope, task fingerprint and expiry. Handoff review
        # rechecks authority to accept existing results without authorizing a launch.
        return Authorization(
            ApprovalStatus.DENIED,
            task.fingerprint,
            "unconfigured:approval",
            datetime.now(UTC) + timedelta(seconds=1),
            "Connect the approval channel",
        )

    async def read_evidence(self, request: EvidenceRequest, principal: Principal) -> Verification:
        # TODO: Read authoritative CI, deployment, assignment and analysis records.
        # Compare observed identities to request.expected. Never echo it as proof.
        now = datetime.now(UTC)
        return Verification(
            VerificationStatus.UNKNOWN,
            request.task_fingerprint,
            {},
            (),
            now,
            now + timedelta(seconds=1),
            "Connect trusted evidence readers",
        )

    async def safety(self, project_id: str, run_id: str, principal: Principal) -> SafetyStatus:
        # TODO: Obtain fresh native health, stop readiness and actual allocation.
        now = datetime.now(UTC)
        return SafetyStatus(
            healthy=False,
            independent_stop_ready=False,
            observed_at=now,
            valid_until=now + timedelta(seconds=1),
            reference="unconfigured:monitor",
            zero_confirmed=False,
            exposure_active=None,
        )

    async def request_stop(self, request: StopRequest, principal: Principal) -> StopDelivery:
        # TODO: Deliver request.request_id idempotently to the independent stop
        # executor. Verify actual closure and protection separately in read_evidence.
        return StopDelivery(request.request_id, False, "unconfigured:stop", "No stop executor")


def compose(
    *,
    project_id: str,
    resource_id: str,
    workspace: Path,
    source_revision: str,
    database: Path,
    plan: ExperimentPlan,
    required_checks: tuple[str, ...],
    approvers: tuple[str, ...],
    runners: Mapping[str, AgentRunner],
    infrastructure: Infrastructure,
    identity_provider: IdentityProvider,
    auth_context: object,
    agent: str | None = None,
) -> tuple[Runtime, Goal]:
    """Prepare one cycle without starting it. Supply a verified baseline and check IDs.

    The host owns the worker and its shutdown event. After rehearsal, start the goal
    with a stable run key inside the runtime context and supervise runtime.run_worker.
    """
    draft = load_plan()
    if plan.metric != draft["metric"]:
        raise ValueError("metric differs from the reviewed draft")
    if source_revision == "unknown" or draft["revision"] not in ("unknown", source_revision):
        raise ValueError("verify the accepted revision and regenerate stale drafts")
    if not resource_id.strip() or not approvers:
        raise ValueError("provide a stable product resource ID and authenticated approvers")
    if not workspace.is_dir() or database.resolve().is_relative_to(workspace.resolve()):
        raise ValueError("provide a product workspace and store ACED state outside it")
    # A setup assistant and a development runner may use different providers.
    runner = agent if agent is not None else draft["agent"]
    if not runner or runner == "none" or runner not in runners:
        raise ValueError("register the selected runner or choose one for an offline draft")
    project = ProjectConfig(
        project_id,
        workspace,
        source_revision,
        plan,
        resource_id=resource_id,
        default_agent=runner,
        constraints=tuple(draft["constraints"]),
        required_checks=required_checks,
        max_cycles=1,
        approvals=ApprovalPolicy(
            approvers=approvers,
            boundaries={
                "preparation_canary": ApprovalMode.REVIEW,
                "main_exposure": ApprovalMode.REVIEW,
                "disposition": ApprovalMode.REVIEW,
            },
        ),
    )
    return Runtime(
        database,
        projects={project_id: project},
        runners={runner: runners[runner]},
        infrastructure=infrastructure,
        identity_provider=identity_provider,
        auth_context=auth_context,
    ), Goal(project_id, draft["goal"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the draft and run synthetic conformance")
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()
    try:
        draft = load_plan()
    except (OSError, ValueError) as exc:
        parser.error(f"Cannot read plan.json ({exc})")
    result = asyncio.run(conformance())
    if not result["passed"] or not result["audit_valid"]:
        parser.error("Offline ACED conformance failed")
    print("Draft valid. Synthetic ACED conformance passed. Product readiness unverified.")
    print(f"Review {len(draft['inventory']['checks'])} suggested checks against CI records.")
    print("Connect ProductInfrastructure and rehearse independent stopping before exposure.")


if __name__ == "__main__":
    main()
