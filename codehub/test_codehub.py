"""
Tests for codehub.py.  They apply its Sheets API requests to a small sheet laid out like CodeHub's Language Use tab,
then evaluate its formulas.  The end-to-end tests run main() against a fake GitHub search and a fake Sheets API, which
keeps the sheet between runs.
Author: Andrew Jarombek
Date: 12/22/2026
"""

import contextlib
import copy
import datetime
import io
import os
import pathlib
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

import codehub

BODY = """## Summary

The table counts lines with scripts/pr-lines.sh, which prints a Lines Coded table.

## Lines Coded

| Language | Lines Coded |
| --- | ---: |
| HCL | 117 |
| Shell | 14 |
| Other | 33 |
| Makefile | -2 |
| Python | -112 |
| **Total** | **50** |

🤖 Generated with [Claude Code](https://claude.com/claude-code)
"""


def sheet() -> list[list]:
    """A Language Use sheet with three languages and the years 2025 and 2026."""
    return [
        ["", "Lines of Code Written in Language"],
        ["", "Language", 2025, 2026, "Total"],
        ["=A2+1", "Python", 100, 500, "=C3+D3"],
        ["=A3+1", "HCL", 50, 200, "=C4+D4"],
        ["=A4+1", "Bash", 0, 30, "=C5+D5"],
        [],
        [],
        ["", "Code Written Totals"],
        ["", "Filter", 2025, 2026, "Total"],
        ["", "Total", "=SUM(C3:C5)", "=SUM(D3:D5)", "=SUM(C10:D10)"],
    ]


def apply(values: list[list], requests: list[dict]) -> list[list]:
    """Apply insertDimension and updateCells requests the way the Sheets API does, without moving formulas."""
    grid = [list(row) for row in values]
    for request in requests:
        if "insertDimension" in request:
            insert = request["insertDimension"]["range"]
            count = insert["endIndex"] - insert["startIndex"]
            if insert["dimension"] == "ROWS":
                grid[insert["startIndex"] : insert["startIndex"]] = [[] for _ in range(count)]
            else:
                for row in grid:
                    if len(row) > insert["startIndex"]:
                        row[insert["startIndex"] : insert["startIndex"]] = [""] * count
        elif "updateCells" in request:
            update = request["updateCells"]
            row, col = update["start"]["rowIndex"], update["start"]["columnIndex"]
            while len(grid) <= row:
                grid.append([])
            while len(grid[row]) <= col:
                grid[row].append("")
            value = update["rows"][0]["values"][0]["userEnteredValue"]
            grid[row][col] = next(iter(value.values()))
    return grid


def evaluate(grid: list[list], ref: str):
    """Evaluate an A1 cell, supporting the formulas the CodeHub sheet uses: =SUM(range), =A1+1 and =C3+D3."""
    match = re.fullmatch(r"([A-Z]+)(\d+)", ref)
    col = sum((ord(c) - 64) * 26**i for i, c in enumerate(reversed(match[1]))) - 1
    row = int(match[2]) - 1
    value = grid[row][col] if row < len(grid) and col < len(grid[row]) else 0
    if not (isinstance(value, str) and value.startswith("=")):
        return value if value != "" else 0
    expression = value[1:]
    if expression.startswith("SUM("):
        start, end = re.fullmatch(r"SUM\(([A-Z]+\d+):([A-Z]+\d+)\)", expression).groups()
        (c1, r1), (c2, r2) = (re.fullmatch(r"([A-Z]+)(\d+)", c).groups() for c in (start, end))
        columns = [codehub.column_letter(i) for i in range(ord(c1[0]) - 65, ord(c2[0]) - 64)]
        return sum(evaluate(grid, f"{c}{r}") for c in columns for r in range(int(r1), int(r2) + 1))
    total = 0
    for term in expression.split("+"):
        total += int(term) if term.isdigit() else evaluate(grid, term)
    return total


class TestParseLinesCoded(unittest.TestCase):
    def test_counts_languages_except_other_and_total(self) -> None:
        self.assertEqual({"HCL": 117, "Bash": 14, "Make": -2, "Python": -112}, codehub.parse_lines_coded(BODY))

    def test_uses_the_last_lines_coded_section(self) -> None:
        body = "## Lines Coded\n\nSee below.\n\n" + BODY
        self.assertEqual(117, codehub.parse_lines_coded(body)["HCL"])

    def test_stops_at_the_next_heading(self) -> None:
        body = "## Lines Coded\n\n| Go | 5 |\n\n## Notes\n\n| Rust | 9 |\n"
        self.assertEqual({"Go": 5}, codehub.parse_lines_coded(body))

    def test_reads_a_table_after_a_note(self) -> None:
        body = "## Lines Coded\n\nIncluding #93:\n\n| Language | Lines Coded |\n| --- | ---: |\n| YAML | 110 |\n"
        self.assertEqual({"YAML": 110}, codehub.parse_lines_coded(body))

    def test_no_section(self) -> None:
        self.assertIsNone(codehub.parse_lines_coded("## Summary\n\nArchive the repository."))
        self.assertIsNone(codehub.parse_lines_coded(None))


class TestMergedYear(unittest.TestCase):
    def test_uses_eastern_time(self) -> None:
        self.assertEqual(2026, codehub.merged_year("2027-01-01T03:00:00Z"))
        self.assertEqual(2027, codehub.merged_year("2027-01-01T06:00:00Z"))


class TestLoggedUrl(unittest.TestCase):
    def test_uses_the_name_a_renamed_repository_was_logged_under(self) -> None:
        self.assertEqual(
            "https://github.com/AJarombek/jarombek-capital/pull/187",
            codehub.logged_url("https://github.com/AJarombek/jarombek-capital-archive/pull/187"),
        )

    def test_leaves_other_repositories_alone(self) -> None:
        for url in (
            "https://github.com/AJarombek/jarombek-capital/pull/4",
            "https://github.com/AJarombek/family/pull/3",
        ):
            self.assertEqual(url, codehub.logged_url(url))


class TestPlanUpdate(unittest.TestCase):
    def test_adds_and_subtracts_existing_languages(self) -> None:
        grid = apply(sheet(), codehub.plan_update(sheet(), 0, {("HCL", 2026): 117, ("Python", 2026): -112}).requests)

        self.assertEqual(317, evaluate(grid, "D4"))
        self.assertEqual(388, evaluate(grid, "D3"))
        self.assertEqual(388 + 317 + 30, evaluate(grid, "D10"))
        self.assertEqual("=C3+D3", grid[2][4], "row totals are left alone")

    def test_never_goes_below_zero(self) -> None:
        plan = codehub.plan_update(sheet(), 0, {("HCL", 2026): -1000, ("Zig", 2026): -5})
        grid = apply(sheet(), plan.requests)

        self.assertEqual(0, evaluate(grid, "D4"))
        self.assertEqual(0, evaluate(grid, "D6"))
        self.assertEqual(500 + 30, evaluate(grid, "D11"))
        self.assertIn("HCL 2026: 200 → 0 (-200 of -1000)", plan.changes)

    def test_adds_a_new_language_inside_the_totals(self) -> None:
        plan = codehub.plan_update(sheet(), 0, {("Rattle", 2026): 235})
        grid = apply(sheet(), plan.requests)

        self.assertEqual("Rattle", grid[5][1])
        self.assertEqual(4, evaluate(grid, "A6"))
        self.assertEqual(235, evaluate(grid, "D6"))
        self.assertEqual(235, evaluate(grid, "E6"))
        self.assertEqual(500 + 200 + 30 + 235, evaluate(grid, "D11"))
        self.assertEqual(150 + 730 + 235, evaluate(grid, "E11"))
        self.assertIn("Add language rows Rattle", plan.changes)

    def test_adds_a_new_year_before_total(self) -> None:
        plan = codehub.plan_update(sheet(), 0, {("Python", 2027): 40})
        grid = apply(sheet(), plan.requests)

        self.assertEqual(2027, grid[1][4])
        self.assertEqual("Total", grid[1][5])
        self.assertEqual(2027, grid[8][4])
        self.assertEqual(40, evaluate(grid, "E3"))
        self.assertEqual(0, evaluate(grid, "E4"))
        self.assertEqual(640, evaluate(grid, "F3"))
        self.assertEqual(40, evaluate(grid, "E10"))
        self.assertEqual(150 + 730 + 40, evaluate(grid, "F10"))

    def test_adds_a_new_year_and_language_together(self) -> None:
        grid = apply(sheet(), codehub.plan_update(sheet(), 0, {("Zig", 2027): 7, ("HCL", 2026): 1}).requests)

        self.assertEqual(7, evaluate(grid, "E6"))
        self.assertEqual(7, evaluate(grid, "F6"))
        self.assertEqual(7, evaluate(grid, "E11"))
        self.assertEqual(150 + 731 + 7, evaluate(grid, "F11"))

    def test_rejects_skipped_and_earlier_years(self) -> None:
        with self.assertRaises(ValueError):
            codehub.plan_update(sheet(), 0, {("Python", 2028): 1})
        with self.assertRaises(ValueError):
            codehub.plan_update(sheet(), 0, {("Python", 2020): 1})

    def test_nothing_to_add(self) -> None:
        self.assertEqual([], codehub.plan_update(sheet(), 0, {("Python", 2026): 0}).requests)


class TestLogRows(unittest.TestCase):
    def test_records_each_pull_request(self) -> None:
        prs = [
            codehub.PullRequest("https://github.com/AJarombek/a/pull/1", "2026-12-22T19:00:00Z", BODY),
            codehub.PullRequest("https://github.com/AJarombek/a/pull/2", "2026-12-22T19:10:00Z", BODY),
            codehub.PullRequest("https://github.com/AJarombek/a/pull/3", "2026-12-22T19:20:00Z", "Archive it."),
        ]
        rows, deltas = codehub.log_rows(prs, {prs[1].url: "Entered by hand"})

        self.assertEqual(["Added", "Skipped: Entered by hand", "No Lines Coded table"], [row[4] for row in rows])
        self.assertEqual({("HCL", 2026): 117, ("Bash", 2026): 14, ("Make", 2026): -2, ("Python", 2026): -112}, deltas)

    def test_creates_the_log_tab_once(self) -> None:
        requests = codehub.log_requests({"Language Use": {"sheetId": 0}}, [["url", "2026", 2026, "", "Added"]])
        self.assertEqual("Merged PRs", requests[0]["addSheet"]["properties"]["title"])
        self.assertEqual(2, len(requests[1]["appendCells"]["rows"]))

        requests = codehub.log_requests({"Merged PRs": {"sheetId": 5}}, [["url", "2026", 2026, "", "Added"]])
        self.assertEqual([5], [request["appendCells"]["sheetId"] for request in requests])


class TestParseCorrections(unittest.TestCase):
    def test_reads_each_change_with_codehub_names(self) -> None:
        corrections = codehub.parse_corrections(["sass-as-css | 2026 | CSS +194, Sass -194, Shell +2 | #78, #117"])
        self.assertEqual(
            [codehub.Correction("sass-as-css", 2026, {"CSS": 194, "Sass": -194, "Bash": 2}, "#78, #117")], corrections
        )

    def test_adds_a_language_named_twice(self) -> None:
        (correction,) = codehub.parse_corrections(["twice | 2026 | CSS +5, CSS -2 | Two PRs"])
        self.assertEqual({"CSS": 3}, correction.lines)

    def test_rejects_entries_it_cannot_read(self) -> None:
        for entry in (
            "no-year | CSS +1 | Reason",
            "bad-year | 26 | CSS +1 | Reason",
            "no-sign | 2026 | CSS 1 | Reason",
            "no-reason | 2026 | CSS +1 |",
            "bad name | 2026 | CSS +1 | Reason",
            "extra | 2026 | CSS +1 | Reason | More",
        ):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                codehub.parse_corrections([entry])

    def test_rejects_a_name_used_twice(self) -> None:
        with self.assertRaises(ValueError):
            codehub.parse_corrections(["fix | 2026 | CSS +1 | A", "fix | 2025 | CSS +1 | B"])


class HTTPError(Exception):
    """What raise_for_status raises for an error response."""


class FakeResponse:
    def __init__(self, status: int, body: dict):
        self.status = status
        self.body = body

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise HTTPError(self.status)

    def json(self) -> dict:
        return self.body


ERROR = FakeResponse(503, {"error": {"message": "Try again later"}})


class FakeGitHub:
    """GitHub's issue search over `items`, which are in the order the pull requests were created."""

    TOKEN = "github-token"

    def __init__(self):
        self.items: list[dict] = []
        self.failing_page: int | None = None

    def merge(self, url: str, merged_at: str | None, body: str | None, author: str = codehub.AUTHOR) -> None:
        self.items.append({"html_url": url, "pull_request": {"merged_at": merged_at}, "body": body, "author": author})

    def get(self, url: str, params: dict, headers: dict, timeout: int) -> FakeResponse:
        if url != "https://api.github.com/search/issues" or headers["Authorization"] != f"Bearer {self.TOKEN}":
            return FakeResponse(401, {"message": "Bad credentials"})
        if params["page"] == self.failing_page:
            return ERROR

        found = self.items
        for term in params["q"].split():
            if term == "is:merged":
                found = [item for item in found if item["pull_request"]["merged_at"]]
            elif term.startswith("author:"):
                found = [item for item in found if item["author"] == term.removeprefix("author:")]
            elif term.startswith("merged:>="):
                since = term.removeprefix("merged:>=")
                found = [item for item in found if (item["pull_request"]["merged_at"] or "")[:10] >= since]
        end = params["page"] * params["per_page"]
        return FakeResponse(200, {"total_count": len(found), "items": found[end - params["per_page"] : end]})


class FakeSheets:
    """The Sheets API for one spreadsheet.  A batch update applies all of its requests or, if one is rejected, none."""

    URL = f"https://sheets.googleapis.com/v4/spreadsheets/{codehub.SPREADSHEET_ID}"

    def __init__(self):
        self.tabs: dict[str, dict] = {codehub.LANGUAGE_SHEET: {"sheetId": 0, "grid": sheet()}}
        self.failing_read: str | None = None
        self.rejected_request: str | None = None

    def get(self, url: str, params: dict) -> FakeResponse:
        path = url.removeprefix(self.URL)
        if path == self.failing_read:
            return ERROR
        if path == "":
            properties = [{"title": title, "sheetId": tab["sheetId"]} for title, tab in self.tabs.items()]
            return FakeResponse(200, {"sheets": [{"properties": item} for item in properties]})

        title = re.fullmatch(r"/values/'(.+)'", path)[1]
        if title not in self.tabs:
            return FakeResponse(400, {"error": {"message": f"Unable to parse range: {title}"}})
        render = (lambda value: value) if params.get("valueRenderOption") == "UNFORMATTED_VALUE" else str
        grid = self.tabs[title]["grid"]
        values = [[render(self.shown(grid, r, c)) for c in range(len(row))] for r, row in enumerate(grid)]
        # Like the API, leave "values" out when the tab is empty.
        return FakeResponse(200, {"values": values} if values else {})

    @staticmethod
    def shown(grid: list[list], row: int, col: int):
        return evaluate(grid, f"{codehub.column_letter(col)}{row + 1}") if grid[row][col] != "" else ""

    def post(self, url: str, json: dict) -> FakeResponse:
        if url != f"{self.URL}:batchUpdate":
            return FakeResponse(404, {})
        tabs = copy.deepcopy(self.tabs)
        for request in json["requests"]:
            ((kind, details),) = request.items()
            if kind == self.rejected_request:
                return FakeResponse(400, {"error": {"message": f"Invalid {kind}"}})
            if kind == "addSheet":
                tabs[details["properties"]["title"]] = {"sheetId": details["properties"]["sheetId"], "grid": []}
                continue
            sheet_id = (details.get("range") or details.get("start") or details)["sheetId"]
            tab = next(tab for tab in tabs.values() if tab["sheetId"] == sheet_id)
            if kind == "appendCells":
                tab["grid"] += [
                    [next(iter(cell["userEnteredValue"].values())) for cell in row["values"]] for row in details["rows"]
                ]
            else:
                tab["grid"] = apply(tab["grid"], [request])
        self.tabs = tabs
        return FakeResponse(200, {})


def fake_modules(github: FakeGitHub, sheets: FakeSheets) -> dict[str, types.ModuleType]:
    """The parts of requests and google.auth that codehub.py imports, which CI doesn't install."""
    names = ("requests", "google", "google.auth", "google.auth.transport", "google.auth.transport.requests")
    modules = {name: types.ModuleType(name) for name in names}
    modules["requests"].get = github.get
    modules["google"].auth = modules["google.auth"]
    modules["google.auth"].default = lambda scopes: (types.SimpleNamespace(scopes=scopes), "project")
    modules["google.auth.transport.requests"].AuthorizedSession = lambda credentials: sheets
    return modules


class Today(datetime.date):
    @classmethod
    def today(cls) -> datetime.date:
        return datetime.date(2026, 12, 26)


def table(**lines: int) -> str:
    """A pull request description that ends with these lines coded."""
    rows = "".join(f"| {language} | {count} |\n" for language, count in lines.items())
    return f"## Lines Coded\n\n| Language | Lines Coded |\n| --- | ---: |\n{rows}"


class TestMain(unittest.TestCase):
    REPOSITORY = "https://github.com/AJarombek/example"

    def setUp(self) -> None:
        self.github = FakeGitHub()
        self.sheets = FakeSheets()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.skip_file = pathlib.Path(folder.name, "skips.txt")
        self.skip_file.write_text("")
        self.corrections_file = pathlib.Path(folder.name, "corrections.txt")
        self.corrections_file.write_text("")

    def run_codehub(self, *args: str) -> str:
        """Run main() on 12/26/2026 with these arguments, and return what it prints."""
        output = io.StringIO()
        with (
            mock.patch.dict(sys.modules, fake_modules(self.github, self.sheets)),
            mock.patch.dict(os.environ, {"GITHUB_TOKEN": FakeGitHub.TOKEN}),
            mock.patch.object(sys, "argv", ["codehub.py", *args]),
            mock.patch.object(datetime, "date", Today),
            # main() reads the skips.txt next to codehub.py.
            mock.patch.object(codehub, "__file__", str(self.skip_file.with_name("codehub.py"))),
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(0, codehub.main())
        return output.getvalue()

    def cell(self, ref: str):
        return evaluate(self.sheets.tabs[codehub.LANGUAGE_SHEET]["grid"], ref)

    def log(self) -> list[list]:
        """The rows of the Merged PRs tab, without its header."""
        return self.sheets.tabs[codehub.LOG_SHEET]["grid"][1:]

    def assert_unchanged(self, before: dict) -> None:
        self.assertEqual(before, self.sheets.tabs)

    def test_adds_lines_and_logs_pull_requests_once(self) -> None:
        url = f"{self.REPOSITORY}/pull/1"
        self.github.merge(url, "2026-12-24T15:00:00Z", BODY)

        self.run_codehub()

        self.assertEqual([388, 317, 44], [self.cell(ref) for ref in ("D3", "D4", "D5")])
        self.assertEqual("Make", self.cell("B6"))
        self.assertEqual(388 + 317 + 44, self.cell("D11"))
        self.assertEqual(codehub.LOG_HEADER, self.sheets.tabs[codehub.LOG_SHEET]["grid"][0])
        lines = "HCL +117, Bash +14, Make -2, Python -112"
        self.assertEqual([[url, "2026-12-24T15:00:00Z", 2026, lines, "Added"]], self.log())

        after_first_run = copy.deepcopy(self.sheets.tabs)
        output = self.run_codehub()

        self.assert_unchanged(after_first_run)
        self.assertIn("No new merged pull requests since 2026-12-19", output)

    def test_later_run_adds_only_the_new_pull_request(self) -> None:
        self.github.merge(f"{self.REPOSITORY}/pull/1", "2026-12-24T15:00:00Z", table(Python=10, Zig=3))
        self.run_codehub()
        self.github.merge(f"{self.REPOSITORY}/pull/2", "2027-01-02T15:00:00Z", table(Python=5, Zig=4))
        self.run_codehub()

        # The first run added a row for Zig, and the second a column for 2027.
        self.assertEqual([510, 5], [self.cell("D3"), self.cell("E3")])
        self.assertEqual(["Zig", 3, 4, 7], [self.cell(ref) for ref in ("B6", "D6", "E6", "F6")])
        self.assertEqual([743, 9, 150 + 743 + 9], [self.cell(ref) for ref in ("D11", "E11", "F11")])
        self.assertEqual([f"{self.REPOSITORY}/pull/{n}" for n in (1, 2)], [row[0] for row in self.log()])

    def test_adds_a_reused_url_with_another_merge_time(self) -> None:
        url = f"{self.REPOSITORY}/pull/1"
        self.github.merge(url, "2026-12-22T15:00:00Z", table(Python=10))
        self.run_codehub()
        # The repository was deleted, and a new one with its name has its own first pull request.
        self.github.items.clear()
        self.github.merge(url, "2026-12-24T15:00:00Z", table(Python=7))
        self.run_codehub()

        self.assertEqual(517, self.cell("D3"))
        self.assertEqual(["2026-12-22T15:00:00Z", "2026-12-24T15:00:00Z"], [row[1] for row in self.log()])

    def test_does_not_add_a_logged_pull_request_again_after_its_repository_is_renamed(self) -> None:
        self.github.merge("https://github.com/AJarombek/jarombek-capital/pull/187", "2026-12-22T15:00:00Z", table(Go=9))
        self.run_codehub()
        before = copy.deepcopy(self.sheets.tabs)
        self.github.items[0]["html_url"] = "https://github.com/AJarombek/jarombek-capital-archive/pull/187"
        self.run_codehub()

        self.assert_unchanged(before)

    def test_a_skip_does_not_apply_to_another_pull_request_that_reuses_its_url(self) -> None:
        url = f"{self.REPOSITORY}/pull/1"
        self.skip_file.write_text(f"{url}=Entered by hand\n")
        self.github.merge(url, "2026-12-22T15:00:00Z", table(Python=10))
        self.run_codehub()
        self.github.items.clear()
        self.github.merge(url, "2026-12-24T15:00:00Z", table(Python=7))
        self.run_codehub()

        self.assertEqual(["Skipped: Entered by hand", "Added"], [row[4] for row in self.log()])
        self.assertEqual(507, self.cell("D3"))

    def test_a_skip_given_on_the_command_line_applies_to_a_reused_url(self) -> None:
        url = f"{self.REPOSITORY}/pull/1"
        self.github.merge(url, "2026-12-22T15:00:00Z", table(Python=10))
        self.run_codehub()
        self.github.items.clear()
        self.github.merge(url, "2026-12-24T15:00:00Z", table(Python=7))
        self.run_codehub("--skip", f"{url}=Entered by hand")

        self.assertEqual(["Added", "Skipped: Entered by hand"], [row[4] for row in self.log()])
        self.assertEqual(510, self.cell("D3"))

    def test_records_skipped_pull_requests_without_their_lines(self) -> None:
        for n in (1, 2, 3):
            self.github.merge(f"{self.REPOSITORY}/pull/{n}", f"2026-12-24T0{n}:00:00Z", table(Python=n))
        self.skip_file.write_text(f"# Entered already\n\n{self.REPOSITORY}/pull/1=Lines = #9's lines\n")

        self.run_codehub("--skip", f"{self.REPOSITORY}/pull/2=Entered by hand")

        self.assertEqual(503, self.cell("D3"))
        self.assertEqual(
            ["Skipped: Lines = #9's lines", "Skipped: Entered by hand", "Added"], [row[4] for row in self.log()]
        )

        # They're logged, so a run without the skips doesn't add them either.
        self.skip_file.write_text("")
        self.run_codehub()
        self.assertEqual(503, self.cell("D3"))

    def test_does_not_count_a_table_added_after_the_pull_request_was_logged(self) -> None:
        self.github.merge(f"{self.REPOSITORY}/pull/1", "2026-12-24T15:00:00Z", None)
        self.run_codehub()
        self.github.items[0]["body"] = table(Python=10)
        self.run_codehub()

        self.assertEqual(500, self.cell("D3"))
        self.assertEqual(["No Lines Coded table"], [row[4] for row in self.log()])

    def test_dry_run_prints_the_changes_without_making_them(self) -> None:
        self.github.merge(f"{self.REPOSITORY}/pull/1", "2026-12-24T15:00:00Z", table(Python=10, Zig=3))
        before = copy.deepcopy(self.sheets.tabs)

        output = self.run_codehub("--dry-run")

        self.assert_unchanged(before)
        self.assertIn(f"{self.REPOSITORY}/pull/1 (2026): Added | Python +10, Zig +3", output)
        self.assertIn("Python 2026: 500 → 510 (+10)", output)

        # The pull request wasn't logged, so the next run still adds it.
        self.run_codehub()
        self.assertEqual(510, self.cell("D3"))

    def test_applies_a_correction_once_and_logs_it(self) -> None:
        self.corrections_file.write_text(
            "# NAME | YEAR | LINES | REASON\n\nbash-as-hcl | 2026 | HCL -20, Shell +20 | Counted Bash as HCL\n"
        )

        output = self.run_codehub()

        self.assertEqual([180, 50], [self.cell("D4"), self.cell("D5")])
        self.assertEqual(500 + 180 + 50, self.cell("D10"))
        ((name, applied, year, lines, status),) = self.log()
        self.assertEqual(
            ["correction:bash-as-hcl", 2026, "HCL -20, Bash +20", "Correction: Counted Bash as HCL"],
            [name, year, lines, status],
        )
        self.assertRegex(applied, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertIn("HCL 2026: 200 → 180 (-20)", output)

        before = copy.deepcopy(self.sheets.tabs)
        output = self.run_codehub()
        self.assert_unchanged(before)
        self.assertIn("no new corrections", output)

    def test_applies_a_correction_with_new_pull_requests(self) -> None:
        self.github.merge(f"{self.REPOSITORY}/pull/1", "2026-12-24T15:00:00Z", table(Python=10))
        self.corrections_file.write_text("python-undercount | 2025 | Python +7 | Entered too few\n")

        self.run_codehub()

        self.assertEqual([107, 510], [self.cell("C3"), self.cell("D3")])
        self.assertEqual([f"{self.REPOSITORY}/pull/1", "correction:python-undercount"], [row[0] for row in self.log()])

    def test_a_correction_never_takes_a_year_below_zero(self) -> None:
        self.corrections_file.write_text("bash-too-high | 2026 | Shell -45 | Counted twice\n")
        output = self.run_codehub()

        self.assertEqual(0, self.cell("D5"))
        self.assertIn("Bash 2026: 30 → 0 (-30 of -45)", output)

    def test_dry_run_prints_a_correction_without_applying_it(self) -> None:
        self.corrections_file.write_text("bash-as-hcl | 2026 | HCL -20, Shell +20 | Counted Bash as HCL\n")
        before = copy.deepcopy(self.sheets.tabs)

        output = self.run_codehub("--dry-run")

        self.assert_unchanged(before)
        self.assertIn("correction:bash-as-hcl (2026): Correction: Counted Bash as HCL | HCL -20, Bash +20", output)
        self.run_codehub()
        self.assertEqual(180, self.cell("D4"))

    def test_a_correction_it_cannot_read_stops_the_run_before_anything_is_written(self) -> None:
        self.github.merge(f"{self.REPOSITORY}/pull/1", "2026-12-24T15:00:00Z", table(Python=10))
        self.corrections_file.write_text("bash-as-hcl | 2026 | HCL 20 | Missing its sign\n")
        before = copy.deepcopy(self.sheets.tabs)

        with self.assertRaises(ValueError):
            self.run_codehub()
        self.assert_unchanged(before)

    def test_reads_every_page_and_logs_the_oldest_merge_first(self) -> None:
        start = datetime.datetime(2026, 12, 20, tzinfo=datetime.UTC)
        for count in (100, 250):
            with self.subTest(count=count):
                self.github, self.sheets = FakeGitHub(), FakeSheets()
                # The first pull request created is the last one merged.
                for n in range(count, 0, -1):
                    merged_at = (start + datetime.timedelta(minutes=n)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    self.github.merge(f"{self.REPOSITORY}/pull/{n}", merged_at, table(Python=1))

                self.run_codehub()

                self.assertEqual(500 + count, self.cell("D3"))
                expected = [f"{self.REPOSITORY}/pull/{n}" for n in range(1, count + 1)]
                self.assertEqual(expected, [row[0] for row in self.log()])

    def test_reads_my_pull_requests_merged_in_the_last_week_or_since_a_date(self) -> None:
        self.github.merge(f"{self.REPOSITORY}/pull/1", "2026-12-10T15:00:00Z", table(Python=1))
        self.github.merge(f"{self.REPOSITORY}/pull/2", "2026-12-18T15:00:00Z", table(Python=10))
        self.github.merge(f"{self.REPOSITORY}/pull/3", "2026-12-19T15:00:00Z", table(Python=100))
        self.github.merge(f"{self.REPOSITORY}/pull/4", None, table(Python=1000))
        self.github.merge(f"{self.REPOSITORY}/pull/5", "2026-12-24T15:00:00Z", table(Python=1000), author="someone")

        self.run_codehub()
        self.assertEqual(600, self.cell("D3"))

        self.run_codehub("--since", "2026-12-18")
        self.assertEqual(610, self.cell("D3"))

    def test_a_read_error_stops_the_run_before_anything_is_written(self) -> None:
        for n in range(150):
            self.github.merge(f"{self.REPOSITORY}/pull/{n}", "2026-12-23T15:00:00Z", table(Python=1))
        self.run_codehub()
        self.github.merge(f"{self.REPOSITORY}/pull/150", "2026-12-24T15:00:00Z", table(Python=1))
        before = copy.deepcopy(self.sheets.tabs)

        failures = [(self.github, "failing_page", page) for page in (1, 2)]
        reads = ("", f"/values/'{codehub.LOG_SHEET}'", f"/values/'{codehub.LANGUAGE_SHEET}'")
        failures += [(self.sheets, "failing_read", read) for read in reads]
        for service, setting, value in failures:
            with self.subTest(service=type(service).__name__, failing=value):
                with mock.patch.object(service, setting, value), self.assertRaises(HTTPError):
                    self.run_codehub()
                self.assert_unchanged(before)

    def test_a_rejected_update_changes_neither_the_counts_nor_the_log(self) -> None:
        self.github.merge(f"{self.REPOSITORY}/pull/1", "2026-12-24T15:00:00Z", table(Python=10))
        before = copy.deepcopy(self.sheets.tabs)

        # Rejecting either half of the update must also leave out the other half.
        for kind in ("updateCells", "appendCells"):
            with self.subTest(rejected=kind):
                with mock.patch.object(self.sheets, "rejected_request", kind), self.assertRaises(HTTPError):
                    self.run_codehub()
                self.assert_unchanged(before)

        self.run_codehub()
        self.assertEqual(510, self.cell("D3"))
        self.assertEqual(1, len(self.log()))


if __name__ == "__main__":
    unittest.main()
