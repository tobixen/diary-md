"""Tests for diary_md.cli.update module."""

from datetime import datetime

from diary_md.cli.update import (
    detect_diary_language,
    format_date_header,
    format_section_header,
    get_diary_file,
    update_diary,
    write_section,
)
from diary_md.parser import find_or_create_date_section, find_section_in_date

NORWEGIAN_DIARY = """\
# Oslo-stay February

## Tirsdag 2026-02-03

Ankomst Oslo.

### Tidsbruk

* Pauser (mat, soving, underholding, etc)   -      10.4h

## Onsdag 2026-02-04

Enda en dag.

### Tidsbruk

* Pauser (mat, soving, underholding, etc)   -       8.2h

## Fredag 2026-02-06

Endelig fredag.

### Kostnader

* NOK 100 - mat - Rema 1000
"""

ENGLISH_DIARY = """\
# Summer Trip

## Monday 2026-01-20

Some content.

### Expenses

* EUR 15.00 - groceries - Lidl

## Wednesday 2026-01-22

More content.
"""


class TestDetectDiaryLanguage:
    """Tests for detect_diary_language."""

    def test_norwegian_diary(self):
        assert detect_diary_language(NORWEGIAN_DIARY) == "no"

    def test_english_diary(self):
        assert detect_diary_language(ENGLISH_DIARY) == "en"

    def test_empty_content(self):
        assert detect_diary_language("") == "en"

    def test_no_date_headers(self):
        assert detect_diary_language("# Just a title\n\nSome text.") == "en"


class TestFormatDateHeader:
    """Tests for format_date_header."""

    def test_english(self):
        dt = datetime(2026, 2, 6)  # Friday
        assert format_date_header(dt, "en") == "## Friday 2026-02-06"

    def test_norwegian(self):
        dt = datetime(2026, 2, 6)  # Fredag
        assert format_date_header(dt, "no") == "## Fredag 2026-02-06"

    def test_norwegian_monday(self):
        dt = datetime(2026, 2, 9)  # Mandag
        assert format_date_header(dt, "no") == "## Mandag 2026-02-09"

    def test_default_is_english(self):
        dt = datetime(2026, 2, 6)
        assert format_date_header(dt) == "## Friday 2026-02-06"


class TestFormatSectionHeader:
    """Tests for format_section_header."""

    def test_english(self):
        assert format_section_header("expenses", "en") == "### Expenses"

    def test_norwegian_expenses(self):
        assert format_section_header("expenses", "no") == "### Kostnader"

    def test_norwegian_maintenance(self):
        assert format_section_header("maintenance", "no") == "### Vedlikehold"

    def test_unknown_section_norwegian(self):
        """Unknown sections fall back to title-cased English name."""
        assert format_section_header("custom stuff", "no") == "### Custom Stuff"


class TestFindOrCreateDateSectionNorwegian:
    """Tests for find_or_create_date_section with Norwegian content."""

    def test_find_existing_norwegian_date(self):
        line_num, exists = find_or_create_date_section(NORWEGIAN_DIARY, datetime(2026, 2, 6))
        assert exists is True
        assert "Fredag 2026-02-06" in NORWEGIAN_DIARY.split("\n")[line_num]

    def test_find_nonexistent_date_in_norwegian(self):
        line_num, exists = find_or_create_date_section(NORWEGIAN_DIARY, datetime(2026, 2, 5))
        assert exists is False
        # Should be inserted between 2026-02-04 and 2026-02-06
        lines = NORWEGIAN_DIARY.split("\n")
        # The insertion point should be after Onsdag content, before Fredag
        assert line_num > 0
        assert line_num <= len(lines)


class TestFindSectionInDateWithAliases:
    """Tests for find_section_in_date with alias matching."""

    def test_find_kostnader_with_expenses(self):
        """Searching for 'expenses' should find '### Kostnader'."""
        lines = NORWEGIAN_DIARY.split("\n")
        # Find Fredag 2026-02-06
        date_line = next(i for i, line in enumerate(lines) if "Fredag 2026-02-06" in line)
        result = find_section_in_date(lines, date_line, "expenses")
        assert result is not None
        assert "Kostnader" in lines[result]

    def test_find_tidsbruk_with_time_tracking(self):
        """Searching for 'time tracking' should find '### Tidsbruk'."""
        lines = NORWEGIAN_DIARY.split("\n")
        date_line = next(i for i, line in enumerate(lines) if "Tirsdag 2026-02-03" in line)
        result = find_section_in_date(lines, date_line, "time tracking")
        assert result is not None
        assert "Tidsbruk" in lines[result]

    def test_find_english_section_directly(self):
        """Searching for 'expenses' should find '### Expenses' in English diary."""
        lines = ENGLISH_DIARY.split("\n")
        date_line = next(i for i, line in enumerate(lines) if "Monday 2026-01-20" in line)
        result = find_section_in_date(lines, date_line, "expenses")
        assert result is not None
        assert "Expenses" in lines[result]


class TestUpdateDiaryNorwegian:
    """Tests for update_diary with Norwegian diary content."""

    def test_add_to_existing_kostnader_section(self, tmp_path):
        """Adding expenses to a Norwegian diary with existing Kostnader section."""
        diary_file = tmp_path / "diary-oslo-2026.md"
        diary_file.write_text(NORWEGIAN_DIARY)

        update_diary(
            diary_file,
            datetime(2026, 2, 6),
            "expenses",
            "* NOK 318 - mat - Coop Prix",
        )

        content = diary_file.read_text()
        lines = content.split("\n")

        # Find the Kostnader section under Fredag
        in_fredag = False
        in_kostnader = False
        found_new_entry = False
        found_existing_entry = False
        for line in lines:
            if "Fredag 2026-02-06" in line:
                in_fredag = True
            elif line.startswith("## ") and in_fredag:
                break
            if in_fredag and "### Kostnader" in line:
                in_kostnader = True
            if in_kostnader and "NOK 318" in line:
                found_new_entry = True
            if in_kostnader and "NOK 100" in line:
                found_existing_entry = True

        assert found_new_entry, "New expense entry not found under Kostnader"
        assert found_existing_entry, "Existing expense entry disappeared"

    def test_create_new_section_in_norwegian(self, tmp_path):
        """Creating a new section in Norwegian diary uses Norwegian name."""
        diary_file = tmp_path / "diary-oslo-2026.md"
        diary_file.write_text(NORWEGIAN_DIARY)

        update_diary(
            diary_file,
            datetime(2026, 2, 3),
            "expenses",
            "* NOK 50 - mat - Kiwi",
        )

        content = diary_file.read_text()
        # New section should use Norwegian name
        assert "### Kostnader" in content
        # Should be under Tirsdag 2026-02-03
        lines = content.split("\n")
        tirsdag_line = next(i for i, line in enumerate(lines) if "Tirsdag 2026-02-03" in line)
        onsdag_line = next(i for i, line in enumerate(lines) if "Onsdag 2026-02-04" in line)
        kostnader_lines = [
            i for i, line in enumerate(lines) if "### Kostnader" in line and tirsdag_line < i < onsdag_line
        ]
        assert len(kostnader_lines) == 1

    def test_create_new_date_in_norwegian(self, tmp_path):
        """Creating a new date section in Norwegian diary uses Norwegian weekday."""
        diary_file = tmp_path / "diary-oslo-2026.md"
        diary_file.write_text(NORWEGIAN_DIARY)

        update_diary(
            diary_file,
            datetime(2026, 2, 5),  # Torsdag
            "expenses",
            "* NOK 200 - mat - Meny",
        )

        content = diary_file.read_text()
        assert "## Torsdag 2026-02-05" in content
        assert "### Kostnader" in content


class TestGetDiaryFile:
    """Test choosing the diary file to update."""

    def test_falls_back_to_target_year(self, tmp_path):
        """Without a matching file, use the target date's year, not today's."""
        (tmp_path / f"diary-{datetime.now().year}.md").write_text("")
        result = get_diary_file(datetime(2019, 6, 1), tmp_path)
        assert result == tmp_path / "diary-2019.md"

    def test_uses_existing_matching_file(self, tmp_path):
        """An existing file covering the date wins over the fallback."""
        (tmp_path / "diary-2019.md").write_text("")
        result = get_diary_file(datetime(2019, 6, 1), tmp_path)
        assert result == tmp_path / "diary-2019.md"


class TestWriteSection:
    """write_section: put a whole block of lines into a section, in one of three modes."""

    OLD = ["* Pauser (mat, soving, underholding, etc)   -      10.4h"]
    NEW = [
        "* Pauser (mat, soving, underholding, etc)   -      11.0h",
        "* Jobb                                      -       2.0h",
    ]

    def tirsdag_body(self, diary_file):
        """The lines of the Tidsbruk section under Tirsdag 2026-02-03, blank lines dropped."""
        lines = diary_file.read_text().split("\n")
        start = lines.index("## Tirsdag 2026-02-03")
        header = lines.index("### Tidsbruk", start)
        end = lines.index("## Onsdag 2026-02-04")
        return [line for line in lines[header + 1 : end] if line.strip()]

    def setup_diary(self, tmp_path):
        diary_file = tmp_path / "diary-oslo-2026.md"
        diary_file.write_text(NORWEGIAN_DIARY)
        return diary_file

    def test_default_same_content_is_a_no_op(self, tmp_path, capsys):
        diary_file = self.setup_diary(tmp_path)
        assert write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.OLD) == "unchanged"
        assert diary_file.read_text() == NORWEGIAN_DIARY
        assert "Warning" not in capsys.readouterr().err

    def test_default_different_content_warns_and_leaves_file(self, tmp_path, capsys):
        diary_file = self.setup_diary(tmp_path)
        assert write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.NEW) == "conflict"
        assert diary_file.read_text() == NORWEGIAN_DIARY
        err = capsys.readouterr().err
        assert "Warning" in err
        # A library, not a CLI: it names the modes, not some caller's flags
        assert "--replace" not in err
        assert "replace" in err

    def test_default_fills_empty_section(self, tmp_path):
        diary_file = tmp_path / "diary.md"
        diary_file.write_text("## Tirsdag 2026-02-03\n\n### Tidsbruk\n\n## Onsdag 2026-02-04\n")
        assert write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.NEW) == "changed"
        assert self.tirsdag_body(diary_file) == self.NEW

    def test_default_creates_missing_section_and_date(self, tmp_path):
        diary_file = self.setup_diary(tmp_path)
        assert write_section(diary_file, datetime(2026, 2, 5), "Tidsbruk", self.NEW) == "changed"
        content = diary_file.read_text()
        assert "## Torsdag 2026-02-05\n\n### Tidsbruk\n\n" + "\n".join(self.NEW) in content
        # And a second run is a no-op
        assert write_section(diary_file, datetime(2026, 2, 5), "Tidsbruk", self.NEW) == "unchanged"
        assert diary_file.read_text() == content

    def test_append_keeps_old_lines(self, tmp_path):
        diary_file = self.setup_diary(tmp_path)
        assert write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.NEW, mode="append") == "changed"
        assert self.tirsdag_body(diary_file) == self.OLD + self.NEW

    def test_replace_throws_out_old_content(self, tmp_path):
        diary_file = tmp_path / "diary.md"
        diary_file.write_text(
            "## Tirsdag 2026-02-03\n\n### Tidsbruk\n\nSome note\n\n* Old   -   1.0h\n\n## Onsdag 2026-02-04\n"
        )
        assert write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.NEW, mode="replace") == "changed"
        assert self.tirsdag_body(diary_file) == self.NEW
        assert "### Tidsbruk\n\n" + "\n".join(self.NEW) + "\n\n## Onsdag" in diary_file.read_text()

    def test_replace_same_content_does_not_touch_file(self, tmp_path):
        diary_file = self.setup_diary(tmp_path)
        assert write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.OLD, mode="replace") == "unchanged"
        assert diary_file.read_text() == NORWEGIAN_DIARY

    def test_dry_run_changes_nothing(self, tmp_path):
        diary_file = self.setup_diary(tmp_path)
        write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.NEW, mode="replace", dry_run=True)
        assert diary_file.read_text() == NORWEGIAN_DIARY

    def test_dry_run_shows_context(self, tmp_path, capsys):
        diary_file = self.setup_diary(tmp_path)
        write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.NEW, mode="replace", dry_run=True)
        out = capsys.readouterr().out
        assert "Context:" in out
        assert ">>> " in out
        assert "### Tidsbruk" in out

    def test_block_with_blank_line_is_unchanged_on_rerun(self, tmp_path):
        diary_file = self.setup_diary(tmp_path)
        block = ["* one", "", "* two"]
        assert write_section(diary_file, datetime(2026, 2, 5), "Tidsbruk", block) == "changed"
        content = diary_file.read_text()
        assert write_section(diary_file, datetime(2026, 2, 5), "Tidsbruk", block) == "unchanged"
        assert write_section(diary_file, datetime(2026, 2, 5), "Tidsbruk", block, mode="replace") == "unchanged"
        assert diary_file.read_text() == content

    def test_empty_block_is_refused(self, tmp_path):
        import pytest

        diary_file = self.setup_diary(tmp_path)
        with pytest.raises(ValueError, match="no lines"):
            write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", [])
        assert diary_file.read_text() == NORWEGIAN_DIARY

    def test_dry_run_context_is_at_the_insert_point(self, tmp_path, capsys):
        diary_file = self.setup_diary(tmp_path)
        # The same line already sits under Tirsdag; the new one goes under Onsdag
        write_section(diary_file, datetime(2026, 2, 4), "Tidsbruk", self.OLD, mode="append", dry_run=True)
        out = capsys.readouterr().out
        marked = [line for line in out.split("\n") if line.startswith(">>> ")]
        lines = NORWEGIAN_DIARY.split("\n")
        onsdag = lines.index("## Onsdag 2026-02-04")
        assert len(marked) == 1
        assert int(marked[0].split()[1].rstrip(":")) > onsdag

    def test_rerun_after_creating_section_in_existing_date(self, tmp_path):
        diary_file = self.setup_diary(tmp_path)
        assert write_section(diary_file, datetime(2026, 2, 6), "Tidsbruk", self.NEW) == "changed"
        content = diary_file.read_text()
        assert write_section(diary_file, datetime(2026, 2, 6), "Tidsbruk", self.NEW) == "unchanged"
        assert diary_file.read_text() == content

    def test_section_found_through_alias(self, tmp_path):
        diary_file = self.setup_diary(tmp_path)
        assert (
            write_section(diary_file, datetime(2026, 2, 6), "expenses", ["* NOK 100 - mat - Rema 1000"]) == "unchanged"
        )

    def test_dry_run_reports_conflict_and_unchanged(self, tmp_path):
        diary_file = self.setup_diary(tmp_path)
        assert write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.NEW, dry_run=True) == "conflict"
        assert write_section(diary_file, datetime(2026, 2, 3), "Tidsbruk", self.OLD, dry_run=True) == "unchanged"
        assert diary_file.read_text() == NORWEGIAN_DIARY
