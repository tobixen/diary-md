"""Data models for diary-md."""

import re
from dataclasses import dataclass
from datetime import datetime

DATE_FORMAT = "%Y-%m-%d"

# Valid weekday names (English and Norwegian)
WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAYS_NO = ("Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag")
VALID_WEEKDAYS = WEEKDAYS_EN + WEEKDAYS_NO

# Mapping from weekday name to day-of-week index (Monday=0, Sunday=6)
WEEKDAY_TO_INDEX = {day: i for i, day in enumerate(WEEKDAYS_EN)}
WEEKDAY_TO_INDEX.update({day: i for i, day in enumerate(WEEKDAYS_NO)})

# Section name aliases (canonical English name -> all known equivalents)
# This allows commands to work with diaries in any supported language
SECTION_ALIASES = {
    "Expenses": ["Kostnader", "Utgifter"],
    "Maintenance": ["Vedlikehold"],
    "Time tracking": ["Tidsbruk", "Time Tracking"],
    "Weather": ["Vær"],
    "Notes": ["Notater"],
    "Plans": ["Planer"],
    "Embarkments and disembarkments": ["Av- og påmønstringer"],
}

# Reverse mapping: any name -> canonical name
SECTION_TO_CANONICAL = {}
for canonical, aliases in SECTION_ALIASES.items():
    SECTION_TO_CANONICAL[canonical] = canonical
    for alias in aliases:
        SECTION_TO_CANONICAL[alias] = canonical


def find_section(entry: dict, canonical_name: str) -> dict | None:
    """Find a section in a diary entry by canonical name, checking aliases.

    Args:
        entry: A diary entry dict with section names as keys
        canonical_name: The canonical English section name (e.g. 'Expenses')

    Returns:
        The section dict if found, None otherwise
    """
    if canonical_name in entry:
        return entry[canonical_name]
    for alias in SECTION_ALIASES.get(canonical_name, []):
        if alias in entry:
            return entry[alias]
    return None


def find_section_name(entry: dict, canonical_name: str) -> str | None:
    """Find the actual section name used in entry for a canonical name.

    Args:
        entry: A diary entry dict with section names as keys
        canonical_name: The canonical English section name (e.g. 'Expenses')

    Returns:
        The actual section name used in the entry, or None if not found
    """
    if canonical_name in entry:
        return canonical_name
    for alias in SECTION_ALIASES.get(canonical_name, []):
        if alias in entry:
            return alias
    return None


# Supported currencies
SUPPORTED_CURRENCIES = (
    "EUR",
    "BGN",
    "NOK",
    "USD",
    "GBP",
    "SEK",
    "DKK",
    "PLN",
    "TRY",
    "CHF",
    "HRK",
    "RON",
    "RSD",
    "ALL",
    "MKD",
    "BAM",
)


@dataclass
class DateHeader:
    """Represents a date header in the diary (## Monday 2026-01-20 - Location)."""

    date: datetime
    weekday: str
    itinerary: str | None = None

    @classmethod
    def parse(cls, line: str) -> "DateHeader | None":
        """Parse a date header line.

        Returns DateHeader if line matches, None otherwise.

        Example lines:
            ## Monday 2026-01-20
            ## Monday 2026-01-20 - Oslo
            ## Monday 2026-01-20 - Oslo - Bergen
        """
        pattern = r"^##\s+(\w+)\s+(\d{4}-\d{2}-\d{2})(.*)$"
        match = re.match(pattern, line.strip())
        if not match:
            return None

        weekday, date_str, rest = match.groups()

        # Validate weekday
        if weekday not in VALID_WEEKDAYS:
            return None

        try:
            date = datetime.strptime(date_str, DATE_FORMAT)
        except ValueError:
            return None

        # Parse itinerary (everything after the date)
        itinerary = rest.strip() if rest.strip() else None

        return cls(date=date, weekday=weekday, itinerary=itinerary)

    def format(self, include_itinerary: bool = True) -> str:
        """Format as markdown header line."""
        date_str = self.date.strftime(DATE_FORMAT)
        line = f"## {self.weekday} {date_str}"
        if include_itinerary and self.itinerary:
            line += f" {self.itinerary}"
        return line

    def format_minimal(self) -> str:
        """Format without itinerary."""
        return self.format(include_itinerary=False)


@dataclass
class ExpenseLine:
    """Represents an expense line in the diary.

    Example: * EUR 15.72 - groceries - Lidl (milk, bread)
    """

    currency: str
    amount: float
    expense_type: str
    description: str
    reconciliation_marker: str | None = None

    # Pattern for parsing expense lines
    # Note: expense type can be multi-word like "harbour due", "taxi fare"
    _PATTERN = re.compile(
        r"^\*\s+(" + "|".join(SUPPORTED_CURRENCIES) + r")\s+"
        r"(-?\d+(?:\.\d+)?)\s+-\s+"
        r"([\w\s]+?)\s+-\s+"
        r"(.+)$"
    )

    # Pattern for reconciliation markers
    _RECONCILED_PATTERN = re.compile(r"\(reconciled:[^)]+\)")

    @classmethod
    def parse(cls, line: str) -> "ExpenseLine | None":
        """Parse an expense line.

        Returns ExpenseLine if line matches, None otherwise.
        """
        line = line.strip()
        match = cls._PATTERN.match(line)
        if not match:
            return None

        currency, amount_str, expense_type, description = match.groups()

        try:
            amount = float(amount_str)
        except ValueError:
            return None

        # Extract reconciliation marker if present
        reconciliation_marker = None
        marker_match = cls._RECONCILED_PATTERN.search(description)
        if marker_match:
            reconciliation_marker = marker_match.group(0)
            # Remove marker from description for clean parsing
            description = description[: marker_match.start()].strip()

        return cls(
            currency=currency,
            amount=amount,
            expense_type=expense_type.strip(),
            description=description.strip(),
            reconciliation_marker=reconciliation_marker,
        )

    def format(self, include_reconciliation: bool = True) -> str:
        """Format as markdown list item."""
        line = f"* {self.currency} {self.amount:.2f} - {self.expense_type} - {self.description}"
        if include_reconciliation and self.reconciliation_marker:
            line += f" {self.reconciliation_marker}"
        return line

    @property
    def is_reconciled(self) -> bool:
        """Check if this expense has been reconciled."""
        return self.reconciliation_marker is not None


# Names in crew movements that stand for the skipper, not a crew member
SKIPPER_NAMES = frozenset({"captain", "skipper", "kaptein", "kapteinen", "skipperen"})


@dataclass
class CrewMovement:
    """A structured line in the "Embarkments and disembarkments" section.

    Examples::

        * Embarked: Kari
        * Disembarked: Kari Nordmann - took the bus to town
        * Embarked and disembarked: Ola - day trip

    The day is the diary entry's.  One person per line: the name is everything
    between the colon and the first " - " (or " – "), or the end of the line;
    what follows the separator is a comment.  A name is its words
    capitalised, lower-case particles (``Ana de la Cruz``) excepted.  A line
    that cannot be read as one name — several people, prose without the
    separator, no name — gets :attr:`problem` set and no :attr:`name`.  Norwegian
    keywords: ``Påmønstret``, ``Avmønstret``, ``På- og avmønstret``.  Any
    other line in the section is free text, not a crew movement; one that
    looks like a mistyped movement line is caught by :meth:`near_miss`.
    """

    action: str  # "embark", "disembark" or "visit" (both on the same day)
    name: str | None
    comment: str | None = None
    problem: str | None = None

    KEYWORDS = {
        "Embarked": "embark",
        "Disembarked": "disembark",
        "Embarked and disembarked": "visit",
        "Påmønstret": "embark",
        "Avmønstret": "disembark",
        "På- og avmønstret": "visit",
    }
    MAX_NAME_WORDS = 5
    PARTICLES = frozenset("af al av bin da das de del della den der di dos du el ibn la le ten ter van von zu".split())
    _PATTERN = re.compile(
        r"^[*+-]\s+(" + "|".join(re.escape(k) for k in sorted(KEYWORDS, key=len, reverse=True)) + r"):\s*(\S.*)$"
    )
    # The keywords anywhere case, after any punctuation (``**Embarked:**``), with or without a list marker
    _NEAR_MISS = re.compile(
        r"^(?:[*+-]\s+)?[\W_]*(?:" + "|".join(re.escape(k) for k in sorted(KEYWORDS, key=len, reverse=True)) + r")\b",
        re.IGNORECASE,
    )
    _WORD = re.compile(r"[^\W\d_][\w'’.-]*$")
    _SEPARATOR = re.compile(r"(?:^|\s+)[-–]\s+")
    _SEVERAL = re.compile(r",|\s(?:and|og|&)\s", re.IGNORECASE)

    @classmethod
    def near_miss(cls, line: str) -> bool:
        """Whether ``line`` looks like a crew movement line but is not one (``* embarked: Kari``)."""
        line = line.strip()
        return cls._PATTERN.match(line) is None and cls._NEAR_MISS.match(line) is not None

    @classmethod
    def _name_problem(cls, name: str) -> str | None:
        """Why ``name`` (single-spaced) is not one person's name; None if it is."""
        if not name:
            return "no name"
        if cls._SEVERAL.search(name):
            return f"one person per line: {name!r}"
        words = name.split()
        capitalised = [bool(cls._WORD.match(w)) and w[0].isupper() for w in words]
        if not capitalised[0]:
            return f"no name in {name!r}"
        particles = all(c or w in cls.PARTICLES for w, c in zip(words, capitalised, strict=True))
        if not particles or not capitalised[-1] or len(words) > cls.MAX_NAME_WORDS:
            return f"{name!r} is not a name: put ' - ' between the name and the comment"
        return None

    @classmethod
    def parse(cls, line: str) -> "CrewMovement | None":
        """Parse a crew movement line; None if the line is not one."""
        match = cls._PATTERN.match(line.strip())
        if not match:
            return None
        keyword, text = match.groups()
        parts = cls._SEPARATOR.split(text, maxsplit=1)
        name = " ".join(parts[0].split())
        comment = parts[1].strip() or None if len(parts) > 1 else None
        problem = cls._name_problem(name)
        return cls(action=cls.KEYWORDS[keyword], name=None if problem else name, comment=comment, problem=problem)
