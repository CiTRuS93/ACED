"""Local inventory only. No model access or project execution."""

import json
import os
from pathlib import Path

import pytest

from aced import _init_scan as inventory


def write(root: Path, path: str, text: str) -> Path:
    location = root / path
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_text(text)
    return location


def test_scan_monorepo_recognizes_signals_without_copying_or_running_scripts(tmp_path):
    marker = tmp_path / "should-not-exist"
    write(
        tmp_path,
        "frontend/package.json",
        json.dumps(
            {
                "packageManager": "pnpm@10",
                "scripts": {"test": f"touch {marker}", "onboarding": "PRIVATE"},
                "dependencies": {"react": "18", "posthog-js": "2", "@sentry/browser": "latest"},
                "devDependencies": {"typescript": "latest"},
            }
        ),
    )
    write(tmp_path, "api/requirements.txt", "fastapi\npytest\n")
    write(tmp_path, "api/main.py", f"from launchdarkly import client\nopen('{marker}', 'w')")
    write(
        tmp_path,
        ".github/workflows/release.yml",
        "jobs:\n  deploy:\n    steps:\n"
        "      - uses: org/manual-approval@v1\n"
        "      - run: helm upgrade hello PRIVATE\n"
        "      - run: helm rollback hello\n",
    )
    result = inventory.scan(tmp_path)
    assert result == inventory.scan(tmp_path)
    assert result["stack"] == [
        "FastAPI",
        "GitHub Actions",
        "Node.js",
        "Python",
        "React",
        "TypeScript",
    ]
    assert result["checks"] == ["pnpm test", "python -m pytest"]
    hints = result["capabilities"]
    assert tuple(hints) == inventory.CAPABILITIES
    assert all(hints.values())
    assert hints["analytics"] == ["frontend/package.json (PostHog)"]
    assert hints["assignment"] == ["api/main.py (LaunchDarkly)"]
    assert result["files_scanned"] == 4
    assert not result["truncated"]
    assert not marker.exists()
    assert str(tmp_path) not in json.dumps(result)
    assert "PRIVATE" not in json.dumps(result)


def test_scan_distinguishes_workflow_and_analytics_from_exposure_controls(tmp_path):
    write(tmp_path, ".github/workflows/ci.yaml", "# deploy:\n  - run: npm test")
    write(tmp_path, "app.ts", "// import '@sentry/node'\nimport ph from 'posthog-js'")
    write(tmp_path, "Dockerfile", "FROM test")
    write(tmp_path, "api.test.ts", "import client from 'launchdarkly-js-client-sdk'")
    findings = inventory.scan(tmp_path)["capabilities"]
    assert findings["checks"] and findings["analytics"]
    assert all(
        not findings[k] for k in ("deployment", "assignment", "monitoring", "rollback", "approvals")
    )
    write(tmp_path, "flags.ts", "export const beta = ph.isFeatureEnabled('beta')")
    assert inventory.scan(tmp_path)["capabilities"]["assignment"] == ["flags.ts (feature flag API)"]


def test_scan_skips_sensitive_paths_and_special_files(tmp_path):
    repo = tmp_path / "repo"
    target = write(tmp_path, "outside/app.py", "import posthog")
    for path in [
        ".env.py",
        "secret-key.py",
        "credentials.py",
        ".git/task.py",
        "dist/task.py",
        "node_modules/task.js",
        ".venv/app.py",
        ".aced/foo.py",
        "aced-integration/host.py",
        "app\nREADME.py",
        "untrusted(app).py",
    ]:
        write(repo, path, "import posthog")
    (repo / "link.py").symlink_to(target)
    (repo / "linkdir").symlink_to(target.parent, target_is_directory=True)
    (repo / "hardlink.py").hardlink_to(write(tmp_path, "linked.py", "import posthog"))
    (repo / "binary.go").write_bytes(b"import posthog\0")
    os.mkfifo(repo / "pipe.ts")
    result = inventory.scan(repo)
    assert result["files_scanned"] == 0
    assert result["stack"] == []
    assert not any(result["capabilities"].values())
    with pytest.raises(OSError):
        inventory.scan(repo / "linkdir")


@pytest.mark.parametrize("manifest", ["{", "[]", '{"scripts":{"test":"echo no test specified"}}'])
def test_malformed_package_or_placeholder_scripts_offer_no_checks(tmp_path, manifest):
    write(tmp_path, "package.json", manifest)
    result = inventory.scan(tmp_path)
    assert not result["checks"]
    assert not any(result["capabilities"].values())


def test_other_stacks_and_gitlab(tmp_path):
    write(tmp_path, ".gitlab-ci.yml", "ship:\n  when: manual\n  script: kubectl apply")
    write(tmp_path, "service/main_test.go", "package main")
    write(tmp_path, "api/lib.rs", "#[test]\nfn it_works() {}")
    write(tmp_path, "lib/test_module.py", "from unittest import TestCase")
    result = inventory.scan(tmp_path)
    assert result["checks"] == ["cargo test", "go test ./...", "python -m unittest discover"]
    assert result["capabilities"]["approvals"] and result["capabilities"]["deployment"]


def test_bounds_traversal_and_bytes(tmp_path, monkeypatch):
    write(tmp_path, "deep/" * 11 + "hidden.py", "import posthog")
    write(tmp_path, "a.py", "a" * (inventory._MAX_FILE + 1))
    assert inventory.scan(tmp_path)["truncated"]
    for path in ("b.py", "c.py"):
        write(tmp_path, path, "import posthog")
    monkeypatch.setattr(inventory, "_MAX_BYTES", 20)
    result = inventory.scan(tmp_path)
    assert result["files_scanned"] == 1
    assert result["truncated"]
    monkeypatch.setattr(inventory, "_MAX_ENTRIES", 2)
    result = inventory.scan(tmp_path)
    assert result["files_scanned"] == 0 and result["truncated"]


def test_read_sources_returns_only_selected_files_without_executing(tmp_path):
    selected = {
        "src/app.py": "raise RuntimeError('לא להריץ')\r\n",
        "package.json": "{}",
        ".github/workflows/test.yml": "run: npm test",
        ".gitlab-ci.yml": "script: pytest",
    }
    for path, text in selected.items():
        write(tmp_path, path, text)
    write(tmp_path, "other.py", "PRIVATE")
    assert inventory.read_sources(tmp_path, []) == {}
    assert inventory.read_sources(tmp_path, list(selected)) == selected


def test_read_sources_enforces_total_bytes_and_unique_count(tmp_path):
    paths = [f"{i}.ts" for i in range(9)]
    for name in paths:
        write(tmp_path, name, "é" * 2048)
    assert len(inventory.read_sources(tmp_path, paths[:8])) == 8
    with pytest.raises(ValueError, match="8"):
        inventory.read_sources(tmp_path, paths)
    with pytest.raises(ValueError, match="distinct"):
        inventory.read_sources(tmp_path, ["1.ts", "1.ts"])
    write(tmp_path, "7.ts", "é" * 2048 + "x")
    with pytest.raises(ValueError, match="32 KiB"):
        inventory.read_sources(tmp_path, paths[:8])


def test_read_sources_rejects_unsupported_or_noncanonical_paths(tmp_path):
    repo = tmp_path / "repo"
    for name in (
        "src/../app.py",
        "../outside.py",
        "./app.py",
        "src//app.py",
        "deep/" * 11 + "app.py",
        ".env.py",
        "src/.hidden/app.py",
        ".github/other.py",
        ".github/workflows/.hidden.yml",
        "dist/script.js",
        "foo.min.js",
        "private-key.py",
        "API_KEY.ts",
        "secret/subdir/app.py",
        "README.md",
    ):
        write(repo, name, "PRIVATE")
        with pytest.raises(ValueError, match="relative source"):
            inventory.read_sources(repo, [name])
    with pytest.raises(ValueError, match="relative source"):
        inventory.read_sources(repo, [str(repo / "app.py")])


def test_read_sources_rejects_links_special_files_and_nontext(tmp_path):
    target = write(tmp_path, "outside/app.py", "PRIVATE")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "link.py").symlink_to(target)
    (repo / "linkdir").symlink_to(target.parent, target_is_directory=True)
    (repo / "hard.py").hardlink_to(write(tmp_path, "linked.py", "PRIVATE"))
    (repo / "dir.js").mkdir()
    os.mkfifo(repo / "pipe.go")
    (repo / "binary.py").write_bytes(b"abc\0def")
    (repo / "invalid.py").write_bytes(b"\xff")
    for name in (
        "link.py",
        "linkdir/app.py",
        "hard.py",
        "dir.js",
        "pipe.go",
        "binary.py",
        "invalid.py",
        "missing.py",
    ):
        with pytest.raises(ValueError):
            inventory.read_sources(repo, [name])
    with pytest.raises(ValueError):
        inventory.read_sources(repo / "linkdir", ["app.py"])
