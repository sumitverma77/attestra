"""Parse numbers exactly as printed in Indian offer documents. No floats."""
import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

SCALES = {"UNITS": Decimal(1), "LAKH": Decimal(10) ** 5, "MILLION": Decimal(10) ** 6, "CRORE": Decimal(10) ** 7}
_NUMBER = re.compile(
    r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?", re.ASCII)


class NumberError(ValueError):
    pass


def parse_number(raw: str) -> Decimal:
    """Accepts 1234.5, 1,234.5, 12,34,567.8, -5, (5). A dash is ambiguous, so it is refused."""
    text = raw.strip().replace("₹", "").replace("−", "-").strip()
    if text in {"", "-", "–", "—"}:
        raise NumberError("A dash or blank is not a number. Enter 0 only if the source means zero.")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1].strip()
    elif text.startswith("-"):
        negative, text = True, text[1:].strip()
    if not _NUMBER.fullmatch(text):
        raise NumberError(f"'{raw}' is not a number in a recognised format.")
    value = Decimal(text.replace(",", ""))
    return -value if negative else value


def normalise(raw: str, scale: str) -> Decimal:
    if scale not in SCALES:
        raise NumberError(f"Unknown scale '{scale}'.")
    return parse_number(raw) * SCALES[scale]


def group_indian(text: str) -> str:
    sign, text = ("-", text[1:]) if text.startswith("-") else ("", text)
    whole, dot, frac = text.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while head:
            parts.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(parts + [tail])
    return sign + whole + dot + frac


def display(value: Decimal, unit: str) -> str:
    def q(v, places):
        return group_indian(format(v.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP), "f"))
    if unit == "INR":
        return f"₹{q(value / SCALES['CRORE'], 2)} cr"
    if unit == "INR_PER_SHARE":
        return f"₹{q(value, 2)}"
    if unit == "FRACTION":
        return f"{q(value * 100, 2)}%"
    if unit == "PERCENT":  # printed as a percentage, such as 17.00
        return f"{q(value, 2)}%"
    if unit == "X":
        return f"{q(value, 2)}x"
    return q(value, 0)


# Numbers written as words
NUMBER_WORDS = re.compile(
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|lakhs?|lacs?|crores?|millions?|billions?|"
    r"doubl(?:e|ed|ing)|tripl(?:e|ed|ing)|twice|thrice|half|halved|percent|per cent|two-thirds|one-third|quarter)\b", re.I)


def comparable(code: str, number, raw: str) -> str:
    """One form for the same value, however it was written, so that two places can be compared."""
    if number is not None:
        return format(Decimal(number).normalize(), "f")
    text = " ".join(raw.lower().split())
    for written in ("%B %d, %Y", "%d-%b-%Y", "%d %B %Y") if code.endswith("_DATE") else ():
        try:
            return datetime.strptime(text, written).date().isoformat()
        except ValueError:
            pass
    return re.sub(r"[^\w%+-]", "", text)


COMPANIES = {"RATING.AGENCY", "ISSUE.REGISTRAR"}  # fields that name one company


def company(raw: str) -> str:
    """A company's name without a closing Limited or Ltd. Private is kept: X Private Limited and X Limited can be two companies."""
    text = re.sub(r"\bpvt\b", "private", re.sub(r"[.,]", " ", raw.lower()))
    return re.sub(r"[^\w&+-]", "", re.sub(r"\s(?:limited|ltd)\s*$", "", text))
