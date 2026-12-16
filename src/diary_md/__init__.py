"""diary-md: Tools for managing markdown-based diary entries."""

from diary_md.exceptions import DiaryParseError
from diary_md.exchange import EXCHANGE_RATES_TO_EUR, get_exchange_rate
from diary_md.models import CrewMovement, DateHeader, ExpenseLine
from diary_md.parser import (
    find_or_create_date_section,
    find_section_end,
    find_section_in_date,
    markdown_to_dict,
)

__version__ = "0.1.0"

__all__ = [
    "DiaryParseError",
    "DateHeader",
    "CrewMovement",
    "ExpenseLine",
    "get_exchange_rate",
    "EXCHANGE_RATES_TO_EUR",
    "markdown_to_dict",
    "find_or_create_date_section",
    "find_section_in_date",
    "find_section_end",
]
