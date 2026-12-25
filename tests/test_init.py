"""Exercise product discovery, prompts, consent and the generated integration kit."""

import json
import subprocess
import sys
from importlib.resources import files
from pathlib import Path
from unittest.mock import Mock

import pytest

from aced import cli, onboarding
from aced._init_scan import CAPABILITIES

GOAL = ["--goal", "Improve activation", "--metric", "activated"]
ADVICE = {
    "summary": "<img src='untrusted'>",
    "steps": [{"capability": "checks", "action": "# Test activation", "verify": "Read CI"}],
}


@pytest.fixture
def product(tmp_path, monkeypatch):
    root = tmp_path / "shop"
    root.mkdir()
    (root / "package.json").write_text(
        json.dumps(
            {
                "scripts": {"test": f"touch {tmp_path}/ran"},
                "dependencies": {"posthog-js": "*", "react": "*"},
            }
        )
    )
    (root / "private-client.ts").write_text("import posthog from 'posthog-js'; // PRIVATE")
    (root / "flags.ts").write_text("export const flag = 'public-stage'")
    monkeypatch.chdir(root)
    monkeypatch.setattr(onboarding, "advise", Mock(side_effect=AssertionError("unexpected AI")))
    return root


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["aced", "init", *map(str, args)])
    return cli.main()


def test_dry_run_is_always_local_and_read_only(product, tmp_path, monkeypatch, capsys):
    assert run(monkeypatch, "--dry-run", "--json", "--agent", "cursor", *GOAL) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["output"] is None and report["agent"] == "none"
    assert report["requested_agent"] == "cursor" and report["metric"] == "activated"
    assert set(report["inventory"]["capabilities"]) == set(CAPABILITIES)
    assert {s["capability"] for s in report["steps"]} == set(CAPABILITIES)
    assert report["inventory"]["checks"] == ["npm test"]
    statuses = {step["capability"]: step["status"] for step in report["steps"]}
    assert statuses["analytics"] == "review" and statuses["rollback"] == "not_detected"
    assert list(tmp_path.iterdir()) == [product]


def test_offline_kit_with_default_location(product, tmp_path, monkeypatch, capsys):
    assert (
        run(
            monkeypatch, "--json", *GOAL, "--constraint", "רק בבדיקות", "--constraint", "No traffic"
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    dest = tmp_path / "shop-aced"
    assert result.pop("output") == str(dest)
    assert result == json.loads((dest / "plan.json").read_text())
    assert result["agent"] == "none" and "advice" not in result
    assert result["constraints"] == ["רק בבדיקות", "No traffic"]
    assert not (tmp_path / "ran").exists()
    assert {p.name for p in dest.iterdir()} == {"INTEGRATION.md", "host.py", "plan.json"}
    assert not dest.stat().st_mode & 0o077
    guide = (dest / "INTEGRATION.md").read_text()
    assert "package.json (PostHog)" in guide and "Locate or add rollback" in guide
    assert "python host.py --check" in guide and "No traffic" in guide
    assert "PRIVATE" not in guide and "touch " not in guide


@pytest.mark.parametrize("shared", [True, False])
def test_agent_scope_and_rendering(shared, product, tmp_path, monkeypatch, capsys):
    advisor = Mock(return_value=ADVICE)
    monkeypatch.setattr(onboarding, "advise", advisor)
    dest = tmp_path / "review"
    options = ["--include-source", "flags.ts"] if shared else []
    assert (
        run(
            monkeypatch,
            product,
            *GOAL,
            "--agent",
            "claude",
            "--timeout",
            "25",
            "--output",
            dest,
            "--json",
            *options,
        )
        == 0
    )
    provider, context, seconds = advisor.call_args.args
    assert (provider, seconds) == ("claude", 25)
    assert advisor.call_args.kwargs["product"] == product
    assert context["signals"]["analytics"] == ["PostHog"]
    assert context["checks"] == ["npm test"]
    assert str(tmp_path) not in str(context) and "private-client" not in str(context)
    assert "PRIVATE" not in str(context) and "touch " not in str(context)
    if shared:
        assert context["sources"] == {"flags.ts": (product / "flags.ts").read_text()}
    else:
        assert "sources" not in context
    result = json.loads(capsys.readouterr().out)
    assert result["advice"] == ADVICE and result["agent"] == "claude"
    assert "public-stage" not in str(result)
    assert result.get("shared_files", []) == (["flags.ts"] if shared else [])
    assert (dest / "host.py").read_bytes() == files("aced").joinpath("_init_host.py").read_bytes()
    guide = (dest / "INTEGRATION.md").read_text()
    assert "\n    <img" in guide and "    Suggestion: # Test activation" in guide


@pytest.mark.parametrize("choice", ["n", "yes"])
def test_guided_setup_needs_confirmation_before_call_or_write(
    choice, product, tmp_path, monkeypatch, capsys
):
    advisor = Mock(return_value=ADVICE)
    monkeypatch.setattr(onboarding, "advise", advisor)
    monkeypatch.setattr(sys, "stdin", Mock(isatty=lambda: True))
    answers = iter(["Improve activation", "activated", "Only staging", "Claude", choice])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert run(monkeypatch) == 0
    text = capsys.readouterr().out
    assert "PostHog" in text and "quota" in text
    dest = tmp_path / "shop-aced"
    if choice == "yes":
        assert advisor.call_count == 1 and dest.exists()
        assert advisor.call_args.args[1]["constraints"] == ["Only staging"]
    else:
        assert "Cancelled" in text and not dest.exists()
        advisor.assert_not_called()


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--goal", "A"],
        ["--metric", "B"],
        [*GOAL, "--goal", "  "],
        [*GOAL, "--constraint", "foo\nbar"],
        [*GOAL, "--timeout", "0"],
        [*GOAL, "--include-source", "flags.ts"],
        ["--dry-run", "--agent", "cursor", "--include-source", "flags.ts"],
        [*GOAL, "--agent", "claude", "--include-source", "../file.py"],
        [*GOAL, "--output", "nested"],
        [*GOAL, "--output", "../missing/out"],
        ["package.json", *GOAL],
    ],
)
def test_invalid_options_fail_before_writing(args, product, tmp_path, monkeypatch, capsys):
    assert run(monkeypatch, "--non-interactive", *args) == 1
    assert "aced init:" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [product]
    assert not (product / "nested").exists()


def test_refuse_existing_or_aliased_destinations(product, tmp_path, monkeypatch):
    link = tmp_path / "alias"
    link.symlink_to(product, target_is_directory=True)
    dangling = tmp_path / "dangling"
    dangling.symlink_to(tmp_path / "missing")
    out = tmp_path / "shop-aced"
    out.mkdir()
    important = out / "plan.json"
    important.write_text("keep")
    for path in (out, link / "child", dangling):
        assert run(monkeypatch, *GOAL, "--agent", "cursor", "--output", path, "--json") == 1
    assert important.read_text() == "keep"
    assert not (product / "child").exists() and dangling.is_symlink()


def test_monorepo_subtree_keeps_kit_and_executables_outside_checkout(
    product, tmp_path, monkeypatch, capsys
):
    service = product / "apps" / "web"
    service.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "--template="], cwd=product, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "--allow-empty",
            "-qm",
            "test",
        ],
        cwd=product,
        check=True,
    )
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=product, text=True).strip()
    assert run(monkeypatch, service, *GOAL, "--json", "--output", product / "other") == 1
    advisor = Mock(return_value=ADVICE)
    monkeypatch.setattr(onboarding, "advise", advisor)
    assert run(monkeypatch, service, *GOAL, "--json", "--agent", "cursor") == 0
    plan = json.loads(capsys.readouterr().out)
    assert advisor.call_args.kwargs["product"] == product
    assert plan["revision"] == head and plan["output"] == str(tmp_path / "web-aced")
    assert not plan["inventory"]["stack"]


def test_agent_failure_and_interrupted_write_leave_no_kit(product, tmp_path, monkeypatch):
    monkeypatch.setattr(onboarding, "advise", Mock(side_effect=ValueError("unavailable")))
    assert run(monkeypatch, *GOAL, "--agent", "claude", "--json") == 1
    dest = tmp_path / "shop-aced"
    assert not dest.exists()
    original = Path.open

    def fail(path, *args, **kwargs):
        if path == dest / "host.py":
            raise OSError("disk full")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail)
    assert run(monkeypatch, *GOAL, "--non-interactive") == 1
    assert not dest.exists()


def test_legacy_conformance_database_placement(monkeypatch, capsys):
    async def check(database):
        return {"database": database}

    monkeypatch.setattr(cli, "conformance", check)
    for args in (["--database", "demo", "conformance"], ["conformance", "--database", "demo"]):
        monkeypatch.setattr(sys, "argv", ["aced", *args])
        assert cli.main() == 0
        assert json.loads(capsys.readouterr().out) == {"database": "demo"}
