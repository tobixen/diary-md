"""Tests for diary_md.parser module."""

from datetime import datetime
from io import StringIO

import pytest

from diary_md.exceptions import DiaryParseError
from diary_md.parser import (
    find_or_create_date_section,
    find_section_end,
    find_section_in_date,
    markdown_to_dict,
    merge_md_dict,
    parse_diary_expenses,
    parse_diary_to_list,
)


class TestMarkdownToDict:
    """Tests for markdown_to_dict function."""

    def test_simple_structure(self):
        """Parse simple markdown structure."""
        content = """\
# Header 1

Content under header 1.

## Section 1.1

Content under section 1.1.

## Section 1.2

Content under section 1.2.
"""
        result = markdown_to_dict(StringIO(content))
        assert "Header 1" in result
        assert "Section 1.1" in result["Header 1"]
        assert "Section 1.2" in result["Header 1"]

    def test_nested_content(self):
        """Parse nested markdown content."""
        content = """\
# Trip

## Monday 2026-01-20

### Expenses

* EUR 15.00 - groceries - Lidl

### Maintenance

Fixed the thing.
"""
        result = markdown_to_dict(StringIO(content))
        assert "Trip" in result
        assert "Monday 2026-01-20" in result["Trip"]
        assert "Expenses" in result["Trip"]["Monday 2026-01-20"]
        assert "* EUR 15.00" in result["Trip"]["Monday 2026-01-20"]["Expenses"]["__content__"]

    def test_content_key(self):
        """Content is stored under __content__ key."""
        content = """\
# Header

Some content here.
More content.
"""
        result = markdown_to_dict(StringIO(content))
        assert "__content__" in result["Header"]
        assert "Some content here." in result["Header"]["__content__"]


class TestFindOrCreateDateSection:
    """Tests for find_or_create_date_section function."""

    def test_find_existing_date(self):
        """Find existing date section."""
        content = """\
# Trip

## Tuesday 2026-01-20

Content
"""
        line_num, exists = find_or_create_date_section(content, datetime(2026, 1, 20))
        assert exists is True
        assert line_num == 2

    def test_find_nonexistent_date(self):
        """Determine insertion point for new date."""
        content = """\
# Trip

## Monday 2026-01-20

Content

## Wednesday 2026-01-22

Content
"""
        # Tuesday should be inserted between Monday and Wednesday
        line_num, exists = find_or_create_date_section(content, datetime(2026, 1, 21))
        assert exists is False
        assert line_num == 6  # After Monday's content

    def test_append_at_end(self):
        """New date after all existing dates appends at end."""
        content = """\
# Trip

## Monday 2026-01-20

Content
"""
        line_num, exists = find_or_create_date_section(content, datetime(2026, 1, 25))
        assert exists is False
        assert line_num == 6  # At end (content has 6 lines including trailing newline)


class TestFindSectionInDate:
    """Tests for find_section_in_date function."""

    def test_find_existing_section(self):
        """Find existing section within date."""
        lines = [
            "# Trip",
            "",
            "## Monday 2026-01-20",
            "",
            "### Expenses",
            "",
            "* EUR 15.00",
        ]
        result = find_section_in_date(lines, 2, "expenses")
        assert result == 4

    def test_section_not_found(self):
        """Return None when section doesn't exist."""
        lines = [
            "# Trip",
            "",
            "## Monday 2026-01-20",
            "",
            "### Maintenance",
            "",
        ]
        result = find_section_in_date(lines, 2, "expenses")
        assert result is None

    def test_stops_at_next_date(self):
        """Stop searching at next date header."""
        lines = [
            "## Monday 2026-01-20",
            "",
            "### Maintenance",
            "",
            "## Tuesday 2026-01-21",
            "",
            "### Expenses",
        ]
        result = find_section_in_date(lines, 0, "expenses")
        assert result is None  # Expenses is in Tuesday, not Monday


class TestFindSectionEnd:
    """Tests for find_section_end function."""

    def test_find_section_end_at_next_section(self):
        """Section ends at next section header."""
        lines = [
            "### Expenses",
            "",
            "* EUR 15.00",
            "",
            "### Maintenance",
        ]
        result = find_section_end(lines, 0)
        assert result == 4

    def test_find_section_end_at_date(self):
        """Section ends at next date header."""
        lines = [
            "### Expenses",
            "",
            "* EUR 15.00",
            "",
            "## Tuesday 2026-01-21",
        ]
        result = find_section_end(lines, 0)
        assert result == 4

    def test_find_section_end_at_eof(self):
        """Section ends at end of file."""
        lines = [
            "### Expenses",
            "",
            "* EUR 15.00",
        ]
        result = find_section_end(lines, 0)
        assert result == 3


class TestParseDiaryExpenses:
    """Tests for parse_diary_expenses function."""

    def test_parse_expenses(self, sample_diary_file):
        """Parse expenses from diary file."""
        expenses = parse_diary_expenses(sample_diary_file)

        # Should find unreconciled expenses
        assert len(expenses) > 0

        # Check a specific expense
        lidl_expense = [e for e in expenses if "Lidl" in e["description"]]
        assert len(lidl_expense) == 1
        assert lidl_expense[0]["currency"] == "EUR"
        assert lidl_expense[0]["amount"] == 15.72

    def test_skip_reconciled(self, sample_diary_file):
        """Skip already reconciled expenses."""
        expenses = parse_diary_expenses(sample_diary_file)

        # The Billa expense is already reconciled
        billa_expense = [e for e in expenses if "Billa" in e["description"]]
        assert len(billa_expense) == 0

    def test_nonexistent_file(self, tmp_path):
        """Return empty list for nonexistent file."""
        expenses = parse_diary_expenses(tmp_path / "nonexistent.md")
        assert expenses == []


class TestMarkdownToDictMarkdownItPy:
    """Tests for markdown_to_dict function (markdown-it-py based)."""

    def test_structured_data(self):
        """Parser provides structured access to paragraphs and list items."""
        content = """\
# Header

Paragraph text.

* Item 1
* Item 2
"""
        result = markdown_to_dict(StringIO(content))
        assert "__paragraphs__" in result["Header"]
        assert result["Header"]["__paragraphs__"] == ["Paragraph text."]
        assert "__list_items__" in result["Header"]
        assert len(result["Header"]["__list_items__"]) == 2
        assert result["Header"]["__list_items__"][0]["text"] == "Item 1"


class TestContentIsComplete:
    """__content__ is the section's source text: what an exporter prints is all there is."""

    def test_table_in_content(self):
        content = "# Trip\n\n## Monday 2026-01-20\n\nLogs:\n\n| Time | COG |\n|---|---|\n| 1300 | 070 |\n"
        day = markdown_to_dict(StringIO(content))["Trip"]["Monday 2026-01-20"]
        assert "| 1300 | 070 |" in day["__content__"]

    def test_dash_bullet_expense_counted(self, tmp_path):
        from click.testing import CliRunner

        from diary_md.cli.digest import digest

        diary = tmp_path / "diary-2026.md"
        diary.write_text("# Trip\n\n## Tuesday 2026-01-20\n\n### Expenses\n\n- EUR 15.00 - groceries - Lidl\n")
        result = CliRunner().invoke(digest, ["--diary", str(diary), "expenses"])
        assert result.exit_code == 0, result.output
        assert "Total expenses: EUR 15.00" in result.output


class TestDuplicateHeadings:
    """A repeated heading never silently drops what came before it."""

    def test_file_position_is_heading_line(self):
        content = "# Trip\n\n## Monday 2026-01-19\n\nText.\n"
        result = markdown_to_dict(StringIO(content))
        assert result["Trip"]["__file_position__"] == 1
        assert result["Trip"]["Monday 2026-01-19"]["__file_position__"] == 3

    def test_repeated_subsection_in_one_day_is_merged(self):
        content = "# Trip\n\n## Monday 2026-01-19\n\n### Notes\n\nfirst\n\n### Notes\n\nsecond\n"
        notes = markdown_to_dict(StringIO(content))["Trip"]["Monday 2026-01-19"]["Notes"]
        assert "first" in notes["__content__"]
        assert "second" in notes["__content__"]
        assert notes["__paragraphs__"] == ["first", "second"]

    def test_same_date_twice_in_one_file_rejected(self):
        content = "# Trip\n\n## Monday 2026-01-19\n\na\n\n## Monday 2026-01-19\n\nb\n"
        md_dict = markdown_to_dict(StringIO(content))
        with pytest.raises(DiaryParseError, match="Duplicate date") as e:
            parse_diary_to_list(md_dict)
        assert "Line: 3" in str(e.value)
        assert "line 7" in str(e.value)

    def test_same_trip_in_two_files_is_merged(self):
        md_dict = {}
        for name, text in [
            ("a.md", "# Trip\n\n## Monday 2026-01-19\n\na\n"),
            ("b.md", "# Trip\n\n## Tuesday 2026-01-20\n\nb\n"),
        ]:
            stream = StringIO(text)
            stream.name = name
            merge_md_dict(md_dict, markdown_to_dict(stream))
        dates = [e["date"] for e in parse_diary_to_list(md_dict)]
        assert dates == ["2026-01-19", "2026-01-20"]

    @pytest.mark.parametrize("trip", ["# Trip\n\n##", "#"])
    def test_same_date_in_two_files_rejected(self, trip):
        md_dict = {}
        for name, body in [("a.md", "a"), ("b.md", "b")]:
            stream = StringIO(f"{trip} Monday 2026-01-19\n\n{body}\n")
            stream.name = name
            merge_md_dict(md_dict, markdown_to_dict(stream))
        with pytest.raises(DiaryParseError, match="Duplicate date") as e:
            parse_diary_to_list(md_dict)
        assert "a.md" in str(e.value)
        assert "b.md" in str(e.value)

    def test_same_date_different_itinerary_rejected(self):
        # Line 3 and line 12: the error names the later one, and the earlier as previous
        content = "# Trip\n\n## Monday 2026-01-19 A - B\n\na\n\n\n\n\n\n\n## Monday 2026-01-19\n\nb\n"
        with pytest.raises(DiaryParseError, match="Duplicate date") as e:
            parse_diary_to_list(markdown_to_dict(StringIO(content)))
        assert e.value.file_position == 12
        assert "line 3" in str(e.value)

    def test_same_date_in_two_trips_rejected(self):
        content = "# One\n\n## Monday 2026-01-19\n\na\n\n# Two\n\n## Monday 2026-01-19 B\n\nb\n"
        with pytest.raises(DiaryParseError, match="Duplicate date"):
            parse_diary_to_list(markdown_to_dict(StringIO(content)))
