"""Pure card-input validation. Card data is never persisted or logged."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_NON_DIGITS = re.compile(r"\D")


class CardValidationError(ValueError):
    """Raised when card input is malformed; message is safe to show to the user."""


@dataclass(frozen=True)
class CardInput:
    number: str
    exp_month: int
    exp_year: int
    cvv: str

    @property
    def last4(self) -> str:
        return self.number[-4:]

    @property
    def brand(self) -> str:
        return detect_brand(self.number)


def digits_only(value: str) -> str:
    return _NON_DIGITS.sub("", value or "")


def luhn_valid(number: str) -> bool:
    if not number.isdigit() or not 12 <= len(number) <= 19:
        return False
    total = 0
    for index, char in enumerate(reversed(number)):
        digit = int(char)
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def detect_brand(number: str) -> str:
    if number.startswith("4"):
        return "visa"
    if number[:2] in {"51", "52", "53", "54", "55"} or (
        number[:4].isdigit() and 2221 <= int(number[:4]) <= 2720
    ):
        return "mastercard"
    return "card"


def parse_expiry(raw: str) -> tuple[int, int]:
    """Accept ``MM/YY`` or ``MM/YYYY``; return (month, four-digit year)."""
    parts = [p for p in re.split(r"[/\s.-]+", (raw or "").strip()) if p]
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise CardValidationError("Термін дії у форматі ММ/РР")
    month, year = int(parts[0]), int(parts[1])
    if year < 100:
        year += 2000
    if not 1 <= month <= 12:
        raise CardValidationError("Невірний місяць у терміні дії")
    return month, year


def parse_card(number: str, expiry: str, cvv: str, today: date | None = None) -> CardInput:
    today = today or date.today()
    clean_number = digits_only(number)
    if not luhn_valid(clean_number):
        raise CardValidationError("Невірний номер картки")
    month, year = parse_expiry(expiry)
    if (year, month) < (today.year, today.month):
        raise CardValidationError("Термін дії картки минув")
    clean_cvv = digits_only(cvv)
    if len(clean_cvv) not in (3, 4) or clean_cvv != (cvv or "").strip():
        raise CardValidationError("CVV — 3 або 4 цифри")
    return CardInput(number=clean_number, exp_month=month, exp_year=year, cvv=clean_cvv)
