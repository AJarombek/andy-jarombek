"""
Tests for codehub.py.  They apply its Sheets API requests to a small sheet laid out like CodeHub's Language Use tab,
then evaluate its formulas.
Author: Andrew Jarombek
Date: 12/22/2026
"""

import re
import unittest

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


if __name__ == "__main__":
    unittest.main()
