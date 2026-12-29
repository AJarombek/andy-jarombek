"""
Add the lines coded in merged pull requests to the CodeHub spreadsheet.

Each pull request description ends with a "Lines Coded" table (see scripts/pr-lines.sh in each repository).  Its
counts, except "Other", are added to that language's cell for the year the pull request merged.  Every pull request
handled is recorded in the spreadsheet's "Merged PRs" tab, so it's never counted twice.  Corrections in corrections.txt
are applied and recorded the same way, once each.

Author: Andrew Jarombek
Date: 12/22/2026
"""

import argparse
import datetime
import os
import pathlib
import re
import sys
import zoneinfo
from dataclasses import dataclass, field

SPREADSHEET_ID = "1rIY7Mmj-ewS4vsSCTQCkC8Ij8KKMO_xdihZzBNafEzE"
LANGUAGE_SHEET = "Language Use"
LOG_SHEET = "Merged PRs"
LOG_HEADER = ["Pull Request", "Merged", "Year", "Lines Coded", "Status"]
AUTHOR = "AJarombek"

# The year a pull request counts toward is the year it merged in this time zone.
TIME_ZONE = zoneinfo.ZoneInfo("America/New_York")

# pr-lines.sh names that CodeHub spells differently.
SHEET_NAMES = {"Shell": "Bash", "Makefile": "Make"}
IGNORED_LANGUAGES = {"Other", "Total"}

# A line of corrections.txt: NAME | YEAR | LANGUAGE +LINES, LANGUAGE -LINES | REASON
CORRECTION_LINE = re.compile(
    r"^(?P<name>[\w-]+)\s*\|\s*(?P<year>\d{4})\s*\|\s*(?P<lines>[^|]+?)\s*\|\s*(?P<reason>[^|]+?)\s*$"
)
CORRECTION_CHANGE = re.compile(r"^(?P<language>.+?)\s+(?P<lines>[+-]\d+)$")
# What a correction is logged as in the Merged PRs tab, in place of a pull request's URL.
CORRECTION_PREFIX = "correction:"

LINES_CODED_HEADING = re.compile(r"^#+\s*Lines Coded\s*$", re.MULTILINE)
TABLE_ROW = re.compile(r"^\|\s*(?P<language>[^|]+?)\s*\|\s*(?P<lines>-?\d+)\s*\|\s*$")


def parse_lines_coded(body: str) -> dict[str, int] | None:
    """
    Read the Lines Coded table at the end of a pull request description.
    :param body: The pull request description in Markdown.
    :return: Lines coded per CodeHub language name, or None if the description has no Lines Coded section.
    """
    headings = list(LINES_CODED_HEADING.finditer(body or ""))
    if not headings:
        return None

    # A description can mention "Lines Coded" in its summary, so the section is the last heading with that name.
    lines: dict[str, int] = {}
    for line in body[headings[-1].end() :].splitlines():
        if line.startswith("#"):
            break
        match = TABLE_ROW.match(line.strip())
        if not match:
            continue
        language = match["language"].strip("* ")
        if language in IGNORED_LANGUAGES:
            continue
        name = SHEET_NAMES.get(language, language)
        lines[name] = lines.get(name, 0) + int(match["lines"])

    return lines


def merged_year(merged_at: str) -> int:
    merged = datetime.datetime.fromisoformat(merged_at)
    return merged.astimezone(TIME_ZONE).year


def column_letter(index: int) -> str:
    """Convert a 0-based column index to its A1 letters."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


@dataclass
class Layout:
    """
    Where things are in the Language Use sheet.  All indices are 0-based.
    Row `header_row` holds the years and "Total"; languages fill `first_row` through `last_row`, with their name in
    column B; `totals_row` sums each year.
    """

    header_row: int
    first_row: int
    last_row: int
    totals_header_row: int
    totals_row: int
    year_columns: dict[int, int]
    total_column: int
    languages: dict[str, int]

    @classmethod
    def from_values(cls, values: list[list]) -> "Layout":
        def cell(row: int, col: int):
            return values[row][col] if row < len(values) and col < len(values[row]) else ""

        header_row = next(r for r in range(len(values)) if cell(r, 1) == "Language")
        year_columns = {}
        total_column = None
        for col, value in enumerate(values[header_row]):
            if value == "Total":
                total_column = col
            elif isinstance(value, (int, float)) and col > 1:
                year_columns[int(value)] = col
        if total_column is None or not year_columns:
            raise ValueError("The Language Use sheet has no year columns followed by a Total column")

        first_row = header_row + 1
        last_row = first_row
        while cell(last_row + 1, 1) not in ("", None):
            last_row += 1

        totals_row = next(r for r in range(last_row + 1, len(values)) if cell(r, 1) == "Total")
        totals_header_row = next(r for r in range(last_row + 1, totals_row) if cell(r, 2) == min(year_columns))

        languages = {str(cell(r, 1)).strip(): r for r in range(first_row, last_row + 1)}
        return cls(
            header_row, first_row, last_row, totals_header_row, totals_row, year_columns, total_column, languages
        )


@dataclass
class Plan:
    """The Sheets API requests that apply a set of pull requests, and a readable list of the changes they make."""

    requests: list[dict] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)


def number(value) -> float:
    return value if isinstance(value, (int, float)) else 0


def cell_value(value) -> dict:
    if isinstance(value, str) and value.startswith("="):
        return {"userEnteredValue": {"formulaValue": value}}
    if isinstance(value, (int, float)):
        return {"userEnteredValue": {"numberValue": value}}
    return {"userEnteredValue": {"stringValue": value}}


def update_cell(sheet_id: int, row: int, col: int, value) -> dict:
    return {
        "updateCells": {
            "start": {"sheetId": sheet_id, "rowIndex": row, "columnIndex": col},
            "rows": [{"values": [cell_value(value)]}],
            "fields": "userEnteredValue",
        }
    }


def insert_dimension(sheet_id: int, dimension: str, start: int, count: int) -> dict:
    """Insert count empty rows or columns at start, formatted like the one before them."""
    return {
        "insertDimension": {
            "range": {"sheetId": sheet_id, "dimension": dimension, "startIndex": start, "endIndex": start + count},
            "inheritFromBefore": True,
        }
    }


def plan_update(values: list[list], sheet_id: int, deltas: dict[tuple[str, int], int]) -> Plan:
    """
    Plan the Sheets API requests that add lines coded to the Language Use sheet.
    :param values: The sheet's cell values, as the Sheets API returns them unformatted.
    :param sheet_id: The Language Use sheet's ID.
    :param deltas: Lines coded to add, keyed by (CodeHub language name, year).
    """
    layout = Layout.from_values(values)
    plan = Plan()
    if not any(deltas.values()):
        return plan

    years = sorted({year for _, year in deltas})
    latest = max(layout.year_columns)
    new_years = [year for year in years if year > latest]
    if any(year < min(layout.year_columns) for year in years) or new_years != list(
        range(latest + 1, latest + 1 + len(new_years))
    ):
        raise ValueError(f"Can't add {years} to a sheet with years {min(layout.year_columns)}-{latest}")

    # New years are columns inserted before Total.
    total_column = layout.total_column
    year_columns = dict(layout.year_columns)
    if new_years:
        plan.requests.append(insert_dimension(sheet_id, "COLUMNS", total_column, len(new_years)))
        for offset, year in enumerate(new_years):
            year_columns[year] = total_column + offset
        total_column += len(new_years)
        plan.changes.append(f"Add year columns {', '.join(map(str, new_years))}")

    # New languages are rows added after the last language.
    new_languages = sorted({language for language, _ in deltas if language not in layout.languages})
    rows = dict(layout.languages)
    totals_row = layout.totals_row
    if new_languages:
        plan.requests.append(insert_dimension(sheet_id, "ROWS", layout.last_row + 1, len(new_languages)))
        for offset, language in enumerate(new_languages):
            rows[language] = layout.last_row + 1 + offset
        totals_row += len(new_languages)
        plan.changes.append(f"Add language rows {', '.join(new_languages)}")

    first_year_col = column_letter(min(year_columns.values()))
    last_year_col = column_letter(max(year_columns.values()))
    last_row = layout.last_row + len(new_languages)

    for language in new_languages:
        row = rows[language]
        plan.requests.append(update_cell(sheet_id, row, 0, f"=A{row}+1"))
        plan.requests.append(update_cell(sheet_id, row, 1, language))
        for col in year_columns.values():
            plan.requests.append(update_cell(sheet_id, row, col, 0))

    # Each language's total and each year's total cover the new rows and columns.
    if new_years or new_languages:
        for year in new_years:
            col = year_columns[year]
            plan.requests.append(update_cell(sheet_id, layout.header_row, col, year))
            plan.requests.append(update_cell(sheet_id, layout.totals_header_row, col, year))
            for language, row in rows.items():
                if language not in new_languages:
                    plan.requests.append(update_cell(sheet_id, row, col, 0))
        for row in rows.values():
            plan.requests.append(
                update_cell(sheet_id, row, total_column, f"=SUM({first_year_col}{row + 1}:{last_year_col}{row + 1})")
            )
        for col in list(year_columns.values()) + [total_column]:
            letter = column_letter(col)
            formula = (
                f"=SUM({first_year_col}{totals_row + 1}:{last_year_col}{totals_row + 1})"
                if col == total_column
                else f"=SUM({letter}{layout.first_row + 1}:{letter}{last_row + 1})"
            )
            plan.requests.append(update_cell(sheet_id, totals_row, col, formula))

    for (language, year), delta in sorted(deltas.items()):
        if not delta:
            continue
        row, col = rows[language], year_columns[year]
        old_row = layout.languages.get(language)
        old_col = layout.year_columns.get(year)
        current = 0
        if old_row is not None and old_col is not None and old_col < len(values[old_row]):
            current = number(values[old_row][old_col])
        # A language never has fewer than 0 lines in a year, however much a pull request deletes.
        new = max(0, current + delta)
        change = f"{delta:+d}" if new == current + delta else f"{new - current:+g} of {delta:+d}"
        plan.requests.append(update_cell(sheet_id, row, col, new))
        plan.changes.append(f"{language} {year}: {current:g} → {new:g} ({change})")

    return plan


# Repositories renamed after their pull requests were logged, and the names they were logged under.
RENAMED_REPOSITORIES = {"AJarombek/jarombek-capital-archive": "AJarombek/jarombek-capital"}


def logged_url(url: str) -> str:
    """The URL a pull request had before its repository was renamed, so that it isn't counted again."""
    for new, old in RENAMED_REPOSITORIES.items():
        url = url.replace(f"github.com/{new}/", f"github.com/{old}/")
    return url


@dataclass
class PullRequest:
    url: str
    merged_at: str
    body: str

    @property
    def year(self) -> int:
        return merged_year(self.merged_at)


def fetch_merged_pull_requests(token: str, since: datetime.date) -> list[PullRequest]:
    """List pull requests by AUTHOR merged on or after `since`, oldest first."""
    import requests

    pull_requests = []
    page = 1
    while True:
        response = requests.get(
            "https://api.github.com/search/issues",
            params={
                "q": f"is:pr is:merged author:{AUTHOR} merged:>={since.isoformat()}",
                "sort": "created",
                "order": "asc",
                "per_page": 100,
                "page": page,
            },
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            timeout=30,
        )
        response.raise_for_status()
        items = response.json()["items"]
        pull_requests += [
            PullRequest(logged_url(item["html_url"]), item["pull_request"]["merged_at"], item["body"] or "")
            for item in items
        ]
        if len(items) < 100:
            break
        page += 1

    return sorted(pull_requests, key=lambda pr: pr.merged_at)


def describe(lines: dict[str, int]) -> str:
    return ", ".join(f"{language} {count:+d}" for language, count in lines.items()) or "None"


def log_rows(pull_requests: list[PullRequest], skips: dict[str, str]) -> tuple[list[list], dict[tuple[str, int], int]]:
    """
    Decide what each pull request adds.
    :return: The rows to record in the Merged PRs tab, and the lines coded to add, keyed by (language, year).
    """
    rows = []
    deltas: dict[tuple[str, int], int] = {}
    for pr in pull_requests:
        lines = parse_lines_coded(pr.body)
        if pr.url in skips:
            rows.append([pr.url, pr.merged_at, pr.year, describe(lines or {}), f"Skipped: {skips[pr.url]}"])
        elif lines is None:
            rows.append([pr.url, pr.merged_at, pr.year, "", "No Lines Coded table"])
        else:
            for language, count in lines.items():
                deltas[(language, pr.year)] = deltas.get((language, pr.year), 0) + count
            rows.append([pr.url, pr.merged_at, pr.year, describe(lines), "Added"])
    return rows, deltas


def log_requests(sheets: dict[str, dict], rows: list[list]) -> list[dict]:
    """Requests that append rows to the Merged PRs tab, creating it first if it doesn't exist."""
    requests = []
    if LOG_SHEET in sheets:
        sheet_id = sheets[LOG_SHEET]["sheetId"]
    else:
        sheet_id = max(sheet["sheetId"] for sheet in sheets.values()) + 1
        requests.append(
            {
                "addSheet": {
                    "properties": {
                        "sheetId": sheet_id,
                        "title": LOG_SHEET,
                        "gridProperties": {"frozenRowCount": 1},
                    }
                }
            }
        )
        rows = [LOG_HEADER] + rows

    requests.append(
        {
            "appendCells": {
                "sheetId": sheet_id,
                "rows": [{"values": [cell_value(value) for value in row]} for row in rows],
                "fields": "userEnteredValue",
            }
        }
    )
    return requests


class Spreadsheet:
    """The CodeHub spreadsheet, through the Sheets API with Application Default Credentials."""

    def __init__(self, spreadsheet_id: str = SPREADSHEET_ID):
        import google.auth
        from google.auth.transport.requests import AuthorizedSession

        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/spreadsheets"])
        self.session = AuthorizedSession(credentials)
        self.url = f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}"

    def sheets(self) -> dict[str, dict]:
        response = self.session.get(self.url, params={"fields": "sheets.properties"})
        response.raise_for_status()
        return {sheet["properties"]["title"]: sheet["properties"] for sheet in response.json()["sheets"]}

    def values(self, sheet: str) -> list[list]:
        response = self.session.get(f"{self.url}/values/'{sheet}'", params={"valueRenderOption": "UNFORMATTED_VALUE"})
        response.raise_for_status()
        return response.json().get("values", [])

    def batch_update(self, requests: list[dict]) -> None:
        response = self.session.post(f"{self.url}:batchUpdate", json={"requests": requests})
        response.raise_for_status()


@dataclass
class Correction:
    """Lines to add to or take from languages in a year, such as ones a pull request counted as the wrong language."""

    name: str
    year: int
    lines: dict[str, int]
    reason: str

    @property
    def logged_as(self) -> str:
        return f"{CORRECTION_PREFIX}{self.name}"


def parse_corrections(entries: list[str]) -> list[Correction]:
    """
    Read corrections.txt's entries.
    :raises ValueError: For an entry that isn't NAME | YEAR | LANGUAGE ±LINES, ... | REASON, or a name used twice, so a
    typo stops the run instead of being skipped.
    """
    corrections = []
    for entry in entries:
        match = CORRECTION_LINE.match(entry.strip())
        changes = [CORRECTION_CHANGE.match(change.strip()) for change in match["lines"].split(",")] if match else []
        if not match or not all(changes):
            raise ValueError(f"Can't read the correction {entry!r}: write NAME | YEAR | LANGUAGE ±LINES, ... | REASON")
        lines: dict[str, int] = {}
        for change in changes:
            name = SHEET_NAMES.get(change["language"], change["language"])
            lines[name] = lines.get(name, 0) + int(change["lines"])
        corrections.append(Correction(match["name"], int(match["year"]), lines, match["reason"]))

    names = [correction.name for correction in corrections]
    if len(set(names)) != len(names):
        raise ValueError(f"Correction names must be unique: {names}")
    return corrections


def correction_rows(corrections: list[Correction], deltas: dict[tuple[str, int], int], now: str) -> list[list]:
    """Add the corrections' lines to `deltas`, and return the rows that record them in the Merged PRs tab."""
    rows = []
    for correction in corrections:
        for language, count in correction.lines.items():
            deltas[(language, correction.year)] = deltas.get((language, correction.year), 0) + count
        rows.append(
            [correction.logged_as, now, correction.year, describe(correction.lines), f"Correction: {correction.reason}"]
        )
    return rows


def read_entries(path: pathlib.Path) -> list[str]:
    """A file's lines, without blank lines and # comments."""
    if not path.exists():
        return []
    return [line for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")]


def parse_skips(entries: list[str]) -> dict[str, str]:
    """Reasons to skip pull requests, keyed by URL, from URL=REASON entries."""
    return {url.strip(): reason.strip() for url, reason in (entry.split("=", 1) for entry in entries)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    parser.add_argument("--since", type=datetime.date.fromisoformat, help="Look at PRs merged on or after this date")
    parser.add_argument(
        "--skip",
        action="append",
        default=[],
        metavar="URL=REASON",
        help="Record a pull request without adding its lines, such as one already entered by hand",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print the changes without making them")
    args = parser.parse_args()

    since = args.since or datetime.date.today() - datetime.timedelta(days=7)
    entries = read_entries(pathlib.Path(__file__).with_name("skips.txt"))
    corrections = parse_corrections(read_entries(pathlib.Path(__file__).with_name("corrections.txt")))

    spreadsheet = Spreadsheet()
    sheets = spreadsheet.sheets()
    # A new repository can reuse an old one's URLs, so the merge time tells their pull requests apart.
    logged = {tuple(row[:2]) for row in spreadsheet.values(LOG_SHEET)[1:] if row} if LOG_SHEET in sheets else set()

    # An entry in skips.txt is for the pull request it was written for, so once that's logged, another pull request
    # that reuses its URL is added.  A --skip is for this run's pull requests, so it always applies.
    logged_urls = {url for url, _ in logged}
    skips = {url: reason for url, reason in parse_skips(entries).items() if url not in logged_urls}
    skips |= parse_skips(args.skip)
    # Each correction is applied once, whenever it's added.
    corrections = [correction for correction in corrections if correction.logged_as not in logged_urls]

    pull_requests = [
        pr
        for pr in fetch_merged_pull_requests(os.environ["GITHUB_TOKEN"], since)
        if (pr.url, pr.merged_at) not in logged
    ]
    if not pull_requests and not corrections:
        print(f"No new merged pull requests since {since}, and no new corrections.")
        return 0

    rows, deltas = log_rows(pull_requests, skips)
    now = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows += correction_rows(corrections, deltas, now)
    for row in rows:
        print(f"{row[0]} ({row[2]}): {row[4]} | {row[3]}")

    plan = plan_update(spreadsheet.values(LANGUAGE_SHEET), sheets[LANGUAGE_SHEET]["sheetId"], deltas)
    print("\n".join(plan.changes) or "No line counts change.")

    if args.dry_run:
        print("Dry run: CodeHub is unchanged.")
        return 0

    # One batch update applies all or none, so a pull request is never logged without its lines, or the reverse.
    spreadsheet.batch_update(plan.requests + log_requests(sheets, rows))
    print(f"Updated CodeHub with {len(pull_requests)} pull requests and {len(corrections)} corrections.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
