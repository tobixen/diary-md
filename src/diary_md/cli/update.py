"""diary-update: Add entries to diary files."""

import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Literal

import click

from diary_md.discover import get_diary_file_for_date, get_year_diary_file
from diary_md.git import git_commit, git_push
from diary_md.models import SECTION_ALIASES, WEEKDAYS_NO
from diary_md.parser import find_or_create_date_section, find_section_end, find_section_in_date


def get_diary_file(target_date: datetime, directory: Path | None = None) -> Path:
    """Get the diary file path for a given date and directory.

    Tries to find an existing diary file matching the date first,
    falls back to diary-YYYY.md for the target date's year.
    """
    found = get_diary_file_for_date(target_date, directory)
    if found and found.exists():
        return found
    return get_year_diary_file(target_date.year, directory)


def detect_diary_language(content: str) -> str:
    """Detect the language of a diary file from its date headers.

    Scans for Norwegian weekday names in ## headers.

    Returns:
        'no' for Norwegian, 'en' for English (default)
    """
    no_pattern = re.compile(
        r"^## (?:" + "|".join(WEEKDAYS_NO) + r") \d{4}-\d{2}-\d{2}",
        re.MULTILINE,
    )
    if no_pattern.search(content):
        return "no"
    return "en"


def format_date_header(dt: datetime, language: str = "en") -> str:
    """Format date for diary header (## Weekday YYYY-MM-DD).

    Args:
        dt: The date
        language: 'en' for English, 'no' for Norwegian
    """
    if language == "no":
        weekday = WEEKDAYS_NO[dt.weekday()]
    else:
        weekday = dt.strftime("%A")
    return f"## {weekday} {dt.strftime('%Y-%m-%d')}"


def format_section_header(section_name: str, language: str = "en") -> str:
    """Format a ### section header, using the appropriate language.

    For Norwegian, uses the first alias from SECTION_ALIASES.
    """
    if language == "no":
        canonical = section_name.title()
        aliases = SECTION_ALIASES.get(canonical, [])
        if aliases:
            return f"### {aliases[0]}"
    return f"### {section_name.title()}"


def format_expense_line(amount: float, currency: str, expense_type: str, description: str) -> str:
    """Format an expense line."""
    return f"* {currency} {amount:.2f} - {expense_type} - {description}"


SectionMode = Literal["safe", "append", "replace"]
WriteResult = Literal["changed", "unchanged", "conflict"]


def update_diary(diary_file: Path, target_date: datetime, section: str, line: str, dry_run: bool = False) -> None:
    """Update the diary with a new entry, added at the end of the section."""
    write_section(diary_file, target_date, section, [line], mode="append", dry_run=dry_run)


def write_section(
    diary_file: Path,
    target_date: datetime,
    section: str,
    new_lines: list[str],
    mode: SectionMode = "safe",
    dry_run: bool = False,
) -> WriteResult:
    """Write a block of lines into a section of a date entry.

    A missing date entry or section is created, and an empty section is filled,
    whatever the mode.  When the section already has content:

    * ``safe``: nothing is changed.  If the content differs from ``new_lines``
      a warning is printed; identical content is quietly left alone, so a rerun
      is a no-op.
    * ``append``: ``new_lines`` are added at the end of the section.
    * ``replace``: everything in the section is thrown out and replaced.

    Returns "changed" if the file was (or, with ``dry_run``, would be)
    modified, "unchanged" if it already held the lines, and "conflict" when
    ``safe`` left differing content alone.  Blank lines are ignored when comparing.
    Raises ValueError if ``new_lines`` holds nothing but blank lines.
    """
    if not any(line.strip() for line in new_lines):
        raise ValueError("write_section() got no lines to write")
    if not diary_file.exists():
        click.echo(f"Error: Diary file not found: {diary_file}", err=True)
        sys.exit(1)

    content = diary_file.read_text()
    language = detect_diary_language(content)
    lines = content.split("\n")
    date_line, date_exists = find_or_create_date_section(content, target_date)
    date_str = target_date.strftime("%Y-%m-%d")

    section_line = find_section_in_date(lines, date_line, section) if date_exists else None
    if not date_exists:
        new_block = ["", format_date_header(target_date, language), "", format_section_header(section, language), ""]
        lines[date_line:date_line] = new_block + new_lines
        insert_at = date_line + len(new_block)
        action = f"Created new date section for {date_str}"
    elif section_line is None:
        section_end = find_section_end(lines, date_line)
        lines[section_end:section_end] = ["", format_section_header(section, language), "", *new_lines, ""]
        insert_at = section_end + 3
        action = f"Created new '{section}' section"
    else:
        section_end = find_section_end(lines, section_line)
        old_lines = _content_lines(lines[section_line + 1 : section_end])
        if old_lines and mode != "append" and old_lines == _content_lines(new_lines):
            click.echo(f"'{section}' section for {date_str} is already up to date")
            return "unchanged"
        if old_lines and mode == "safe":
            click.echo(
                f"Warning: '{section}' section for {date_str} in {diary_file} already has different content;"
                " left unchanged (write it in mode 'replace' or 'append' to change it)",
                err=True,
            )
            return "conflict"
        if mode == "replace" or not old_lines:
            lines[section_line + 1 : section_end] = ["", *new_lines, ""]
            insert_at = section_line + 2
            action = f"Replaced content of '{section}' section" if old_lines else f"Filled empty '{section}' section"
        else:
            insert_at = section_end
            while lines[insert_at - 1].strip() == "":
                insert_at -= 1
            lines[insert_at:insert_at] = new_lines
            action = f"Added to existing '{section}' section"

    if dry_run:
        click.echo("=== DRY RUN ===")
        click.echo(f"Would update: {diary_file}")
        click.echo(f"Action: {action}")
        for line in new_lines:
            click.echo(f"Line: {line}")
        _echo_context(lines, insert_at, len(new_lines))
    else:
        diary_file.write_text("\n".join(lines))
        click.echo(f"Updated {diary_file}")
        click.echo(action)
        for line in new_lines:
            click.echo(f"Added: {line}")
    return "changed"


def _content_lines(lines: list[str]) -> list[str]:
    """The lines that count when comparing section content: blank ones dropped."""
    return [line.rstrip() for line in lines if line.strip()]


def _echo_context(lines: list[str], start: int, count: int) -> None:
    """Show the lines written at ``start``, with two lines around them, marked ">>>"."""
    click.echo()
    click.echo("Context:")
    for j in range(max(0, start - 2), min(len(lines), start + count + 2)):
        marker = ">>>" if start <= j < start + count else "   "
        click.echo(f"{marker} {j}: {lines[j]}")


def ensure_section_exists(diary_file: Path, target_date: datetime, section: str, dry_run: bool = False) -> bool:
    """Ensure date and section exist in diary, but don't add any content.

    Returns True if file was modified.
    """
    if not diary_file.exists():
        click.echo(f"Error: Diary file not found: {diary_file}", err=True)
        sys.exit(1)

    with open(diary_file) as f:
        content = f.read()

    language = detect_diary_language(content)
    lines = content.split("\n")
    date_line, date_exists = find_or_create_date_section(content, target_date)
    modified = False

    if not date_exists:
        # Create new date section
        date_header = format_date_header(target_date, language)
        section_header = format_section_header(section, language)
        new_block = [
            "",
            date_header,
            "",
            section_header,
            "",
        ]
        lines = lines[:date_line] + new_block + lines[date_line:]
        modified = True
        action = f"Created date section for {target_date.strftime('%Y-%m-%d')} with {section} subsection"
    else:
        # Date exists, check if section exists
        section_line = find_section_in_date(lines, date_line, section)
        if section_line is None:
            # Create section at end of date entry
            section_end = find_section_end(lines, date_line)
            section_header = format_section_header(section, language)
            new_block = [
                "",
                section_header,
                "",
            ]
            lines = lines[:section_end] + new_block + lines[section_end:]
            modified = True
            action = f"Created '{section}' section for {target_date.strftime('%Y-%m-%d')}"
        else:
            action = f"Section '{section}' already exists for {target_date.strftime('%Y-%m-%d')}"

    if dry_run:
        click.echo("=== DRY RUN ===")
        click.echo(f"Action: {action}")
        if modified:
            click.echo("Would modify file")
    else:
        if modified:
            new_content = "\n".join(lines)
            with open(diary_file, "w") as f:
                f.write(new_content)
            click.echo(f"Updated {diary_file}")
        click.echo(action)

    return modified


@click.command()
@click.option("--section", "-s", default="expenses", help="Section name (default: expenses)")
@click.option("--date", "-d", default=datetime.now().strftime("%Y-%m-%d"), help="Date (YYYY-MM-DD, default: today)")
@click.option("--line", "-l", help="Full line to add (e.g., 'EUR 7.10 - groceries - Lidl')")
@click.option("--amount", "-a", type=float, help="Amount (used with --currency, --type, --description)")
@click.option("--currency", "-c", default="EUR", help="Currency (default: EUR)")
@click.option("--type", "-t", "expense_type", default="groceries", help="Expense type (default: groceries)")
@click.option("--description", help="Description (e.g., 'Lidl (milk, bread)')")
@click.option(
    "--directory",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Directory to find diary files in (default: current directory)",
)
@click.option("--commit", is_flag=True, help="Git commit after updating")
@click.option("--push", is_flag=True, help="Git push after committing (implies --commit)")
@click.option("--dry-run", "-n", is_flag=True, help="Show what would be done without modifying files")
def update(section, date, line, amount, currency, expense_type, description, directory, commit, push, dry_run):
    """Add an entry to the diary."""
    # Parse date
    try:
        target_date = datetime.strptime(date, "%Y-%m-%d")
    except ValueError as e:
        raise click.BadParameter(f"Invalid date format: {date} (expected YYYY-MM-DD)") from e

    diary_file = get_diary_file(target_date, directory)

    # Determine the line to add (if any)
    entry_line = None
    if line:
        entry_line = f"* {line}"
    elif amount is not None and description:
        entry_line = format_expense_line(amount, currency, expense_type, description)
    elif description:
        raise click.UsageError(
            "--description requires --amount for expense entries. Use --line for non-expense entries."
        )

    # Update diary
    if entry_line:
        update_diary(diary_file, target_date, section, entry_line, dry_run)
    else:
        # Just ensure section exists
        ensure_section_exists(diary_file, target_date, section, dry_run)

    # Git operations
    if dry_run:
        if commit or push:
            click.echo("Would commit changes")
        if push:
            click.echo("Would push to remote")
    else:
        if push:
            commit = True  # --push implies --commit

        if commit:
            message = f"Add {target_date.strftime('%Y-%m-%d')} {section}"
            if git_commit(diary_file.parent, [diary_file], message):
                if push:
                    git_push(diary_file.parent)


def main():
    """Entry point for diary-update command."""
    update()


if __name__ == "__main__":
    main()
