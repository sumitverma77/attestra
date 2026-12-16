"""Compare Attestra's figures with a working the bank has already validated.

The file is read for this comparison only and is not kept. Each difference is shown for a person to review; nothing here
changes a fact or a calculation.
"""
import hashlib
import re
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import load_workbook

from ..core.calc import BY_CODE
from ..core.fields import FIELDS
from ..core.numbers import display
from ..store import ledger
from ..store.ledger import LedgerError

# What to look for: Attestra's value, and the row labels a bank working may use for it
ITEMS = [
    ("Issue size at the upper band", ("calc", "ISSUE_SIZE", "-", "UPPER"), r"issue size( \(in crs?\))?( @ ?upper ?band| at the upper band)?"),
    ("Issue size at the lower band", ("calc", "ISSUE_SIZE", "-", "LOWER"), r"(issue )?size( at the)? \(?lower (price|band)\)?( in crs?)?"),
    ("Fresh issue amount", ("fact", "ISSUE.FRESH_AMOUNT", "-"), r"fresh issue( amount)?( \(in crs?\))?"),
    ("Lower band", ("fact", "PRICE.LOWER", "-"), r"(price band: )?lower (price )?band"),
    ("Upper band", ("fact", "PRICE.UPPER", "-"), r"(price band: )?upper (price )?band"),
    ("Earnings per share", ("calc", "EPS_POST", "-", "UPPER"), r"eps\b.*"),
    ("P/E at the upper band", ("calc", "PE_POST", "-", "UPPER"), r"p/?e (ratio )?at (the )?upper band"),
    ("P/E at the lower band", ("calc", "PE_POST", "-", "LOWER"), r"p/?e (ratio )?at (the )?lower band"),
    ("Face value", ("fact", "ISSUE.FACE_VALUE", "-"), r"face value( per share)?"),
    ("Lot size", ("fact", "ISSUE.LOT_SIZE", "-"), r"lot size"),
    ("Grey market premium", ("fact", "MARKET.GMP", "-"), r"grey market premium.*"),
    ("Pre-issue equity shares", ("fact", "CAP.PRE_ISSUE_SHARES", "-"), r"pre[- ]issue equity shares"),
    ("Post-issue equity shares", ("calc", "POST_ISSUE_SHARES", "-", "UPPER"), r"post[- ]issue equity shares"),
    ("Post-issue market cap at the upper band", ("calc", "POST_ISSUE_MCAP", "-", "UPPER"), r"post[- ]issue market cap.*"),
    ("Application amount", ("fact", "PROP.APPLICATION_AMOUNT", "-"), r"application amount"),
    ("Shares applied for at the upper band", ("calc", "PROPOSED_SHARES", "-", "UPPER"), r"shares applied for.*"),
]
CRORE = re.compile(r"\b(crs?|crores?)\b")
MAX_BYTES = 10 * 1024 * 1024


def _label(text) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().strip(":").strip().lower()


def _number(x):
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        return Decimal(str(x))
    try:
        return Decimal(str(x).replace(",", "").replace("₹", "").strip())
    except InvalidOperation:
        return None


def read(data: bytes) -> list[dict]:
    """Every labelled number in the bank's working that matches an item, with where it was found."""
    if len(data) > MAX_BYTES:
        raise LedgerError("The working can be up to 10 MB.")
    try:
        wb = load_workbook(BytesIO(data), data_only=True, read_only=True)
    except Exception as e:  # not an Excel file, or damaged
        raise LedgerError("This file could not be read. Upload the validated working as an .xlsx file.") from e
    found = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            cells = [c for c in row if getattr(c, "value", None) is not None]
            for i, c in enumerate(cells):
                if not isinstance(c.value, str):
                    continue
                label = _label(c.value)
                for name, key, pattern in ITEMS:
                    if not re.fullmatch(pattern, label):
                        continue
                    value = next((v for v in (_number(x.value) for x in cells[i + 1:i + 4]) if v is not None), None)
                    if value is None:
                        continue
                    scale = 1
                    if key[0] == "fact" and FIELDS[key[1]].unit == "INR" or key[0] == "calc" and BY_CODE[key[1]].unit == "INR":
                        scale = 10_000_000 if CRORE.search(label) else 1
                    # a figure agrees if it is the same to the precision the bank typed it
                    places = max(-value.normalize().as_tuple().exponent, 0)
                    found.append({"item": name, "key": key, "value": value * scale,
                                  "tolerance": Decimal(5) / Decimal(10) ** (places + 1) * scale, "label": str(c.value).strip(),
                                  "place": f"{ws.title}!{c.coordinate}"})
                    break
    return found


def _ours(case, key):
    if key[0] == "fact":
        v = case.values.get(key[1:])
        return (v.number, FIELDS[key[1]].unit) if v and v.ok and v.number is not None else (None, FIELDS[key[1]].unit)
    r = case.results.get(key[1:])
    return (r.value, BY_CODE[key[1]].unit) if r and r.status == "OK" else (None, BY_CODE[key[1]].unit)


def compare(s, case, actor, filename: str, data: bytes) -> dict:
    """The bank's figure next to Attestra's for each item, for review. Records that the comparison was made."""
    theirs = {}
    for f in read(data):
        theirs.setdefault(f["item"], f)  # the first place an item appears is the one compared
    rows = []
    for name, key, _ in ITEMS:
        ours, unit = _ours(case, key)
        t = theirs.get(name)
        if t is None and ours is None:
            continue
        row = {"item": name, "attestra": display(ours, unit) if ours is not None else "Not available",
               "bank": display(t["value"], unit) if t else "Not found in the file", "where": t["place"] if t else "",
               "label": t["label"] if t else ""}
        if t is None or ours is None:
            row["status"], row["difference"] = "ONE_SIDE", ""
        else:
            diff = t["value"] - ours
            close = abs(diff) <= max(t["tolerance"], abs(ours) * Decimal("1e-9"))
            row["status"], row["difference"] = ("MATCH" if close else "DIFFERS"), display(diff, unit)
        rows.append(row)
    summary = {k: sum(r["status"] == k for r in rows) for k in ("MATCH", "DIFFERS", "ONE_SIDE")}
    ledger.record(s, case.a.id, actor, "WORKING_COMPARED", filename=filename[:200],
                  sha256=hashlib.sha256(data).hexdigest(), **{k.lower(): v for k, v in summary.items()})
    return {"filename": filename, "rows": rows, "summary": summary}
