"""Bounded local hints for onboarding. No scripts, network, or Git commands."""

import json
import os
import re
import stat
from contextlib import ExitStack
from itertools import islice
from pathlib import Path
from typing import Any

CAPABILITIES = (
    "checks",
    "deployment",
    "analytics",
    "assignment",
    "rollback",
    "monitoring",
    "approvals",
)
_MAX_ENTRIES = 12_000
_MAX_FILE = 128 * 1024
_MAX_BYTES = 16 * 1024 * 1024
_MAX_DEPTH = 10
_MAX_SHARED_BYTES = 32 * 1024
_SKIP = {
    "node_modules",
    "vendor",
    "dist",
    "build",
    "out",
    "coverage",
    "venv",
    "__pycache__",
    "target",
    "generated",
    "site-packages",
    "aced-integration",
    "secrets",
    "credentials",
}
_STACK = {
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "package.json": "Node.js",
    "tsconfig.json": "TypeScript",
    "go.mod": "Go",
    "Cargo.toml": "Rust",
    "Gemfile": "Ruby",
    "pom.xml": "Java",
    "Dockerfile": "Docker",
    "composer.json": "PHP",
}
_SOURCE = {
    ".py": "Python",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".jsx": "JavaScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".java": "Java",
}
# These patterns yield allowlisted labels only. A dependency is a lead for an
# operator, never proof that an integration is active or safe to use.
_SIGNALS = {
    "analytics": {
        "PostHog": r"\bposthog\b",
        "Segment": r"@segment/analytics|\banalytics\.track\(",
        "Mixpanel": r"\bmixpanel\b",
        "Amplitude": r"@amplitude/|\bamplitude\.track\(",
    },
    "assignment": {
        "LaunchDarkly": r"\b(?:launchdarkly|ldclient)\b",
        "GrowthBook": r"\bgrowthbook\b",
        "Unleash": r"\bunleash(?:-client|-proxy|-sdk)",
        "feature flag API": r"\b(?:get_?feature_?flag|is_?feature_?enabled|is_?flag_?enabled)\(",
    },
    "monitoring": {
        "Sentry": r"@sentry/|\bsentry[-_]sdk\b|\bsentry\.init\(",
        "Prometheus": r"\bprometheus[-_]client\b|\bprom-client\b",
        "Datadog": r"@datadog/|\bddtrace\b",
    },
}
_CI = {
    "checks": {"CI test": r"\b(?:pytest|(?:npm|pnpm|yarn|go|cargo) (?:run )?test)\b"},
    "deployment": {
        "deployment step": (
            r"\b(?:kubectl apply|helm upgrade|vercel deploy|flyctl deploy|aws deploy|"
            r"deploy-pages@|deploy-cloudrun@|deploy-to-azure@)\b|^[ \t]*deploy[ \t]*:"
        ),
    },
    "rollback": {
        "rollback step": r"\b(?:kubectl rollout undo|helm rollback)\b|^[ \t]*rollback[ \t]*:"
    },
    "approvals": {"review step": r"\bmanual-approval@|^[ \t]*when:[ \t]*manual\b"},
}


def _allowed_name(name: str) -> bool:
    return (
        name.lower() not in _SKIP
        and bool(re.fullmatch(r"[A-Za-z0-9_@+-][A-Za-z0-9_@.+-]{0,79}", name))
        and not re.search(
            r"secret|credential|password|(?:private|api)[-_]?key|access[-_]?token|\.min\.",
            name,
            re.I,
        )
    )


def _workflow(path: Path) -> bool:
    return path.parts[:2] == (".github", "workflows") and path.suffix in {".yaml", ".yml"}


def _supported(path: Path) -> bool:
    if path.parts == (".gitlab-ci.yml",):
        return True
    workflow = _workflow(path)
    parts = path.parts[1:] if workflow else path.parts
    return (workflow or path.name in _STACK or path.suffix in _SOURCE) and all(
        _allowed_name(name) for name in parts
    )


def _read_bytes(directory: int, name: str, limit: int) -> bytes | None:
    file = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
    try:
        info = os.fstat(file)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return None
        if info.st_size <= limit:
            with os.fdopen(file, "rb", closefd=False) as stream:
                raw = stream.read(limit + 1)
            if len(raw) <= limit:
                return raw
        raise ValueError("File size limit exceeded.")
    finally:
        os.close(file)


def read_sources(root: Path, paths: list[str]) -> dict[str, str]:
    """Read only explicitly selected product files for optional agent review."""
    if len(paths) > 8 or len(set(paths)) != len(paths):
        raise ValueError("Choose at most 8 distinct source files.")
    selected = {}
    remaining = _MAX_SHARED_BYTES
    for name in paths:
        path = Path(name)
        if (
            path.is_absolute()
            or path.as_posix() != name
            or len(path.parts) > _MAX_DEPTH + 1
            or not _supported(path)
        ):
            raise ValueError("Choose a supported, relative source path inside the product.")
        try:
            # Open each component relative to its verified parent, even during renames.
            with ExitStack() as opened:
                directory = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
                opened.callback(os.close, directory)
                for part in path.parts[:-1]:
                    directory = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                    opened.callback(os.close, directory)
                raw = _read_bytes(directory, path.name, remaining)
        except OSError as error:
            raise ValueError("Cannot open selected source safely.") from error
        except ValueError as error:
            raise ValueError("Selected sources exceed 32 KiB in total.") from error
        if raw is None or re.search(rb"[\x00-\x08\x0b\x0e-\x1f\x7f]", raw):
            raise ValueError("Choose regular, singly linked text files.")
        try:
            selected[name] = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("Selected sources must use UTF-8.") from error
        remaining -= len(raw)
    return selected


def _node(text: str, stack: set[str], commands: set[str]) -> str:
    try:
        manifest = json.loads(text)
    except (ValueError, RecursionError):
        return ""
    if not isinstance(manifest, dict):
        return ""
    deps = {
        name
        for key in ("dependencies", "devDependencies", "optionalDependencies")
        if isinstance(group := manifest.get(key), dict)
        for name in group
    }
    for package, label in {
        "react": "React",
        "next": "Next.js",
        "vue": "Vue",
        "express": "Express",
        "typescript": "TypeScript",
    }.items():
        if package in deps:
            stack.add(label)
    scripts = manifest.get("scripts")
    if isinstance(scripts, dict) and isinstance(scripts.get("test"), str):
        script = scripts["test"].strip()
        if script and "no test specified" not in script.lower():
            manager = str(manifest.get("packageManager", "")).split("@", 1)[0]
            commands.add({"pnpm": "pnpm test", "yarn": "yarn test"}.get(manager, "npm test"))
    return "\n".join(deps)


class _Inventory:
    def __init__(self) -> None:
        self.stack: set[str] = set()
        self.commands: set[str] = set()
        self.capabilities: dict[str, list[str]] = {k: [] for k in CAPABILITIES}
        self.truncated = False
        self.entries = _MAX_ENTRIES
        self.remaining = _MAX_BYTES
        self.count = 0

    def note(self, kind: str, path: Path, signal: str) -> None:
        hints = self.capabilities[kind]
        # A single representative path per signal keeps the report small in monorepos.
        if not any(hint.endswith(f" ({signal})") for hint in hints):
            hints.append(f"{path.as_posix()} ({signal})")

    def inspect(self, path: Path, text: str) -> None:
        name = path.name
        commands: set[str] = set()
        workflow = _workflow(path)
        if workflow or name == ".gitlab-ci.yml":
            self.stack.add("GitHub Actions" if workflow else "GitLab CI")
            text = "\n".join(line.split("#", 1)[0] for line in text.splitlines())
            rules = _CI
        else:
            rules = _SIGNALS
            self.stack.add(_STACK.get(name) or _SOURCE[path.suffix])
            if path.suffix in _SOURCE:
                text = "\n".join(
                    line
                    for line in text.splitlines()
                    if line.lstrip().startswith(("import ", "from ", "use ", "#[test]"))
                    or (
                        not line.lstrip().startswith(("#", "//", "*"))
                        and re.search(r"\b(?:require|import)\(|\.\w+\(", line)
                    )
                )
            if name == "package.json":
                text = _node(text, self.stack, commands)
            elif name in {"pyproject.toml", "requirements.txt"} or path.suffix == ".py":
                if re.search(r"\bpytest\b", text):
                    commands.add("python -m pytest")
                if re.search(r"^[ \t]*(?:from|import) unittest\b", text, re.M):
                    commands.add("python -m unittest discover")
                for framework in ("FastAPI", "Django", "Flask"):
                    if re.search(rf"\b{framework}\b", text, re.I):
                        self.stack.add(framework)
            elif name.endswith("_test.go"):
                commands.add("go test ./...")
            elif path.suffix == ".rs" and "#[test]" in text:
                commands.add("cargo test")
            if re.search(
                r"(?:^test_.*\.py$|_test\.py$|_test\.go$|\.(?:test|spec)\.[jt]sx?$)", name
            ):
                if not commands:
                    self.note("checks", path, "test file")
                # Mock dependencies in tests aren't evidence of product integrations.
                rules = {}
        self.commands.update(commands)
        for command in sorted(commands):
            self.note("checks", path, command)
        for kind, signals in rules.items():
            for label, pattern in signals.items():
                if re.search(pattern, text, re.I | re.M):
                    self.note(kind, path, label)

    def read(self, directory: int, path: Path) -> None:
        try:
            raw = _read_bytes(directory, path.name, min(_MAX_FILE, self.remaining))
        except ValueError:
            self.truncated = True
            return
        if raw is None:
            return
        self.remaining -= len(raw)
        if b"\0" not in raw:
            self.count += 1
            self.inspect(path, raw.decode("utf-8", "ignore"))

    def walk(self, directory: int, parent: Path) -> None:
        with os.scandir(directory) as entries:
            batch = sorted(islice(entries, self.entries + 1), key=lambda item: item.name)
        if len(batch) > self.entries:
            self.entries = 0
            self.truncated = True
            return
        self.entries -= len(batch)
        for item in batch:
            name = item.name
            path = parent / name
            try:
                if item.is_dir(follow_symlinks=False):
                    if path.parts != (".github",) and not _allowed_name(name):
                        continue
                    if len(path.parts) > _MAX_DEPTH:
                        self.truncated = True
                        continue
                    child = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                    try:
                        self.walk(child, path)
                    finally:
                        os.close(child)
                elif item.is_file(follow_symlinks=False) and _supported(path):
                    self.read(directory, path)
            except OSError:
                self.truncated = True


def scan(root: Path) -> dict[str, Any]:
    """Inspect supported regular files in a checkout, including untracked files."""
    inventory = _Inventory()
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        inventory.walk(fd, Path())
    finally:
        os.close(fd)
    return {
        "stack": sorted(inventory.stack),
        "checks": sorted(inventory.commands),
        "capabilities": inventory.capabilities,
        "truncated": inventory.truncated,
        "files_scanned": inventory.count,
    }
