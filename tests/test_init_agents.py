"""Exercise real onboarding adapters with local CLI stand-ins, without a model or login."""

import os
import sys
from pathlib import Path

import pytest

from aced._init_agents import PROVIDERS, _validate, advise

PLAN = {
    "summary": "Validate the staging controls.",
    "steps": [
        {
            "capability": "rollback",
            "action": "Disable the staging flag.",
            "verify": "Read back zero allocation.",
        }
    ],
}

_CLI = """
import json, os, sys, time
from pathlib import Path

args = sys.argv[1:]
name = Path(sys.argv[0]).name
prompt = json.load(sys.stdin)
assert "PRODUCT_SECRET" not in os.environ
assert "PYTHONPATH" not in os.environ and "GIT_DIR" not in os.environ
assert prompt["context"]["goal"] == "Improve activation"
if "metric" in prompt["context"]:
    assert prompt["context"]["sources"] == {"feature.py": "import posthog"}
    assert prompt["context"]["signals"]["analytics"] == ["PostHog"]
assert prompt["tool_profile"] == "onboarding"
assert prompt["output_schema"]["required"] == ["summary", "steps"]
assert not (Path.cwd() / "product.txt").exists()
Path(__file__).with_suffix(".cwd").write_text(str(Path.cwd()))
mode = prompt["context"].get("test", "")
if mode == "hang":
    time.sleep(30)
if mode == "error":
    sys.exit("private-diagnostic")
if mode == "broken":
    print("private-diagnostic")
    sys.exit(0)
if mode == "unsafe":
    plan["summary"] = "\\x1b[31m"
if mode == "extra":
    plan["steps"][0]["deploy_now"] = True
raw = json.dumps(plan)
terminal = dict(type="result", session_id="id", is_error=False, subtype="success")
if name == "codex":
    assert args[0] == "exec" and args[-1] == "-"
    assert args[args.index("--sandbox")+1] == "read-only"
    assert (Path.cwd() / ".git").is_dir()
    schema = Path(args[args.index("--output-schema")+1])
    assert json.loads(schema.read_text()) == prompt["output_schema"]
    Path(args[args.index("--output-last-message")+1]).write_text(raw)
elif name == "claude":
    assert args[args.index("--permission-mode")+1] == "plan"
    assert json.loads(args[args.index("--json-schema")+1]) == prompt["output_schema"]
    print(json.dumps(dict(terminal, structured_output=plan)))
elif name == "agent":
    assert args[args.index("--mode")+1] == "ask" and "--force" not in args
    print(json.dumps(dict(type="assistant", session_id="id",
          message=dict(role="assistant", content=[dict(type="text", text=raw)]))))
    print(json.dumps(terminal))
else:
    assert name == "opencode" and args[args.index("--agent")+1] == "plan"
    ids = dict(sessionID="id", messageID="m")
    print(json.dumps(dict(type="text", sessionID="id", part=dict(ids, type="text", text=raw))))
    print(json.dumps(dict(type="step_finish", sessionID="id",
                          part=dict(ids, type="step-finish", reason="stop"))))
"""


@pytest.fixture
def installed(tmp_path, monkeypatch):
    product = tmp_path / "product"
    product.mkdir()
    (product / "product.txt").touch()
    (product / "aced.py").write_text('raise RuntimeError("must not load product code")')
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for binary in PROVIDERS.values():
        path = bin_dir / binary
        path.write_text(f"#!{sys.executable}\nplan = {PLAN!r}\n" + _CLI)
        path.chmod(0o700)
    monkeypatch.chdir(product)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("PRODUCT_SECRET", "private-diagnostic")
    monkeypatch.setenv("PYTHONPATH", str(product))
    monkeypatch.setenv("GIT_DIR", str(product / "untrusted"))
    return bin_dir


@pytest.mark.parametrize("provider", ["codex", "claude", "cursor", "opencode"])
def test_each_provider_uses_the_common_schema_in_a_fresh_workspace(installed, provider):
    assert advise(provider, {"goal": "Improve activation"}, 10, product=Path.cwd()) == PLAN
    markers = list(installed.glob("*.cwd"))
    assert len(markers) == 1
    assert markers[0].stem == PROVIDERS[provider]
    assert not os.path.exists(markers[0].read_text())


@pytest.mark.parametrize("mode", ["unsafe", "extra", "error", "broken"])
def test_invalid_provider_results_are_not_rendered(installed, mode):
    with pytest.raises(ValueError, match="valid integration plan") as caught:
        advise("claude", {"goal": "Improve activation", "test": mode}, 10, product=Path.cwd())
    assert "private-diagnostic" not in str(caught.value)


def test_deadline_cancels_the_original_job(installed):
    with pytest.raises(ValueError, match="timed out|valid integration plan"):
        advise("cursor", {"goal": "Improve activation", "test": "hang"}, 2, product=Path.cwd())
    assert not os.path.exists((installed / "agent.cwd").read_text())


def test_no_fallback_or_execution_from_current_directory(installed, monkeypatch):
    monkeypatch.chdir(installed)
    monkeypatch.setenv("PATH", f".:{installed}")
    with pytest.raises(ValueError, match="requires 'agent'"):
        advise("cursor", {}, 5, product=Path.cwd())
    with pytest.raises(ValueError, match="Unknown"):
        advise("something", {}, 5, product=Path.cwd())
    with pytest.raises(ValueError, match="timeout"):
        advise("cursor", {}, 0, product=Path.cwd())
    assert not list(installed.glob("*.cwd"))


def test_user_interrupt_is_reported(installed, monkeypatch):
    async def interrupt(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr("aced._init_agents._request", interrupt)
    with pytest.raises(ValueError, match="cancelled"):
        advise("opencode", {}, 30, product=Path.cwd())
    assert not list(installed.glob("*.cwd"))


@pytest.mark.parametrize(
    "bad",
    [
        {"summary": " "},
        {"summary": "x" * 601},
        {"steps": []},
        {"steps": PLAN["steps"] * 15},
        {"steps": [{**PLAN["steps"][0], "capability": "unknown"}]},
        {"steps": [{**PLAN["steps"][0], "verify": "x\ny"}]},
    ],
)
def test_advice_is_bounded_plain_text(bad):
    with pytest.raises(ValueError):
        _validate({**PLAN, **bad})


def test_planner_executable_cannot_come_from_the_product(installed, monkeypatch, tmp_path):
    product = Path.cwd()
    monkeypatch.chdir(tmp_path)
    vendor = product / "node_modules" / ".bin"
    vendor.mkdir(parents=True)
    binary = vendor / "agent"
    binary.write_bytes((installed / "agent").read_bytes())
    binary.chmod(0o700)
    links = tmp_path / "links"
    links.mkdir()
    (links / "agent").symlink_to(binary)
    for entry in [vendor, links]:
        monkeypatch.setenv("PATH", str(entry))
        with pytest.raises(ValueError, match="requires 'agent'"):
            advise("cursor", {"goal": "Improve activation"}, 10, product=product)
    assert not list(vendor.glob("*.cwd"))


@pytest.mark.parametrize("provider", list(PROVIDERS))
def test_cli_creates_kit_with_selected_provider(installed, tmp_path, provider):
    import json
    import subprocess

    product = Path.cwd()
    (product / "feature.py").write_text("import posthog")
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "aced",
            "init",
            str(product),
            "--agent",
            provider,
            "--goal",
            "Improve activation",
            "--metric",
            "activation",
            "--include-source",
            "feature.py",
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=25,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    kit = tmp_path / "product-aced"
    assert report.pop("output") == str(kit)
    assert report == json.loads((kit / "plan.json").read_text())
    assert report["agent"] == provider and report["advice"] == PLAN
    assert report["shared_files"] == ["feature.py"]
    assert "Read back zero allocation." in (kit / "INTEGRATION.md").read_text()


def test_agent_configuration_and_scratch_must_stay_outside_product(installed, monkeypatch):
    product = Path.cwd()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(product / ".settings"))
    with pytest.raises(ValueError, match="CLAUDE_CONFIG_DIR"):
        advise("claude", {}, 5, product=product)
    monkeypatch.setattr("aced._init_agents.gettempdir", lambda: str(product))
    with pytest.raises(ValueError, match="temporary directory"):
        advise("cursor", {}, 5, product=product)
    assert not list(installed.glob("*.cwd"))
