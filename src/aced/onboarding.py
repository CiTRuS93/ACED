"""Guided local discovery and opt-in planning, independent of experiment authority."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from importlib.resources import files
from pathlib import Path
from typing import Any

from ._init_agents import PROVIDERS, advise
from ._init_scan import read_sources, scan

# Always include verification, even when discovery found an apparent integration.
_TASKS = {
    "checks": (
        "Connect a repeatable build and test job to the exact source and artifact digests.",
        "Run a failing change and a passing change. Reject evidence from the other revision.",
    ),
    "analytics": (
        "Record eligibility, assignment, exposure and outcome events with stable unit IDs.",
        "Deduplicate repeated events and check a known conversion after the outcome delay.",
    ),
    "assignment": (
        "Assign eligible units consistently and reserve disjoint canary and main cohorts.",
        "Replay one unit twice. Check stable assignment and exclude canary units from main.",
    ),
    "deployment": (
        "Bind a reversible staging release to the checked artifact with allocation off.",
        "Compare the release receipt to the running version and verify zero initial exposure.",
    ),
    "monitoring": (
        "Set traffic minimums, error thresholds, telemetry freshness and a fixed stop deadline.",
        "Drop telemetry and inject an error spike. The independent monitor must request a stop.",
    ),
    "rollback": (
        "Provide an independent, idempotent stop and restore the accepted release.",
        "Stop with the worker offline. Confirm zero allocation and fence a late activation.",
    ),
    "approvals": (
        "Authenticate approvers and bind each decision to its task fingerprint and expiration.",
        "Reject revoked or stale approvals and keep an unanswered proposal waiting.",
    ),
}


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", type=Path, nargs="?", default=Path("."), help="product checkout")
    parser.add_argument("--goal", help="measurable product objective")
    parser.add_argument("--metric", help="primary product metric")
    parser.add_argument("--constraint", action="append", default=[], help="repeat for each limit")
    parser.add_argument("--agent", choices=["none", *PROVIDERS], help="optional planning CLI")
    parser.add_argument(
        "--include-source",
        action="append",
        default=[],
        metavar="FILE",
        help="send a reviewed product-relative file to the selected agent (repeatable)",
    )
    parser.add_argument("--timeout", type=int, default=180, help="agent timeout in seconds")
    parser.add_argument("--output", type=Path, help="new directory outside the checkout")
    parser.add_argument("--dry-run", action="store_true", help="scan locally without writing or AI")
    parser.add_argument("--non-interactive", action="store_true", help="never prompt")
    parser.add_argument("--json", action="store_true", help="emit JSON without prompting")


def _checkout(root: Path) -> Path:
    # A selected service in a monorepo still shares its enclosing trust boundary.
    for folder in (root, *root.parents):
        marker = folder / ".git"
        if marker.is_file() or (marker / "HEAD").is_file():
            return folder
    return root


def _revision(root: Path) -> str:
    """Record only a HEAD hint. It does not establish the contents of the checkout."""
    git = shutil.which("git", path=os.defpath)
    if git and (root / ".git").exists():
        try:
            revision = subprocess.check_output(
                [git, "rev-parse", "--verify", "HEAD"],
                cwd=root,
                stderr=subprocess.DEVNULL,
                env={
                    "PATH": os.defpath,
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_NO_LAZY_FETCH": "1",
                    "GIT_OPTIONAL_LOCKS": "0",
                },
                timeout=3,
            ).strip()
            if re.fullmatch(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?", revision):
                return revision.decode("ascii")
        except (OSError, subprocess.SubprocessError):
            pass
    return "unknown"


def _destination(root: Path, checkout: Path, requested: Path | None) -> Path:
    dest = requested.expanduser() if requested else checkout.parent / (root.name + "-aced")
    if dest.is_symlink() or dest.exists():
        raise ValueError("Output already exists. Choose a new directory with --output.")
    resolved = dest.resolve()
    if resolved.is_relative_to(checkout):
        raise ValueError("Choose an output directory outside the product with --output.")
    if not resolved.parent.is_dir():
        raise ValueError("The output parent directory must exist.")
    return resolved


def _context(plan: dict[str, Any]) -> dict[str, Any]:
    # Send allowlisted technology labels. Drop filenames, checkout paths and Git identities.
    report = plan["inventory"]
    return {
        "goal": plan["goal"],
        "metric": plan["metric"],
        "constraints": plan["constraints"],
        "stack": report["stack"],
        "checks": report["checks"],
        "truncated": report["truncated"],
        "signals": {
            k: sorted({hit.rsplit(" (", 1)[-1].removesuffix(")") for hit in hits})
            for k, hits in report["capabilities"].items()
        },
    }


def _steps(report: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {
            "capability": key,
            "status": "review" if report["capabilities"][key] else "not_detected",
            "action": action,
            "verify": verify,
        }
        for key, (action, verify) in _TASKS.items()
    ]


def _summary(plan: dict[str, Any]) -> str:
    inv = plan["inventory"]
    lines = [
        f"Scanned {inv['files_scanned']} files. Stack: " + (", ".join(inv["stack"]) or "unknown")
    ]
    if inv["checks"]:
        lines.append("Suggested checks (not run): " + ", ".join(inv["checks"]))
    if inv["truncated"]:
        lines.append("Partial inventory. Review skipped files and limits manually.")
    for step in plan["steps"]:
        key = step["capability"]
        hits = inv["capabilities"][key]
        lines.append(f"  {key}: " + (f"review {hits[0]}" if hits else "not detected"))
    lines.append("These are signals only. No product capabilities have been verified.")
    return "\n".join(lines)


def _guide(plan: dict[str, Any]) -> str:
    inv = plan["inventory"]

    # Untrusted text stays inside indented literal blocks. No agent text enters Python.
    def literal(value: str) -> str:
        return "\n".join("    " + line for line in value.splitlines())

    lines = [
        "# ACED integration checklist",
        "Use a disposable staging environment. All steps still need operator review.",
        "## 1. Confirm the target and checkout",
        literal(f"Goal: {plan['goal']}\nMetric: {plan['metric']}\nHEAD hint: {plan['revision']}"),
        literal("\n".join("Constraint: " + item for item in plan["constraints"])),
        "Confirm the accepted source, eligible unit, success threshold, sample size, "
        "outcome delay, stop conditions and approvers. Check the working tree separately.",
        literal(_summary(plan)),
        "Inspect each suggested check in the indicated project before running it."
        if inv["checks"]
        else "Locate your build and test commands or add them to CI.",
        "## 2. Exercise the offline starter",
        "From this directory, with ACED installed, run `python host.py --check`. "
        "This tests the scaffold and fixtures only.",
    ]
    advice = plan.get("advice")
    if advice:
        lines.extend(
            [
                f"### Suggestions from {plan['agent']}",
                literal("Shared files: " + ", ".join(plan.get("shared_files", [])))
                if plan.get("shared_files")
                else "",
                "Treat suggestions as untrusted review "
                "notes. They cannot confirm a capability or authorize an operation.",
                literal(advice["summary"]),
            ]
        )
    for index, step in enumerate(plan["steps"], 3):
        key = step["capability"]
        hits = inv["capabilities"][key]
        lines.append(f"## {index}. " + ("Verify " if hits else "Locate or add ") + key)
        if hits:
            lines.append(literal("\n".join(hits)))
        if advice:
            for item in advice["steps"]:
                if item["capability"] == key:
                    lines.append(literal(f"Suggestion: {item['action']}\nTest: {item['verify']}"))
        lines.extend(["- [ ] " + step["action"], "- [ ] " + step["verify"]])
    lines.extend(
        [
            "## 10. Connect the host and rehearse one cycle",
            "Implement the four ProductInfrastructure methods in host.py. Supply trusted identity, "
            "a reviewed runner profile, an approved ExperimentPlan and durable state to compose(). "
            "Verify native evidence independently of the runner response.",
            "Use synthetic traffic. Confirm zero before and after the canary, use a separate "
            "main cohort, wait for mature results and require explicit release review. "
            "Repeat with an interrupted worker and a lost launch reply. Check rollback and "
            "the audit trail.",
            "Keep the product disabled for real traffic until separately qualified and authorized.",
        ]
    )
    return "\n\n".join(line for line in lines if line) + "\n"


def _write(dest: Path, plan: dict[str, Any]) -> None:
    outputs = {
        "plan.json": json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
        "INTEGRATION.md": _guide(plan),
        "host.py": files("aced").joinpath("_init_host.py").read_text(encoding="utf-8"),
    }
    dest.mkdir(mode=0o700)
    written = []
    try:
        for name, body in outputs.items():
            path = dest / name
            with path.open("x", encoding="utf-8") as stream:
                written.append(path)
                stream.write(body)
    except BaseException:
        for path in written:
            path.unlink(missing_ok=True)
        dest.rmdir()
        raise


def _field(name: str, value: str) -> str:
    value = value.strip()
    if not value or len(value) > 500 or not value.isprintable():
        raise ValueError(f"{name} needs 1–500 printable characters.")
    return value


def _initialize(args: argparse.Namespace) -> None:
    root = args.path.expanduser().resolve(strict=True)
    if not root.is_dir() or not root.name:
        raise ValueError("Choose a product directory.")
    interactive = not (args.dry_run or args.non_interactive or args.json) and sys.stdin.isatty()
    if not 1 <= args.timeout <= 3600:
        raise ValueError("--timeout must be between 1 and 3600 seconds.")
    if args.include_source and (args.dry_run or args.agent in (None, "none")):
        raise ValueError("--include-source needs an explicit --agent and cannot use --dry-run.")
    checkout = _checkout(root)
    dest = None if args.dry_run else _destination(root, checkout, args.output)
    inventory = scan(root)
    plan: dict[str, Any] = {
        "schema_version": 1,
        "revision": _revision(checkout),
        "inventory": inventory,
        "steps": _steps(inventory),
        "agent": "none",
        "goal": _field("--goal", args.goal) if args.goal is not None else "",
        "metric": _field("--metric", args.metric) if args.metric is not None else "",
        "constraints": [_field("--constraint", c) for c in args.constraint],
    }
    if not args.json:
        print(_summary(plan))
    if dest is None:
        plan["requested_agent"] = args.agent or "none"
    else:
        if interactive:
            print("\n1. Define the experiment. Do not enter secrets.")
            plan["goal"] = plan["goal"] or _field("--goal", input("Product goal: "))
            plan["metric"] = plan["metric"] or _field("--metric", input("Primary metric: "))
            if not plan["constraints"]:
                limit = input("Constraint (optional): ").strip()
                if limit:
                    plan["constraints"].append(_field("--constraint", limit))
            print("\n2. Choose a planning CLI. A model call can use your account quota.")
            print("The prompt includes the goal, metric, constraints and detected labels.")
            if args.include_source:
                print(f"Also sending the complete contents of {args.include_source!r}.")
                print("Check these files for secrets. Their contents will not be redacted.")
            args.agent = (
                args.agent
                or input(f"Agent ({', '.join(PROVIDERS)}, none) [none]: ").strip().lower()
                or "none"
            )
        if not plan["goal"] or not plan["metric"]:
            raise ValueError("Supply --goal and --metric for non-interactive setup.")
        provider = args.agent or "none"
        if provider != "none" and provider not in PROVIDERS:
            raise ValueError("Unknown agent. Choose " + ", ".join([*PROVIDERS, "none"]))
        plan["agent"] = provider
        if interactive:
            print(f"\n3. Prepare the kit at {str(dest)!r} with agent {provider}.")
            if input("Continue? [y/N] ").lower().strip() not in ("y", "yes"):
                print("Cancelled before contacting an agent or writing files.")
                return
        if provider != "none":
            context = _context(plan)
            if args.include_source:
                context["sources"] = read_sources(root, args.include_source)
                plan["shared_files"] = list(context["sources"])
            plan["advice"] = advise(provider, context, args.timeout, product=checkout)
        _write(dest, plan)
        if not args.json:
            print(
                f"Created {str(dest)!r}. Read INTEGRATION.md and run python host.py --check there."
            )
    if args.json:
        print(json.dumps({"output": str(dest) if dest else None, **plan}, ensure_ascii=False))


def initialize(args: argparse.Namespace) -> int:
    try:
        _initialize(args)
    except (EOFError, KeyboardInterrupt):
        print("aced init interrupted", file=sys.stderr)
        return 130
    except (ValueError, OSError, RuntimeError) as error:
        print(f"aced init: {error}", file=sys.stderr)
        return 1
    return 0
