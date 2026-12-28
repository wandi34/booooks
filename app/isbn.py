"""ISBN validation. ISBNs are stored as 13 digits without hyphens."""

import re


def _check_digit_13(first_12: str) -> str:
    total = sum(int(digit) * (3 if i % 2 else 1) for i, digit in enumerate(first_12))
    return str(-total % 10)


def to_isbn13(text: str) -> str | None:
    """Return the ISBN-13 for a valid ISBN-10 or ISBN-13, otherwise None."""
    # Drops spaces and every kind of hyphen or dash.
    isbn = re.sub(r"\W", "", text).upper()
    if re.fullmatch(r"97[89][0-9]{10}", isbn):
        return isbn if _check_digit_13(isbn[:12]) == isbn[12] else None
    if re.fullmatch(r"[0-9]{9}[0-9X]", isbn):
        digits = [10 if char == "X" else int(char) for char in isbn]
        if sum(digit * (10 - i) for i, digit in enumerate(digits)) % 11:
            return None
        return "978" + isbn[:9] + _check_digit_13("978" + isbn[:9])
    return None
