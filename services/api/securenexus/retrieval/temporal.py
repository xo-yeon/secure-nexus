"""Read which point in time a question asks about, and whether evidence covers it.

Evidence declares validity in its own text: `적용 기간: <start> ~ <end|현재>`, or a
status marking it as planned or not yet live. Text that declares neither is
never judged, so ordinary documents rank exactly as before.
"""
import re
from collections.abc import Callable
from datetime import date

NOW = date.max  # Only an open-ended period covers it, whatever the server clock says.

_ASKED_DATE = re.compile(
    r"(?:(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일|(\d{4})-(\d{2})-(\d{2}))\s*(?:당시|기준|시점)"
)
_CURRENT = re.compile(r"지금|현재|현행")
# A question about a change or a plan needs the old and future values too.
_NOT_ONLY_CURRENT = re.compile(r"언제|바뀌|바뀐|바꾼|바꿨|늘어|늘린|줄어|줄인|이전|과거|당시|예정|다음\s*(?:패치|업데이트|버전)")

_PERIOD = re.compile(r"적용 기간: (\d{4}-\d{2}-\d{2}) ~ (\d{4}-\d{2}-\d{2}|현재)")
_NOT_LIVE = re.compile(r"라이브 미적용|상태:? (?:예정|개발)")

_AMOUNT = r"(\d+(?:[,.]\d+)*)\s*(px|%|개|칸|틱|초|분|명|회|자|일)?"
_TRANSITION = re.compile(_AMOUNT + r"\s*에서\s*" + _AMOUNT)


def asked_day(query: str, today: date) -> date | None:
    """The day whose value the question wants: a past date, NOW, or None if unstated."""
    if match := _ASKED_DATE.search(query):
        year, month, day, iso_year, iso_month, iso_day = match.groups()
        try:
            if iso_year:
                return date(int(iso_year), int(iso_month), int(iso_day))
            asked = date(int(year or today.year), int(month), int(day))
            return asked if year or asked <= today else asked.replace(year=today.year - 1)
        except ValueError:
            return None
    if _CURRENT.search(query) and not _NOT_ONLY_CURRENT.search(query):
        return NOW
    return None


def fits(evidence: str, day: date) -> bool | None:
    """Whether the evidence was in effect on that day; None if it does not say."""
    periods = _PERIOD.findall(evidence)
    if periods:
        return any(
            date.fromisoformat(start) <= day and (end == "현재" or day <= date.fromisoformat(end))
            for start, end in periods
        )
    return False if _NOT_LIVE.search(evidence) else None


def transition(query: str) -> Callable[[str], bool] | None:
    """For "from A to B" questions, a test for evidence that states both amounts."""
    if not (match := _TRANSITION.search(query)):
        return None
    before, before_unit, after, after_unit = match.groups()
    patterns = [
        re.compile(rf"(?<![\d,.]){re.escape(number)}" + (rf"\s*{re.escape(unit)}" if unit else r"(?![,.]?\d)"))
        for number, unit in ((before, before_unit), (after, after_unit))
    ]
    return lambda evidence: all(pattern.search(evidence) for pattern in patterns)
