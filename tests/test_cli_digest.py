"""Tests for diary_md.cli.digest module."""

import json

import pytest
from click.testing import CliRunner

from diary_md.cli.digest import digest


class TestDigestExpenses:
    """Tests for diary-digest expenses command."""

    def test_expenses_basic(self, sample_diary_file):
        """Parse and summarize expenses from diary."""
        runner = CliRunner()
        result = runner.invoke(digest, ["--diary", str(sample_diary_file), "expenses"])

        assert result.exit_code == 0
        assert "Expenses by category" in result.output
        assert "groceries" in result.output
        assert "Total expenses" in result.output

    def test_expenses_currency_conversion(self, sample_diary_file):
        """Expenses in different currencies are converted to EUR."""
        runner = CliRunner()
        result = runner.invoke(digest, ["--diary", str(sample_diary_file), "expenses"])

        assert result.exit_code == 0
        # NOK expenses should be converted
        assert "EUR" in result.output

    def test_expenses_with_date_filter(self, sample_diary_file):
        """Filter expenses by date range."""
        runner = CliRunner()
        result = runner.invoke(
            digest, ["--diary", str(sample_diary_file), "--from", "2026-01-20", "--to", "2026-01-20", "expenses"]
        )

        assert result.exit_code == 0


class TestDigestFindAllSubsections:
    """Tests for diary-digest find-all-subsections command."""

    def test_find_all_subsections(self, sample_diary_file, tmp_path):
        """Find all subsection titles in diary."""
        # Create a config file with allowable_subsections
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"allowable_subsections": ["Expenses", "Notes", "Weather"]}))

        runner = CliRunner()
        result = runner.invoke(
            digest, ["--diary", str(sample_diary_file), "find-all-subsections", "--config", str(config_file)]
        )

        assert result.exit_code == 0
        assert "Allowable, but missing" in result.output
        assert "Not allowable, but found" in result.output

    def test_find_subsections_reports_non_standard(self, tmp_path):
        """Report non-standard subsection names."""
        diary_content = """\
# Trip

## Tuesday 2026-01-20

### Custom Section

Some content here.
"""
        diary_file = tmp_path / "diary.md"
        diary_file.write_text(diary_content)

        # Create a config file that doesn't allow "Custom Section"
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"allowable_subsections": ["Expenses", "Notes"]}))

        runner = CliRunner()
        result = runner.invoke(
            digest, ["--diary", str(diary_file), "find-all-subsections", "--config", str(config_file)]
        )

        assert result.exit_code == 0
        assert "Not allowed: Custom Section" in result.output


class TestDigestMalformedDateHeader:
    """A malformed date header should not break commands that don't need dates."""

    @pytest.fixture
    def broken_diary_file(self, tmp_path):
        """Diary with a date header lacking the date part."""
        diary_file = tmp_path / "broken.md"
        diary_file.write_text("""\
# Trip

## Tuesday 2026-01-20

### Expenses

* EUR 15.72 - groceries - Lidl

## Tuesday

### Notes

Header above is missing its date.
""")
        return diary_file

    def test_find_all_subsections_ignores_date_parse_errors(self, broken_diary_file, tmp_path):
        """find-all-subsections only needs the section tree, not parsed dates."""
        # Explicit empty config, so the user's own config file is not picked up
        config_file = tmp_path / "config.json"
        config_file.write_text("{}")

        runner = CliRunner()
        result = runner.invoke(
            digest, ["--diary", str(broken_diary_file), "find-all-subsections", "--config", str(config_file)]
        )

        assert result.exit_code == 0
        assert "Expenses" in result.output
        assert "Notes" in result.output

    def test_export_web_json_ignores_date_parse_errors(self, broken_diary_file):
        """export-web-json works off the raw dict as well."""
        runner = CliRunner()
        result = runner.invoke(digest, ["--diary", str(broken_diary_file), "export-web-json"])

        assert result.exit_code == 0
        assert json.loads(result.output)["trips"]

    def test_date_parse_error_is_reported_without_traceback(self, broken_diary_file):
        """Commands that do need dates fail cleanly, not with a stack trace."""
        runner = CliRunner()
        result = runner.invoke(digest, ["--diary", str(broken_diary_file), "expenses"])

        assert result.exit_code != 0
        assert result.exception is None or isinstance(result.exception, SystemExit)
        assert "doesn't match expected format" in result.output
        assert "Traceback" not in result.output


class TestDigestHelp:
    """The help text should explain where the diary comes from."""

    def test_help_mentions_stdin_default(self):
        """--diary defaults to stdin; the user needs to be told."""
        runner = CliRunner()
        result = runner.invoke(digest, ["--help"])

        assert result.exit_code == 0
        assert "stdin" in result.output.lower()


class TestDigestSelectSubsection:
    """Tests for diary-digest select-subsection command."""

    def test_select_expenses_section(self, sample_diary_file):
        """Extract Expenses sections from diary."""
        runner = CliRunner()
        result = runner.invoke(
            digest, ["--diary", str(sample_diary_file), "select-subsection", "--section", "Expenses"]
        )

        assert result.exit_code == 0
        assert "EUR" in result.output or "NOK" in result.output

    def test_select_maintenance_section(self, sample_diary_file):
        """Extract Maintenance sections from diary."""
        runner = CliRunner()
        result = runner.invoke(
            digest, ["--diary", str(sample_diary_file), "select-subsection", "--section", "Maintenance"]
        )

        assert result.exit_code == 0
        assert "rudder" in result.output.lower()


class TestDigestExportJson:
    """Tests for diary-digest export-json command."""

    def test_export_json(self, sample_diary_file):
        """Export diary as JSON."""
        runner = CliRunner()
        result = runner.invoke(digest, ["--diary", str(sample_diary_file), "export-json"])

        assert result.exit_code == 0
        # Should be valid JSON (list)
        assert result.output.strip().startswith("[")
        assert result.output.strip().endswith("]")


class TestDigestPublic:
    """Tests for the public (redacted) export and its check."""

    DIARY = """\
# Fake Voyage

## Monday 2026-06-01 - Harbourtown

Ingrid fixed the winch with Zyxwort.

### Maintenance

Winch serviced.

<!-- private -->
Nor this.
<!-- /private -->

### Private

Nobody reads this.
"""

    @pytest.fixture(autouse=True)
    def no_user_config(self, tmp_path, monkeypatch):
        monkeypatch.setattr("diary_md.cli.digest.DEFAULT_CONFIG_FILE", tmp_path / "no-config.json")

    @pytest.fixture
    def files(self, tmp_path):
        diary = tmp_path / "diary.md"
        diary.write_text(self.DIARY)
        policy = tmp_path / "public.json"
        policy.write_text(
            json.dumps(
                {
                    "reviewed_up_to": "2026-06-30",
                    "public_sections": ["Maintenance"],
                    "private_sections": ["Private"],
                    "allow_words": ["Harbourtown"],
                    "people": [{"name": "Ingrid", "policy": "pseudonym", "pseudonym": "Astrid"}],
                }
            )
        )
        return diary, policy

    def test_check_public_reports_unknown_tokens(self, files):
        diary, policy = files
        result = CliRunner().invoke(digest, ["--diary", str(diary), "check-public", "--policy", str(policy)])
        assert result.exit_code == 1
        assert "Zyxwort" in result.output

    def test_export_refuses_with_unknown_tokens(self, files):
        diary, policy = files
        result = CliRunner().invoke(digest, ["--diary", str(diary), "export-web-json", "--public", str(policy)])
        assert result.exit_code != 0
        assert "Zyxwort" in result.output
        assert "Ingrid" not in result.output

    def test_export_public(self, files):
        diary, policy = files
        result = CliRunner().invoke(
            digest, ["--diary", str(diary), "export-web-json", "--public", str(policy), "--allow-unknown"]
        )
        assert result.exit_code == 0, result.output
        data = json.loads(result.stdout)
        day = data["trips"][0]["dates"][0]
        assert set(day["sections"]) == {"", "Maintenance"}
        assert "Astrid" in day["sections"][""]
        assert "Ingrid" not in result.stdout
        assert "Nor this" not in result.stdout

    def test_export_public_chapter_intro_and_left_out(self, files):
        diary, policy = files
        diary.write_text(
            self.DIARY.replace("# Fake Voyage\n", "# Fake Voyage\n\nA trip with Ingrid.\n")
            + "\n## Tuesday 2026-07-01\n\nNot yet.\n"
        )
        result = CliRunner().invoke(
            digest, ["--diary", str(diary), "export-web-json", "--public", str(policy), "--allow-unknown"]
        )
        assert result.exit_code == 0, result.output
        trip = json.loads(result.stdout)["trips"][0]
        assert trip["intro"] == 'A trip with "Astrid".'
        assert trip["leftOut"] == ["after"]
        assert "Not yet" not in result.stdout

    def test_export_without_intro_has_no_intro_key(self, files):
        diary, policy = files
        result = CliRunner().invoke(
            digest, ["--diary", str(diary), "export-web-json", "--public", str(policy), "--allow-unknown"]
        )
        trip = json.loads(result.stdout)["trips"][0]
        assert "intro" not in trip
        assert "leftOut" not in trip

    def test_check_public_reports_sections_not_allowed(self, files, tmp_path):
        diary, policy = files
        diary.write_text(
            self.DIARY.replace("Ingrid fixed the winch with Zyxwort.", "ok.") + "\n### Maintenence\n\nTypo.\n"
        )
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"allowable_subsections": ["Maintenance"]}))
        result = CliRunner().invoke(
            digest, ["--diary", str(diary), "check-public", "--policy", str(policy), "--config", str(config)]
        )
        assert result.exit_code == 1
        # Private is in the policy's private_sections, so it is allowed too
        assert "Maintenence" in result.output
        assert "Private (" not in result.output.split("allowable_subsections")[-1]
        assert "Unknown capitalised" not in result.output

    def test_check_public_section_alias_counts_as_listed(self, files, tmp_path):
        diary, policy = files
        diary.write_text(
            self.DIARY.replace("Ingrid fixed the winch with Zyxwort.", "ok.").replace(
                "### Maintenance", "### Vedlikehold"
            )
        )
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"allowable_subsections": ["Maintenance"]}))
        result = CliRunner().invoke(
            digest, ["--diary", str(diary), "check-public", "--policy", str(policy), "--config", str(config)]
        )
        assert result.exit_code == 0, result.output

    def test_check_public_without_allowable_list_skips_section_check(self, files):
        diary, policy = files
        diary.write_text(self.DIARY.replace("Ingrid fixed the winch with Zyxwort.", "ok."))
        result = CliRunner().invoke(digest, ["--diary", str(diary), "check-public", "--policy", str(policy)])
        assert result.exit_code == 0, result.output
        assert "no allowable_subsections" in result.output

    def test_bad_policy_is_a_clean_error(self, files, tmp_path):
        diary, _ = files
        bad = tmp_path / "bad.json"
        bad.write_text(json.dumps({"people": [{"name": "Ingrid", "policy": "sometimes"}]}))
        result = CliRunner().invoke(digest, ["--diary", str(diary), "check-public", "--policy", str(bad)])
        assert result.exit_code == 1
        assert "sometimes" in result.output
        assert not isinstance(result.exception, ValueError)

    def test_public_options_need_public(self, files):
        diary, policy = files
        result = CliRunner().invoke(digest, ["--diary", str(diary), "export-web-json", "--allow-unknown"])
        assert result.exit_code == 2
        assert "--public" in result.output


class TestSeveralDiaries:
    """Several --diary files are merged, not overwritten by each other."""

    def test_trip_spanning_two_files_keeps_both(self, tmp_path):
        a = tmp_path / "a.md"
        b = tmp_path / "b.md"
        a.write_text("# Trip\n\n## Monday 2026-01-19\n\na\n")
        b.write_text("# Trip\n\n## Tuesday 2026-01-20\n\nb\n")
        result = CliRunner().invoke(digest, ["--diary", str(a), "--diary", str(b), "export-json"])
        assert result.exit_code == 0, result.output
        assert [e["date"] for e in json.loads(result.output)] == ["2026-01-19", "2026-01-20"]

    def test_same_date_in_two_files_fails(self, tmp_path):
        a = tmp_path / "a.md"
        b = tmp_path / "b.md"
        a.write_text("# Trip\n\n## Monday 2026-01-19\n\na\n")
        b.write_text("# Trip\n\n## Monday 2026-01-19\n\nb\n")
        result = CliRunner().invoke(digest, ["--diary", str(a), "--diary", str(b), "export-json"])
        assert result.exit_code != 0
        assert "Duplicate date" in result.output
