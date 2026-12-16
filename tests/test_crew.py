"""Tests for diary_md.crew and ``diary-digest crew-list``.

All names, birthdays and passport numbers here are invented.
"""

import csv
import io
from datetime import date

import pytest
from click.testing import CliRunner

from diary_md.cli.digest import digest
from diary_md.crew import crew_on, crew_rows, find_stints, load_vcards, missing_data, skipper_absences
from diary_md.parser import markdown_to_dict, parse_diary_to_list


def vcard(uid, given, family, *, bday=None, nationality=None, passport=None, nickname=None):
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"UID:{uid}", f"FN:{given} {family}", f"N:{family};{given};;;"]
    if nickname:
        lines.append(f"NICKNAME:{nickname}")
    if bday:
        lines.append(f"BDAY:{bday}")
    if nationality:
        lines.append(f"X-NATIONALITY:{nationality}")
    if passport:
        lines.append(f"X-PASSPORT:{passport}")
    lines.append("END:VCARD")
    return "\r\n".join(lines) + "\r\n"


KARI = vcard("uid-kari", "Kari", "Nordmann", bday="1990-02-03", nationality="NO", passport="NO1234567")
PER = vcard("uid-per", "Per", "Hansen", bday="1985-12-24", nationality="DK", passport="DK7654321", nickname="Pelle")
SKIP = vcard("uid-skip", "Sven", "Skipper", bday="1970-01-01", nationality="NO", passport="NO0000001")
ANNA = vcard("uid-anna", "Anna", "Example", nationality="DE")  # no birthday, no passport

DIARY = """\
# Test trip

## Monday 2026-07-06 - Northport

Kari joined today, and Per left (free text: not a crew movement).

### Embarkments and disembarkments

* Kari joined, as free text — ignored
* Embarked: Kari
* Embarked and disembarked: Pelle - day trip

## Tuesday 2026-07-07 - Northport

### Embarkments and disembarkments

* Embarked: Pelle - came aboard in the evening
* Embarked: Anna - came with him

## Thursday 2026-07-09 - Fishing Village

### Embarkments and disembarkments

* Disembarked: Kari
* Embarked: Anna
* Embarked: Bob

## Saturday 2026-07-11 - Southport

### Embarkments and disembarkments

* Disembarked: Per Hansen - went ashore
* Disembarked: Captain - went ashore
* Disembarked: Kari, Per
* Embarked: the dog

## Monday 2026-07-13 - Southport

### Embarkments and disembarkments

* Embarked: Captain - is back
"""


@pytest.fixture
def vcf_dir(tmp_path):
    d = tmp_path / "contacts"
    d.mkdir()
    (d / "kari.vcf").write_text(KARI)
    (d / "two.vcf").write_text(PER + SKIP)
    (d / "anna.vcf").write_text(ANNA)
    (d / "ignored.txt").write_text("not a vcard")
    return d


@pytest.fixture
def diary_file(tmp_path):
    f = tmp_path / "diary-2026.md"
    f.write_text(DIARY)
    return f


def entries_of(diary_file):
    with open(diary_file) as f:
        return parse_diary_to_list(markdown_to_dict(f))


def by_uid(members):
    return {m.uid: m for m in members}


def section(day, text, name="Embarkments and disembarkments"):
    return {"date": day, name: {"__content__": text}}


class TestLoadVcards:
    def test_directory_and_multi_card_file(self, vcf_dir):
        members = by_uid(load_vcards([vcf_dir]))
        assert set(members) == {"uid-kari", "uid-per", "uid-skip", "uid-anna"}
        per = members["uid-per"]
        assert per.given == "Per"
        assert per.family == "Hansen"
        assert per.nationality == "DK"
        assert per.birthday == "1985-12-24"
        assert per.passport == "DK7654321"
        assert "Pelle" in per.names

    def test_single_file(self, vcf_dir):
        assert [m.uid for m in load_vcards([vcf_dir / "kari.vcf"])] == ["uid-kari"]

    def test_missing_fields_are_none(self, vcf_dir):
        anna = by_uid(load_vcards([vcf_dir]))["uid-anna"]
        assert anna.birthday is None
        assert anna.passport is None

    def test_middle_names(self, tmp_path):
        f = tmp_path / "x.vcf"
        f.write_text(KARI.replace("N:Nordmann;Kari;;;", "N:Nordmann;Kari;Anne Marie;;"))
        stints, _ = find_stints([section("2026-07-01", "* Embarked: Kari\n")], load_vcards([f]))
        assert [s.member.uid for s in stints] == ["uid-kari"]
        assert crew_rows(stints)[0]["Given names"] == "Kari Anne Marie"

    def test_folded_lines(self, tmp_path):
        f = tmp_path / "x.vcf"
        f.write_text(KARI.replace("X-PASSPORT:NO1234567", "X-PASSPORT:NO123\r\n 4567"))
        assert load_vcards([f])[0].passport == "NO1234567"


class TestFindStints:
    def test_structured_entries_only(self, diary_file, vcf_dir):
        stints, warnings = find_stints(entries_of(diary_file), load_vcards([vcf_dir]))
        got = sorted((s.member.full_name, s.embarked, s.disembarked) for s in stints)
        assert got == [
            ("Anna Example", date(2026, 7, 7), None),
            ("Bob", date(2026, 7, 9), None),
            ("Kari Nordmann", date(2026, 7, 6), date(2026, 7, 9)),
            ("Per Hansen", date(2026, 7, 6), date(2026, 7, 6)),
            ("Per Hansen", date(2026, 7, 7), date(2026, 7, 11)),
        ]
        text = "\n".join(warnings)
        assert "Anna embarked, but was aboard" in text
        assert "Captain" not in text  # the skipper is not crew
        assert "2026-07-11: no name in" in text  # "the dog"
        assert "2026-07-11: one person per line" in text  # "Kari, Per"
        assert "Bob: no vCard" in "\n".join(missing_data([s.member for s in stints]))

    def test_disembark_without_embark_is_open_start(self, vcf_dir):
        stints, _ = find_stints([section("2026-07-01", "* Disembarked: Kari\n")], load_vcards([vcf_dir]))
        assert [(s.member.uid, s.embarked, s.disembarked) for s in stints] == [("uid-kari", None, date(2026, 7, 1))]

    def test_open_start_near_the_diary_start_is_not_warned_about(self, vcf_dir):
        entries = [section("2026-01-01", "Happy new year\n"), section("2026-01-05", "* Disembarked: Kari\n")]
        _, warnings = find_stints(entries, load_vcards([vcf_dir]))
        assert warnings == []

    def test_open_start_long_after_the_diary_start_is_warned_about(self, vcf_dir):
        # Most likely a forgotten "Embarked" line: Kari would be listed from 1 January
        entries = [section("2026-01-01", "Happy new year\n"), section("2026-09-10", "* Disembarked: Kari\n")]
        stints, warnings = find_stints(entries, load_vcards([vcf_dir]))
        assert [(s.member.uid, s.embarked, s.disembarked) for s in stints] == [("uid-kari", None, date(2026, 9, 10))]
        assert len(warnings) == 1
        assert warnings[0].startswith("2026-09-10: Kari disembarked")
        assert "no Embarked line" in warnings[0]

    def test_norwegian_section_and_keywords(self, vcf_dir):
        entries = [
            section("2026-07-01", "* Påmønstret: Kari\n* Påmønstret: Per\n", "Av- og påmønstringer"),
            section("2026-07-03", "* Avmønstret: Kari\n* På- og avmønstret: Anna\n", "Av- og påmønstringer"),
        ]
        stints, warnings = find_stints(entries, load_vcards([vcf_dir]))
        got = sorted((s.member.uid, s.embarked, s.disembarked) for s in stints)
        assert got == [
            ("uid-anna", date(2026, 7, 3), date(2026, 7, 3)),
            ("uid-kari", date(2026, 7, 1), date(2026, 7, 3)),
            ("uid-per", date(2026, 7, 1), None),
        ]
        assert warnings == []

    def test_ambiguous_first_name(self, tmp_path):
        f = tmp_path / "x.vcf"
        f.write_text(KARI + vcard("uid-kari2", "Kari", "Svensson"))
        stints, warnings = find_stints([section("2026-07-01", "* Embarked: Kari\n")], load_vcards([f]))
        assert [s.member.full_name for s in stints] == ["Kari"]
        assert warnings == []
        assert "ambiguous" in missing_data([stints[0].member])[0]

    def test_full_name_disambiguates(self, tmp_path):
        f = tmp_path / "x.vcf"
        f.write_text(KARI + vcard("uid-kari2", "Kari", "Svensson"))
        stints, _ = find_stints([section("2026-07-01", "* Embarked: Kari Svensson\n")], load_vcards([f]))
        assert [s.member.uid for s in stints] == ["uid-kari2"]

    def test_visit_while_aboard_leaves_the_stay_open(self, vcf_dir):
        entries = [
            section("2026-07-01", "* Embarked: Kari\n"),
            section("2026-07-03", "* Embarked and disembarked: Kari\n"),
        ]
        stints, warnings = find_stints(entries, load_vcards([vcf_dir]))
        assert [(s.member.uid, s.embarked, s.disembarked) for s in stints] == [("uid-kari", date(2026, 7, 1), None)]
        assert len(warnings) == 1
        assert "2026-07-03: Kari" in warnings[0]
        assert "aboard since 2026-07-01" in warnings[0]

    @pytest.mark.parametrize(
        "line",
        ["* embarked: Kari", "* Embarked and Disembarked: Ola", "* **Embarked:** Kari", "* Embarked - Kari"],
    )
    def test_near_miss_is_warned_about(self, vcf_dir, line):
        stints, warnings = find_stints([section("2026-07-01", line + "\n")], load_vcards([vcf_dir]))
        assert stints == []
        assert len(warnings) == 1
        assert warnings[0].startswith("2026-07-01: ")
        assert line in warnings[0]

    def test_free_text_is_not_warned_about(self, vcf_dir):
        text = "* Kari joined, as free text\nShe came by bus.\n* Embarked: Kari\n"
        stints, warnings = find_stints([section("2026-07-01", text)], load_vcards([vcf_dir]))
        assert len(stints) == 1
        assert warnings == []


class TestCrewOn:
    def test_range_overlap(self, diary_file, vcf_dir):
        stints, _ = find_stints(entries_of(diary_file), load_vcards([vcf_dir]))

        def names(day):
            return sorted(s.member.full_name for s in crew_on(stints, day, day))

        assert names(date(2026, 7, 6)) == ["Kari Nordmann", "Per Hansen"]
        # Leaving on the day still counts as aboard that day
        assert names(date(2026, 7, 9)) == ["Anna Example", "Bob", "Kari Nordmann", "Per Hansen"]
        assert names(date(2026, 7, 12)) == ["Anna Example", "Bob"]


class TestCrewListCli:
    def run(self, diary_file, vcf_dir, *args):
        return CliRunner().invoke(digest, ["--diary", str(diary_file), "crew-list", "--vcards", str(vcf_dir), *args])

    def test_csv_for_a_date(self, diary_file, vcf_dir):
        result = self.run(diary_file, vcf_dir, "--date", "2026-07-10", "--skipper", "Sven", "--format", "csv")
        assert result.exit_code == 0, result.output
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        assert [r["Surname"] for r in rows] == ["Skipper", "Example", "Hansen", "Bob"]
        assert rows[0]["Role"] == "Skipper"
        assert rows[2] == {
            "No": "3",
            "Role": "Crew",
            "Surname": "Hansen",
            "Given names": "Per",
            "Nationality": "DK",
            "Date of birth": "1985-12-24",
            "Passport no.": "DK7654321",
            "Embarked": "2026-07-07",
            "Disembarked": "2026-07-11",
        }
        # Missing personal data is warned about, not invented
        assert "Anna Example" in result.stderr
        assert "passport" in result.stderr

    def test_date_range_uses_global_options(self, diary_file, vcf_dir):
        result = CliRunner().invoke(
            digest,
            [
                "--diary",
                str(diary_file),
                "--from",
                "2026-07-06",
                "--to",
                "2026-07-06",
                "crew-list",
                "--vcards",
                str(vcf_dir),
                "--format",
                "csv",
            ],
        )
        assert result.exit_code == 0, result.output
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        assert [r["Surname"] for r in rows] == ["Hansen", "Nordmann"]

    def test_lone_from_runs_to_today(self, diary_file, vcf_dir):
        result = CliRunner().invoke(
            digest, ["--diary", str(diary_file), "--from", "2026-07-12", "crew-list", "--vcards", str(vcf_dir)]
        )
        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines()[0] == f"Crew list 2026-07-12 - {date.today()}"

    def test_lone_to_runs_from_the_diary_start(self, diary_file, vcf_dir):
        result = CliRunner().invoke(
            digest,
            [
                "--diary",
                str(diary_file),
                "--to",
                "2026-07-08",
                "crew-list",
                "--vcards",
                str(vcf_dir),
                "--format",
                "csv",
            ],
        )
        assert result.exit_code == 0, result.output
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        # Per's day trip on the first day is in the period
        assert [r["Surname"] for r in rows] == ["Hansen", "Nordmann", "Example", "Hansen"]

    def test_text_table(self, diary_file, vcf_dir):
        result = self.run(diary_file, vcf_dir, "--date", "2026-07-06")
        assert result.exit_code == 0, result.output
        lines = result.stdout.splitlines()
        assert lines[0] == "Crew list 2026-07-06"
        assert any(line.startswith("No  Role") and "Surname" in line for line in lines)
        assert any("Nordmann" in line and "NO1234567" in line for line in lines)

    def test_unknown_skipper_is_an_error(self, diary_file, vcf_dir):
        result = self.run(diary_file, vcf_dir, "--date", "2026-07-06", "--skipper", "Nobody")
        assert result.exit_code != 0
        assert "Nobody" in result.output


class TestSkipperAbsences:
    def test_absences(self, diary_file):
        # Left on the 11th and back on the 13th: aboard part of both days
        assert skipper_absences(entries_of(diary_file)) == ([(date(2026, 7, 12), date(2026, 7, 12))], [])

    def test_back_the_next_day_is_no_absence(self):
        entries = [
            section("2026-07-01", "* Disembarked: Skipper - flew home\n"),
            section("2026-07-02", "* Embarked: Skipper\n"),
        ]
        assert skipper_absences(entries) == ([], [])

    def test_open_absence(self):
        entries = [section("2026-07-01", "* Disembarked: Skipper - flew home\n")]
        assert skipper_absences(entries) == ([(date(2026, 7, 2), None)], [])

    def test_return_without_leaving_is_open_start(self):
        # Away since before the diary starts, as with the crew
        entries = [section("2026-07-05", "* Embarked: Captain\n")]
        assert skipper_absences(entries) == ([(None, date(2026, 7, 4))], [])

    def test_second_disembark_is_warned_about(self):
        entries = [
            section("2026-07-01", "* Disembarked: Captain\n"),
            section("2026-07-03", "* Disembarked: Captain\n"),
            section("2026-07-06", "* Embarked: Captain\n"),
        ]
        absences, warnings = skipper_absences(entries)
        assert absences == [(date(2026, 7, 2), date(2026, 7, 5))]
        assert len(warnings) == 1
        assert warnings[0].startswith("2026-07-03: ")
        assert "away since 2026-07-01" in warnings[0]

    def test_return_without_leaving_is_warned_about(self):
        entries = [
            section("2026-07-01", "* Disembarked: Captain\n"),
            section("2026-07-03", "* Embarked: Captain\n"),
            section("2026-07-06", "* Embarked: Kaptein\n"),
        ]
        absences, warnings = skipper_absences(entries)
        assert absences == [(date(2026, 7, 2), date(2026, 7, 2))]
        assert len(warnings) == 1
        assert warnings[0].startswith("2026-07-06: ")
        assert "not away" in warnings[0]

    def test_flagged_in_crew_list(self, diary_file, vcf_dir):
        result = CliRunner().invoke(
            digest, ["--diary", str(diary_file), "crew-list", "--vcards", str(vcf_dir), "--date", "2026-07-12"]
        )
        assert result.exit_code == 0, result.output
        assert "skipper was not aboard 2026-07-12" in result.stderr

    def test_not_flagged_outside_absence(self, diary_file, vcf_dir):
        result = CliRunner().invoke(
            digest, ["--diary", str(diary_file), "crew-list", "--vcards", str(vcf_dir), "--date", "2026-07-10"]
        )
        assert "skipper was not aboard" not in result.stderr
