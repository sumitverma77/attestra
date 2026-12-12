"""A fictional company with round numbers. Nothing here describes a real issuer."""
from . import ledger
from .fields import FIELDS, PROPOSAL

LATEST_FY = 2026
SOURCE = "SAMPLE DATA, not a real document"
_YEARLY = {  # ₹ crore, latest year first
    "FIN.REV_OPS": (500, 400, 320), "FIN.OTHER_INCOME": (10, 8, 5), "FIN.PBT": (80, 60, 40),
    "FIN.FIN_COST": (10, 12, 12), "FIN.DA": (20, 18, 15), "FIN.PAT": (60, 45, 30),
    "FIN.TOTAL_EQUITY": (300, 240, 195), "FIN.BORROWINGS": (90, 100, 110), "FIN.CASH": (30, 25, 20),
}
_SINGLE = {
    "PRICE.LOWER": ("475", "UNITS"), "PRICE.UPPER": ("500", "UNITS"), "ISSUE.LOT_SIZE": ("30", "UNITS"),
    "ISSUE.FRESH_AMOUNT": ("200", "CRORE"), "CAP.PRE_ISSUE_SHARES": ("5,00,00,000", "UNITS"),
    "CAP.PROMOTER_POST_SHARES": ("3,50,00,000", "UNITS"), "RATING.GRADE": ("BBB+", "UNITS"),
    "RATING.OUTLOOK": ("STABLE", "UNITS"), "ISSUER.INDUSTRY": ("Sample industry", "UNITS"),
    "ISSUER.GROUP": ("Sample group", "UNITS"), "BANK.EXISTING_SHARES": ("0", "UNITS"),
    "CME.INDUSTRY_EXPOSURE": ("25", "CRORE"), "CME.GROUP_EXPOSURE": ("10", "CRORE"),
    "CME.ISSUER_EXPOSURE": ("0", "CRORE"), "CME.ANNUAL_UTILISED": ("100", "CRORE"),
    "CME.TOTAL_EXPOSURE": ("300", "CRORE"),
}
PENDING = ("FIN.PAT", f"FY{LATEST_FY}")  # left unverified so its effect on the checks can be seen


def load(s, actor, pending=True, proposal=None):
    a = ledger.create_appraisal(s, "Sample Optics Limited (fictional)", LATEST_FY, actor, is_sample=True)
    rows = [(c, f"FY{LATEST_FY - i}", str(x), "CRORE") for c, xs in _YEARLY.items() for i, x in enumerate(xs)]
    rows += [(c, "-", raw, scale) for c, (raw, scale) in _SINGLE.items()]
    for code, period, raw, scale in rows:
        v = ledger.propose(s, a, actor, code, period, raw, scale, source=SOURCE, page=1,
                           row_label=FIELDS[code].label, column_header="" if period == "-" else period)
        if not (pending and (code, period) == PENDING):
            ledger.decide(s, a, actor, v.id, True)
    if proposal:
        v = ledger.propose(s, a, actor, PROPOSAL, "-", proposal, "CRORE", reason="Sample proposal")
        ledger.decide(s, a, actor, v.id, True)
    return a
