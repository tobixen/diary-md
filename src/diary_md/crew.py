"""Crew lists from vCards and the diary's embarkments.

Harbour and border police want a crew list: name, nationality, date of birth,
passport number, and when each person came aboard.  The personal data lives in
the address book, as vCards; the dates live in the diary, in the
``Embarkments and disembarkments`` sections.  Nothing personal beyond first
names is written to the diary.

vCard properties read:

* ``N`` (family and given names), ``FN`` and ``NICKNAME`` — the names looked
  for in the diary;
* ``BDAY`` — date of birth;
* ``X-NATIONALITY`` — nationality, printed as written (an ISO 3166 code such
  as ``NO`` is a good choice);
* ``X-PASSPORT`` — passport (or ID card) number.

Who was aboard when is read only from the structured lines of the
``Embarkments and disembarkments`` sections (:class:`~diary_md.models.CrewMovement`):
``* Embarked: Kari``, ``* Disembarked: Kari - took the bus``,
``* Embarked and disembarked: Ola``.  Free text, there or anywhere else, is
not a crew movement.  A name is looked up among the vCards' given names, full names and
nicknames; a name with no vCard, or one shared by two vCards, is still listed,
with a warning, so the list is never short of a person.  ``Captain``,
``Skipper``, ``Kaptein``, ``Kapteinen`` and ``Skipperen`` stand for the
skipper and are not crew; their movements give :func:`skipper_absences`.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import vobject

from diary_md.models import SKIPPER_NAMES, CrewMovement, find_section

SECTION = "Embarkments and disembarkments"


@dataclass
class CrewMember:
    """A person from the address book."""

    uid: str
    full_name: str
    given: str = ""
    family: str = ""
    additional: str = ""  # middle names; not looked for in the diary
    nicknames: list[str] = field(default_factory=list)
    birthday: str | None = None
    nationality: str | None = None
    passport: str | None = None

    @property
    def given_names(self) -> str:
        """Given and middle names, for the crew list."""
        return " ".join(n for n in (self.given, self.additional) if n)

    @property
    def names(self) -> list[str]:
        """The spellings looked for in the diary, longest first."""
        names = {n for n in (self.full_name, self.given, *self.nicknames) if n}
        return sorted(names, key=len, reverse=True)


@dataclass
class Stint:
    """A stay on board; an open end is ``None``."""

    member: CrewMember
    embarked: date | None
    disembarked: date | None = None


def _value(card, name: str) -> str | None:
    prop = card.contents.get(name)
    if not prop:
        return None
    value = prop[0].value
    if isinstance(value, list):
        value = ",".join(value)
    return str(value).strip() or None


def _member(card) -> CrewMember:
    given = family = additional = ""
    if "n" in card.contents:
        n = card.n.value
        given, family, additional = (
            " ".join(part) if isinstance(part, list) else part for part in (n.given, n.family, n.additional)
        )
    full_name = _value(card, "fn") or f"{given} {family}".strip()
    nicknames = []
    for prop in card.contents.get("nickname", []):
        value = prop.value if isinstance(prop.value, list) else str(prop.value).split(",")
        nicknames.extend(v.strip() for v in value if v.strip())
    return CrewMember(
        uid=_value(card, "uid") or full_name,
        full_name=full_name,
        given=given,
        family=family,
        additional=additional,
        nicknames=nicknames,
        birthday=_value(card, "bday"),
        nationality=_value(card, "x-nationality"),
        passport=_value(card, "x-passport"),
    )


def load_vcards(paths: list[Path]) -> list[CrewMember]:
    """Read every vCard in the given ``.vcf`` files and directories of them."""
    files: list[Path] = []
    for path in paths:
        path = Path(path)
        files.extend(sorted(path.glob("*.vcf")) if path.is_dir() else [path])
    members = []
    for f in files:
        for card in vobject.readComponents(f.read_text(encoding="utf-8")):
            if card.name == "VCARD":
                members.append(_member(card))
    return members


def find_member(members: list[CrewMember], name: str) -> CrewMember:
    """The one member called ``name`` (any of their names); ``LookupError`` otherwise."""
    found = [m for m in members if name in m.names]
    if len(found) != 1:
        raise LookupError(f"{name!r} matches {len(found)} vCards, not one")
    return found[0]


# Someone who disembarks this long after the diary starts, with no "Embarked" line
# before, more likely had that line forgotten than was aboard since New Year
OPEN_START_GRACE = timedelta(days=7)


def find_stints(entries: list[dict], members: list[CrewMember]) -> tuple[list[Stint], list[str]]:
    """Stays on board from the crew movement lines of parsed diary ``entries``.

    Returns the stints and warnings about movements that do not add up.  A
    name with no vCard, or shared by several, gets a member of its own with
    only the name; :func:`missing_data` reports those.
    """
    warnings: list[str] = []
    first_day = min((date.fromisoformat(e["date"]) for e in entries), default=None)
    by_name: dict[str, list[CrewMember]] = {}
    for m in members:
        for name in m.names:
            by_name.setdefault(name, []).append(m)
    unknown: dict[str, CrewMember] = {}

    def person(name: str) -> CrewMember:
        found = by_name.get(name, [])
        if len(found) == 1:
            return found[0]
        # Listed all the same; missing_data() tells which vCard to fix
        uid = f"ambiguous:{name}" if found else f"unknown:{name}"
        return unknown.setdefault(name, CrewMember(uid=uid, full_name=name))

    stints: list[Stint] = []
    open_stints: dict[str, Stint] = {}
    seen: set[str] = set()
    for day, movement in _movements(entries, warnings):
        if movement.problem:
            warnings.append(f"{day}: {movement.problem}")
        name = movement.name
        if name is None or name.lower() in SKIPPER_NAMES:
            continue
        member = person(name)
        current = open_stints.get(member.uid)
        if movement.action == "visit" and current:
            warnings.append(f"{day}: {name} embarked and disembarked, but was aboard since {current.embarked}")
            continue
        if movement.action in ("embark", "visit"):
            if current:
                warnings.append(f"{day}: {name} embarked, but was aboard since {current.embarked}")
            else:
                current = Stint(member, day)
                stints.append(current)
                open_stints[member.uid] = current
        if movement.action in ("disembark", "visit"):
            if current:
                current.disembarked = day
                del open_stints[member.uid]
            elif member.uid in seen:
                warnings.append(f"{day}: {name} disembarked, but was not aboard")
            else:
                # Aboard since before the diary starts
                stints.append(Stint(member, None, day))
                if first_day is not None and day - first_day > OPEN_START_GRACE:
                    warnings.append(
                        f"{day}: {name} disembarked with no Embarked line before, so is listed as aboard"
                        f" since {first_day}"
                    )
        seen.add(member.uid)
    return stints, warnings


def _movements(entries: list[dict], warnings: list[str] | None = None):
    """(day, movement) for every crew movement line, in date order.

    A line that looks like a mistyped movement line is added to ``warnings``.
    """
    for entry in sorted(entries, key=lambda e: e["date"]):
        section = find_section(entry, SECTION)
        if not section:
            continue
        day = date.fromisoformat(entry["date"])
        for line in section.get("__content__", "").splitlines():
            movement = CrewMovement.parse(line)
            if movement:
                yield day, movement
            elif warnings is not None and CrewMovement.near_miss(line):
                warnings.append(f"{day}: not read as a crew movement, check the spelling: {line.strip()!r}")


def skipper_absences(entries: list[dict]) -> tuple[list[tuple[date | None, date | None]], list[str]]:
    """Periods the skipper (see :data:`~diary_md.models.SKIPPER_NAMES`) was off the boat.

    The days between a disembarkment and the next embarkment: the skipper was
    aboard part of the leaving and the return day, so those are not included
    (back the next day is no absence).  An open end is ``None``: still away,
    or, for a return with no recorded leaving, away since before the diary
    starts.  A visit (both on one day) is not an absence.  Returns the
    absences and warnings about movements that do not add up.
    """
    absences: list[tuple[date | None, date | None]] = []
    warnings: list[str] = []
    away: date | None = None
    seen = False
    for day, movement in _movements(entries):
        if movement.action == "visit" or (movement.name or "").lower() not in SKIPPER_NAMES:
            continue
        if movement.action == "disembark":
            if away is not None:
                warnings.append(f"{day}: the skipper disembarked, but was away since {away}")
            else:
                away = day
        elif away is not None:
            absences.append((away, day))
            away = None
        elif seen:
            warnings.append(f"{day}: the skipper embarked, but was not away")
        else:
            absences.append((None, day))
        seen = True
    if away is not None:
        absences.append((away, None))
    one_day = timedelta(days=1)
    absences = [
        (left and left + one_day, back and back - one_day)
        for left, back in absences
        if left is None or back is None or back - left > one_day
    ]
    return absences, warnings


def crew_on(stints: list[Stint], start: date, end: date) -> list[Stint]:
    """The stints overlapping ``start``..``end``, both days included.

    Someone leaving on ``start`` was aboard that day, so is listed.
    """
    return [
        s
        for s in stints
        if (s.embarked is None or s.embarked <= end) and (s.disembarked is None or s.disembarked >= start)
    ]


COLUMNS = (
    "No",
    "Role",
    "Surname",
    "Given names",
    "Nationality",
    "Date of birth",
    "Passport no.",
    "Embarked",
    "Disembarked",
)


def crew_rows(stints: list[Stint], skipper: CrewMember | None = None) -> list[dict[str, str]]:
    """Rows for the crew list, the skipper first."""
    listed = [(skipper, "Skipper", None, None)] if skipper else []
    listed += [
        (s.member, "Crew", s.embarked, s.disembarked)
        for s in sorted(stints, key=lambda s: (s.embarked or date.min, s.member.family))
        if not skipper or s.member.uid != skipper.uid
    ]
    return [
        {
            "No": str(i),
            "Role": role,
            "Surname": m.family or m.full_name,
            "Given names": m.given_names,
            "Nationality": m.nationality or "",
            "Date of birth": m.birthday or "",
            "Passport no.": m.passport or "",
            "Embarked": str(embarked or ""),
            "Disembarked": str(disembarked or ""),
        }
        for i, (m, role, embarked, disembarked) in enumerate(listed, 1)
    ]


def missing_data(members: list[CrewMember]) -> list[str]:
    """Warnings for listed people whose vCard lacks something the police ask for."""
    warnings = []
    for m in members:
        if m.uid.startswith("unknown:"):
            warnings.append(f"{m.full_name}: no vCard has that name")
            continue
        if m.uid.startswith("ambiguous:"):
            warnings.append(f"{m.full_name}: ambiguous, several vCards have that name; write the full name")
            continue
        missing = [
            what
            for what, value in (("nationality", m.nationality), ("birthday", m.birthday), ("passport", m.passport))
            if not value
        ]
        if missing:
            warnings.append(f"{m.full_name}: no {', no '.join(missing)} in the vCard")
    return warnings
