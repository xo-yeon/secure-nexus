from __future__ import annotations

import re

_RRN_RE = re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)")
_PHONE_RE = re.compile(r"(?<!\d)01[016789]-?\d{3,4}-?\d{4}(?!\d)")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[- ]?){3}\d{4}(?!\d)")


def _luhn_valid(digits: str) -> bool:
    if len(digits) != 16 or not digits.isdigit():
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        d = int(ch)
        if idx % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def scan_pii(text: str) -> dict[str, int]:
    """Scan text for regex-based PII patterns and return counts by type (never raw values)."""
    counts: dict[str, int] = {}

    rrn_count = len(_RRN_RE.findall(text))
    if rrn_count:
        counts["rrn"] = rrn_count

    phone_count = len(_PHONE_RE.findall(text))
    if phone_count:
        counts["phone"] = phone_count

    email_count = len(_EMAIL_RE.findall(text))
    if email_count:
        counts["email"] = email_count

    card_count = sum(
        1
        for m in _CARD_RE.finditer(text)
        if _luhn_valid(re.sub(r"[- ]", "", m.group(0)))
    )
    if card_count:
        counts["card"] = card_count

    return counts
