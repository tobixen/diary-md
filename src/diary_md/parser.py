"""Markdown parsing utilities for diary-md."""

import re
from datetime import datetime
from pathlib import Path
from typing import TextIO

from diary_md.exceptions import DiaryParseError
from diary_md.models import (
    DATE_FORMAT,
    SECTION_ALIASES,
    VALID_WEEKDAYS,
    WEEKDAY_TO_INDEX,
    WEEKDAYS_EN,
    ExpenseLine,
)


def markdown_to_dict(file: TextIO, level: int = 1) -> dict:
    """Parse a markdown file into a hierarchical dict structure using markdown-it-py.

    This is a refactored version that uses the markdown-it-py library for parsing.
    It maintains backward compatibility with the original markdown_to_dict output format.

    Takes a markdown file, finds all section headers and subsection headers.
    Creates a hierarchical dict structure where section headers are keys
    and values are dicts containing subsection headers, etc.

    Special keys:
        __content__: Source text of a section, up to its first subsection
        __paragraphs__: List of paragraph strings (new in v2)
        __list_items__: List of list item dicts (new in v2)
        __file_name__: Name of the source file
        __file_position__: 1-based line of the section's heading
        __also_at__: Where a repeated heading was seen again, as
            ``{"file": ..., "line": ...}`` dicts (see merge_md_dict)

    A heading repeated under the same parent is merged into the first, so
    nothing is lost; parse_diary_to_list rejects a repeated date.

    Args:
        file: Open file handle to read from
        level: Starting header level (1 = #, 2 = ##, etc.) - for compatibility, currently ignored

    Returns:
        Nested dict structure representing the markdown hierarchy
    """
    from diary_md import md_adapter

    # Handle non-seekable streams by reading into memory
    file_name = getattr(file, "name", "<stream>")
    content = file.read()

    # Parse using markdown-it-py
    sections = md_adapter.parse_markdown_string(content)

    def section_to_dict(section: md_adapter.MarkdownSection) -> dict:
        """Convert a MarkdownSection to the expected dict format."""
        result: dict = {}

        if section.content:
            result["__content__"] = section.content

        # Add new structured data for v2 consumers
        if section.paragraphs:
            result["__paragraphs__"] = section.paragraphs
        if section.list_items:
            result["__list_items__"] = section.list_items

        result["__file_name__"] = file_name
        result["__file_position__"] = section.line

        # Process subsections recursively
        for subsection in section.subsections:
            merge_md_dict(result, {subsection.heading: section_to_dict(subsection)})

        return result

    # Build the top-level result dict
    ret_dict: dict = {}
    for section in sections:
        merge_md_dict(ret_dict, {section.heading: section_to_dict(section)})

    return ret_dict


def merge_md_dict(target: dict, source: dict) -> dict:
    """Merge the markdown_to_dict tree ``source`` into ``target``, in place.

    Used for several diary files, and for a heading repeated in one file.  A
    section present in both is merged: content joined, subsections merged
    recursively, and the second location recorded in ``__also_at__``.

    Returns:
        ``target``
    """
    for key, value in source.items():
        if key not in target:
            target[key] = value
            continue
        existing = target[key]
        if not (isinstance(existing, dict) and isinstance(value, dict)):
            continue  # meta keys of the parent: the first wins
        also_at = existing.setdefault("__also_at__", [])
        also_at.append({"file": value.get("__file_name__"), "line": value.get("__file_position__")})
        also_at.extend(value.get("__also_at__", []))
        for sub_key, sub_value in value.items():
            if sub_key == "__content__" and existing.get("__content__"):
                existing["__content__"] += "\n\n" + sub_value
            elif sub_key in ("__paragraphs__", "__list_items__"):
                existing.setdefault(sub_key, []).extend(sub_value)
            elif sub_key == "__also_at__" or (sub_key.startswith("__") and sub_key in existing):
                continue
            else:
                merge_md_dict(existing, {sub_key: sub_value})
    return target


def find_or_create_date_section(content: str, target_date: datetime) -> tuple[int, bool]:
    """Find existing date section or determine where to insert a new one.

    Searches for the date string with any weekday prefix, supporting
    both English and Norwegian diary formats.

    Args:
        content: Full file content
        target_date: The date to find or insert

    Returns:
        Tuple of (line_number, section_exists)
    """
    date_str = target_date.strftime("%Y-%m-%d")
    lines = content.split("\n")

    # Pattern matches any weekday name before the date (language-agnostic)
    date_pattern = re.compile(r"^## \w+ (\d{4}-\d{2}-\d{2})")

    # Check if date already exists (may have itinerary after date)
    for i, line in enumerate(lines):
        match = date_pattern.match(line.strip())
        if match and match.group(1) == date_str:
            return i, True

    # Find insertion point (chronological order)
    for i, line in enumerate(lines):
        match = date_pattern.match(line.strip())
        if match:
            entry_date = datetime.strptime(match.group(1), DATE_FORMAT)
            if entry_date.date() > target_date.date():
                return i, False

    # Append at end
    return len(lines), False


def _get_section_names(section_name: str) -> list[str]:
    """Get all names to search for a section, including aliases.

    Args:
        section_name: Section name (e.g., 'expenses', 'Kostnader')

    Returns:
        List of possible section names to match against
    """
    names = {section_name.title()}

    # Check if it's a canonical name
    for canonical, aliases in SECTION_ALIASES.items():
        if section_name.title() == canonical.title():
            names.update(aliases)
            break
        # Check if it's an alias
        for alias in aliases:
            if section_name.lower() == alias.lower():
                names.add(canonical)
                names.update(aliases)
                break

    return list(names)


def find_section_in_date(lines: list[str], start_line: int, section_name: str) -> int | None:
    """Find a section (### Section) within a date entry.

    Checks section name aliases so that e.g. 'expenses' also matches
    '### Kostnader' or '### Utgifter'.

    Args:
        lines: List of file lines
        start_line: Line number where the date entry starts
        section_name: Name of the section to find (case-insensitive)

    Returns:
        Line number of section header, or None if not found
    """
    possible_names = _get_section_names(section_name)
    possible_headers = {f"### {name.strip()}".lower() for name in possible_names}
    date_pattern = re.compile(r"^## \w+ \d{4}-\d{2}-\d{2}")

    for i in range(start_line + 1, len(lines)):
        line = lines[i].strip()
        # Stop if we hit the next date
        if date_pattern.match(line):
            return None
        if line.lower() in possible_headers:
            return i

    return None


def find_section_end(lines: list[str], section_line: int) -> int:
    """Find where a section ends (next ### or ## or end of file).

    Args:
        lines: List of file lines
        section_line: Line number where the section starts

    Returns:
        Line number where the section ends
    """
    for i in range(section_line + 1, len(lines)):
        line = lines[i].strip()
        if line.startswith("## ") or line.startswith("### "):
            return i
    return len(lines)


def _looks_like_date_header(key: str) -> bool:
    """Check if a key looks like a date header (Weekday YYYY-MM-DD)."""
    return bool(re.match(r"^[A-Za-zæøåÆØÅ]+ 20\d\d-\d\d-\d\d", key))


def parse_diary_to_list(md_dict: dict, start: datetime | None = None, end: datetime | None = None) -> list[dict]:
    """Convert parsed markdown dict to a list of diary entries.

    Args:
        md_dict: Dict from markdown_to_dict()
        start: Only include dates at or after this date
        end: Only include dates up to and including this date

    Returns:
        List of entry dicts, sorted by date
    """
    ret_list = []

    # Check if top-level keys are date headers (no trip wrapper)
    non_meta_keys = [k for k in md_dict if not k.startswith("__")]
    if non_meta_keys and all(_looks_like_date_header(k) for k in non_meta_keys):
        # Direct date headers at top level - wrap in synthetic trip
        defaults = {"trip": "__default__"}
        entries = _parse_subdict_to_list(md_dict, defaults, start, end)
        ret_list.extend(entries)
    else:
        # Normal structure: trip headers containing date headers
        for header in md_dict:
            if header.startswith("__"):
                continue
            defaults = {"trip": header}
            entries = _parse_subdict_to_list(md_dict[header], defaults, start, end)
            ret_list.extend(entries)

    # One record per day, across trips and files
    _validate_unique_dates(sorted(ret_list, key=_entry_order))
    return ret_list


def _parse_subdict_to_list(
    input_dict: dict, defaults: dict, start: datetime | None = None, end: datetime | None = None
) -> list[dict]:
    """Parse a section's subdict into diary entries.

    Internal helper for parse_diary_to_list.
    """
    ret_list = []

    for day in input_dict:
        if day == "TODO" or day.startswith("__"):
            continue

        entry = defaults.copy()

        # Parse date header: "Weekday YYYY-MM-DD optional-itinerary"
        findings = re.match(r"^([^ ]*) (20\d\d-\d\d-\d\d)(.*)$", day)
        if not findings:
            raise DiaryParseError(
                "Section header doesn't match expected format 'Weekday YYYY-MM-DD ...'",
                file_name=input_dict[day].get("__file_name__"),
                file_position=input_dict[day].get("__file_position__"),
                section=day,
                content=input_dict[day].get("__content__", "")[:100],
            )

        dow, date_str, itinerary = findings.groups()

        # Validate weekday
        if dow not in VALID_WEEKDAYS:
            raise DiaryParseError(
                f"Unknown weekday '{dow}'",
                file_name=input_dict[day].get("__file_name__"),
                file_position=input_dict[day].get("__file_position__"),
                section=day,
                date=date_str,
            )

        if input_dict[day].get("__also_at__"):
            raise DiaryParseError(
                "Duplicate date entry",
                file_name=input_dict[day].get("__file_name__"),
                file_position=input_dict[day].get("__file_position__"),
                section=day,
                date=date_str,
                content="Also at: "
                + ", ".join(f"{a['file']} line {a['line']}" for a in input_dict[day]["__also_at__"]),
            )

        dt = datetime.strptime(date_str, DATE_FORMAT)

        # Check weekday matches date (compare by index to support multiple languages)
        expected_index = dt.weekday()  # Monday=0, Sunday=6
        actual_index = WEEKDAY_TO_INDEX.get(dow)
        if actual_index != expected_index:
            expected_name = WEEKDAYS_EN[expected_index]
            raise DiaryParseError(
                f"Weekday mismatch: '{dow}' is not the correct day for {date_str} (should be {expected_name})",
                file_name=input_dict[day].get("__file_name__"),
                file_position=input_dict[day].get("__file_position__"),
                section=day,
                date=date_str,
            )

        # Apply date filters
        if start and dt < start:
            continue
        if end and dt > end:
            continue

        # Parse itinerary into list
        itinerary_list = []
        parts = itinerary.split(" - ")
        for part in parts:
            match = re.match(r"^([^(]*)(\(.*\))?$", part)
            if match:
                itinerary_list.append(match.group(1))
                if match.group(2):
                    itinerary_list.append(match.group(2))

        entry["dow"] = dow
        entry["date"] = date_str
        entry["itenary"] = itinerary
        entry["itenary_list"] = itinerary_list
        entry.update(input_dict[day])
        ret_list.append(entry)

    ret_list.sort(key=_entry_order)
    return ret_list


def _entry_order(entry: dict) -> tuple:
    """Sort key: date, then where in which file the entry is."""
    return (entry["date"], entry.get("__file_name__", ""), entry.get("__file_position__", 0))


def _validate_unique_dates(entries: list[dict]) -> None:
    """Reject a date that has two entries; ``entries`` is sorted by _entry_order."""
    for previous, entry in zip(entries, entries[1:], strict=False):
        if entry["date"] == previous["date"]:
            raise DiaryParseError(
                "Duplicate date entry",
                file_name=entry.get("__file_name__"),
                file_position=entry.get("__file_position__"),
                section=f"{entry['dow']} {entry['date']}{entry.get('itenary', '')}",
                date=entry["date"],
                content=f"Previous: {previous.get('__file_name__')} line {previous.get('__file_position__')}",
            )


def parse_diary_expenses(filepath: Path) -> list[dict]:
    """Parse expense entries from a diary file.

    Args:
        filepath: Path to diary file

    Returns:
        List of dicts with expense info (date, amount, currency, etc.)
    """
    expenses = []

    if not filepath.exists():
        return expenses

    # Pattern for date headers
    date_pattern = re.compile(r"^## \w+ (\d{4}-\d{2}-\d{2})")

    # Pattern to detect already reconciled entries
    reconciled_pattern = re.compile(r"\(reconciled:")

    # Pattern to detect cash expenses
    cash_pattern = re.compile(r"\(cash\)", re.IGNORECASE)

    # Pattern for split markers
    split_marker_pattern = re.compile(
        r"\((reconciled:\s*)?(\w+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(\w+):(\d+\.?\d*)/(\d+)\)"
    )

    current_date = None

    with open(filepath, encoding="utf-8") as f:
        for line_num, line in enumerate(f, start=1):
            original_line = line.rstrip("\n")
            line_stripped = line.strip()

            # Check for date header
            date_match = date_pattern.match(line_stripped)
            if date_match:
                current_date = datetime.strptime(date_match.group(1), DATE_FORMAT)
                continue

            if current_date is None:
                continue

            # Try to parse as expense line
            expense = ExpenseLine.parse(line_stripped)
            if not expense:
                continue

            # Check for split marker
            split_match = split_marker_pattern.search(line_stripped)
            split_marker = None
            if split_match:
                is_reconciled = split_match.group(1) is not None
                if is_reconciled:
                    continue  # Already reconciled split
                split_marker = (
                    f"{split_match.group(2)} - {split_match.group(3)} - "
                    f"{split_match.group(4)}:{split_match.group(5)}/{split_match.group(6)}"
                )
            elif reconciled_pattern.search(line_stripped):
                continue  # Already reconciled

            # Skip cash expenses
            if cash_pattern.search(line_stripped):
                continue

            expenses.append(
                {
                    "date": current_date,
                    "amount": expense.amount,
                    "currency": expense.currency,
                    "expense_type": expense.expense_type,
                    "description": expense.description,
                    "source_file": str(filepath),
                    "line_num": line_num,
                    "original_line": original_line,
                    "split_marker": split_marker,
                }
            )

    return expenses
