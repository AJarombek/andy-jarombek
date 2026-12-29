"""
Tests for pr-lines.sh, run against temporary Git repositories.
Author: Andrew Jarombek
Date: 12/23/2026
"""

import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "pr-lines.sh"
sys.path.insert(0, str(ROOT / "codehub"))

import codehub

# Keep the developer's Git configuration (such as commit signing) out of the test repositories.
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def lines(count: int, prefix: str = "line") -> str:
    return "".join(f"{prefix} {i}\n" for i in range(count))


class TestPrLines(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = pathlib.Path(directory.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        self.commit({"README.md": lines(2), "app.py": lines(10)}, "Base")
        self.git("checkout", "-q", "-b", "feature")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=GIT_ENV, check=True, capture_output=True, text=True
        ).stdout

    def commit(self, files: dict[str, str | bytes | None], message: str = "Change") -> None:
        """Write (or, for None, delete) each file, then commit everything."""
        for name, content in files.items():
            path = self.repo / name
            if content is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                path.write_bytes(content)
            else:
                path.write_text(content)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def table(self) -> str:
        return subprocess.run(
            ["bash", str(SCRIPT), "main"], cwd=self.repo, env=GIT_ENV, check=True, capture_output=True, text=True
        ).stdout

    def test_additions_minus_deletions_per_language_sorted_with_a_total(self) -> None:
        self.commit({"app.py": lines(6) + "new\n", "web/main.ts": lines(5), "web/style.css": lines(2)})

        self.assertEqual(
            "| Language | Lines Coded |\n"
            "| --- | ---: |\n"
            "| TypeScript | 5 |\n"
            "| CSS | 2 |\n"
            "| Python | -3 |\n"
            "| **Total** | **4** |\n",
            self.table(),
        )

    def test_counts_sass_and_less_apart_from_css(self) -> None:
        self.commit({"a.css": lines(1), "b.scss": lines(3), "c.sass": lines(1), "d.less": lines(2)})

        self.assertEqual(
            "| Language | Lines Coded |\n"
            "| --- | ---: |\n"
            "| Sass | 4 |\n"
            "| Less | 2 |\n"
            "| CSS | 1 |\n"
            "| **Total** | **7** |\n",
            self.table(),
        )

    def test_leaves_out_lock_files_vendored_code_and_binary_files(self) -> None:
        self.commit(
            {
                "uv.lock": lines(100),
                "web/package-lock.json": lines(50),
                "infra/.terraform.lock.hcl": lines(20),
                "vendor/library.py": lines(30),
                "logo.png": b"\x89PNG\r\n\x1a\n\x00\x00binary",
                "app.py": lines(11),
            }
        )

        self.assertEqual(
            "| Language | Lines Coded |\n| --- | ---: |\n| Python | 1 |\n| **Total** | **1** |\n", self.table()
        )

    def test_renamed_files_and_files_without_a_known_language(self) -> None:
        self.commit({"app.py": None, "notes.md": lines(10), "data.xyz": lines(2), "Dockerfile": lines(1)})

        self.assertEqual(
            "| Language | Lines Coded |\n"
            "| --- | ---: |\n"
            "| Markdown | 10 |\n"
            "| Other | 2 |\n"
            "| Dockerfile | 1 |\n"
            "| Python | -10 |\n"
            "| **Total** | **3** |\n",
            self.table(),
        )

    def test_counts_only_this_branch_since_it_left_main(self) -> None:
        self.commit({"feature.go": lines(4)})
        self.git("checkout", "-q", "main")
        self.commit({"other.rs": lines(40)}, "Someone else's change")
        self.git("checkout", "-q", "feature")

        self.assertIn("| Go | 4 |", self.table())
        self.assertNotIn("Rust", self.table())

    def test_codehub_reads_the_table(self) -> None:
        self.commit({"deploy.sh": lines(3), "Makefile": lines(2), "app.py": lines(12), "data.xyz": lines(7)})
        description = "## Summary\n\nA change.\n\n## Lines Coded\n\n" + self.table()

        self.assertEqual({"Bash": 3, "Make": 2, "Python": 2}, codehub.parse_lines_coded(description))


if __name__ == "__main__":
    unittest.main()
