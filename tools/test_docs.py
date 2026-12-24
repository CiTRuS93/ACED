"""Offline regressions for the docs-only staging boundary and link conversion."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import build_docs
from check_docs import Page


class StageSourcesTests(unittest.TestCase):
    def test_discovery_links_survive_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "checkout"
            root.mkdir()
            target = Path(directory) / "staged"
            source = (
                f"[Documentation website]({build_docs.SITE_URL})\n"
                f"[GitHub repository]({build_docs.REPOSITORY})\n"
            )
            (root / "README.md").write_text(source, encoding="utf-8")
            with (
                patch.object(build_docs, "ROOT", root),
                patch.object(build_docs.subprocess, "check_output", return_value="README.md"),
            ):
                build_docs.stage_sources(target)
            self.assertEqual((target / "README.md").read_text(encoding="utf-8"), source)

    def test_only_tracked_public_sources_are_staged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "checkout"
            target = Path(directory) / "staged"
            root.mkdir()
            files = {
                "README.md": "# ACED\n",
                "docs/guide.md": "# Guide\n",
                "docs/local-notes.md": "Untracked local material",
                "docs/runtime.sqlite": "Runtime data",
                "docs/experiments/private.zip": "Unrelated archive",
                "examples/experiment_kit/scratch.py": "Unrelated script",
                "examples/experiment_kit/private.json": "Unrelated data",
                ".env": "Local configuration",
                "src/aced/runtime.py": "# Source stays in GitHub\n",
                "examples/demo.py": "print('fixture')\n",
            }
            for name, content in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            tracked = [name for name in files if name != "docs/local-notes.md"]
            with (
                patch.object(build_docs, "ROOT", root),
                patch.object(
                    build_docs.subprocess, "check_output", return_value="\0".join(tracked)
                ),
            ):
                build_docs.stage_sources(target)
            self.assertEqual(
                {str(path.relative_to(target)) for path in target.rglob("*") if path.is_file()},
                {"README.md", "docs/guide.md", "examples/demo.py"},
            )

    def test_local_docs_and_assets_keep_fragments_and_code_links_remain_external(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "checkout"
            target = Path(directory) / "staged"
            (root / "docs").mkdir(parents=True)
            source = (
                "[Runtime](https://github.com/CiTRuS93/ACED/blob/main/docs/runtime.md#storage)\n"
                "![Image](https://raw.githubusercontent.com/CiTRuS93/ACED/main/docs/image.png)\n"
                "[Code](../src/aced/runtime.py#L10)\n"
                "[Other](https://example.org/guide)\n"
            )
            (root / "docs/guide.md").write_text(source, encoding="utf-8")
            (root / "docs/runtime.md").write_text("# Storage\n", encoding="utf-8")
            (root / "docs/image.png").write_bytes(b"fixture image")
            tracked = ["docs/guide.md", "docs/runtime.md", "docs/image.png", "src/aced/runtime.py"]
            with (
                patch.object(build_docs, "ROOT", root),
                patch.object(
                    build_docs.subprocess, "check_output", return_value="\0".join(tracked)
                ),
            ):
                build_docs.stage_sources(target)
            staged = (target / "docs/guide.md").read_text(encoding="utf-8")
            self.assertIn("[Runtime](runtime.md#storage)", staged)
            self.assertIn("![Image](image.png)", staged)
            self.assertIn(
                "[Code](https://github.com/CiTRuS93/ACED/blob/main/src/aced/runtime.py#L10)", staged
            )
            self.assertIn("[Other](https://example.org/guide)", staged)
            self.assertEqual((root / "docs/guide.md").read_text(encoding="utf-8"), source)


class ExperimentKitTests(unittest.TestCase):
    def test_offline_download_matches_the_staged_files_and_runs_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            staging = Path(directory) / "source"
            extracted = Path(directory) / "kit"
            extracted.mkdir()
            build_docs.stage_sources(staging)
            build_docs.build_experiment_kit(staging)
            self.assertFalse((staging / build_docs.KIT / "README.md").exists())
            with ZipFile(staging / build_docs.ARCHIVE) as archive:
                expected = {
                    "ACED-replay.html",
                    "README.md",
                    "ACED-timeline.svg",
                    "ACED-timeline.png",
                    "LICENSE",
                    *build_docs.KIT_FILES,
                }
                self.assertCountEqual(archive.namelist(), expected)
                for name in build_docs.KIT_FILES:
                    data = archive.read(name)
                    self.assertEqual(data, (staging / build_docs.KIT / name).read_bytes())
                    (extracted / name).write_bytes(data)
                replay = archive.read("ACED-replay.html")
                self.assertIn(b"URL.createObjectURL", replay)
                self.assertNotIn(b"../../../examples/", replay)
                self.assertNotIn(b"googletagmanager.com", replay)
                self.assertNotIn(b"aced-privacy", replay)

            for command, expected_output in [
                (["-m", "unittest", "test_timeline.py"], "OK"),
                (["-I", "recompute_rates.py"], "(+24.95 pp)"),
            ]:
                result = subprocess.run(
                    [sys.executable, *command],
                    cwd=extracted,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, 0, output)
                self.assertIn(expected_output, output)


class PageMetadataTests(unittest.TestCase):
    def test_metadata_parser_preserves_escaped_values_and_duplicate_tags(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "index.html"
            path.write_text(
                "<title>Waits &amp; recovery</title><title>Duplicate</title>"
                '<meta name="description" content="Host &quot;approval&quot; &amp; scope">'
                '<meta name="description" content="Duplicate">',
                encoding="utf-8",
            )
            page = Page(path)
            self.assertEqual(page.titles, ["Waits & recovery", "Duplicate"])
            self.assertEqual(page.descriptions, ['Host "approval" & scope', "Duplicate"])


if __name__ == "__main__":
    unittest.main()
