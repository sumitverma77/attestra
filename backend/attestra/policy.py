"""Policy rules as pure functions of eligible facts and calculation results.

There is deliberately no way to set a status by hand: people can only change the inputs.
"""
import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .calc import CASES, Value
from .fields import PROPOSAL, RATING_SCALE, describe, years
from .numbers import display

PACK = json.loads((Path(__file__).parent / "policy_pack.json").read_text(encoding="utf-8"))
PRIORITY = ["BLOCKED", "FAIL", "CONDITIONAL", "MANUAL_REVIEW", "PASS", "NOT_APPLICABLE"]
MISSING = Value(reason="MISSING")


@dataclass
class Check:
    rule_id: str
    status: str
    actual: str = ""
    threshold: str = ""
    headroom: str = ""
    trace: str = ""
    blocking: list[str] = field(default_factory=list)
    used: float | None = None  # share of an upper limit taken up, for limits only


def _why(code, period, v):
    return describe(code, period, v.reason)


def _share(amount, limit):
    return float(amount / limit) if limit else None


def _by_case(rule_id, code, results, test, threshold, unit, sign):
    """Evaluate at both ends of the price band."""
    actual, outcomes, blocking, room = [], [], [], []
    for case in CASES:
        r = results[(code, "-", case)]
        if r.status != "OK":
            blocking.append(f"{case.lower()} band: {r.detail}")
            continue
        outcomes.append(test(r.value))
        actual.append(f"{display(r.value, unit)} at {case.lower()} band")
        room.append(sign * (r.value - threshold))
    c = Check(rule_id, "", "; ".join(actual), blocking=blocking)
    c.headroom = display(min(room), unit) if room and not blocking else ""
    if sign < 0 and room and not blocking:
        c.used = _share(threshold - min(room), threshold)
    c.status = ("BLOCKED" if blocking else "PASS" if all(outcomes) else "FAIL" if not any(outcomes) else "CONDITIONAL")
    c.trace = {"BLOCKED": "Inputs are not settled.", "PASS": "Meets the threshold across the price band.",
               "FAIL": "Breaches the threshold across the price band.",
               "CONDITIONAL": "The result depends on the final price."}[c.status]
    return c


def _rating(values, rule):
    grade, outlook = values.get(("RATING.GRADE", "-"), MISSING), values.get(("RATING.OUTLOOK", "-"), MISSING)
    c = Check("R1", "", " ".join(v.text for v in (grade, outlook) if v.ok))
    low = grade.ok and RATING_SCALE.index(grade.text) > RATING_SCALE.index(rule["grade"])
    c.blocking = [_why(n, "-", v) for n, v in (("RATING.GRADE", grade), ("RATING.OUTLOOK", outlook)) if not v.ok]
    if low or (outlook.ok and outlook.text == "NEGATIVE"):
        c.status, c.trace = "FAIL", "Rating is below the floor." if low else "Outlook is negative."
    elif any(v.reason not in (None, "MISSING", "NOT_APPLICABLE") for v in (grade, outlook)):
        c.status, c.trace = "BLOCKED", "Rating is not verified."
    elif c.blocking:
        c.status, c.trace = "MANUAL_REVIEW", "No rating to test. How the policy treats unrated issuers needs confirming."
    elif outlook.text == "POSITIVE":
        c.status, c.trace = "MANUAL_REVIEW", "Outlook is positive. The policy wording says stable, so a person must decide."
    else:
        c.status, c.trace = "PASS", "Rating and outlook meet the floor."
    return c


def _profitability(values, latest_fy):
    c, loss = Check("R3", ""), []
    parts = []
    for p in years(latest_fy):
        v = values.get(("FIN.PAT", p), MISSING)
        if not v.ok:
            c.blocking.append(_why("FIN.PAT", p, v))
            continue
        parts.append(f"{p} {display(v.number, 'INR')}")
        if v.number <= 0:
            loss.append(p)
    c.actual = "; ".join(parts)
    if loss:  # certain, whatever the unsettled years turn out to be
        c.status, c.trace = "FAIL", f"No profit in {', '.join(loss)}."
    elif c.blocking:
        c.status, c.trace = "BLOCKED", "Not every year is settled."
    else:
        c.status, c.trace = "PASS", "Profit above zero in all three years."
    return c


def _exposure(rule_id, values, codes, limit):
    """Each existing exposure plus the proposed amount must stay within the limit."""
    amount = values.get((PROPOSAL, "-"), MISSING)
    c = Check(rule_id, "")
    if not amount.ok:
        c.blocking.append(_why(PROPOSAL, "-", amount))
    if limit is None:
        c.blocking.append("Limit amount not configured: needs the Investment Policy extract")
    totals, parts = [], []
    for code in codes:
        v = values.get((code, "-"), MISSING)
        if not v.ok:
            c.blocking.append(_why(code, "-", v))
        # exposures cannot be negative, so the known part is a minimum
        total = (v.number if v.ok else Decimal(0)) + (amount.number if amount.ok else Decimal(0))
        totals.append(total)
        if v.ok and amount.ok:
            parts.append(f"{code.split('.')[1].split('_')[0].lower()} {display(total, 'INR')}")
    c.actual = "; ".join(parts)
    if limit is not None and max(totals) > limit:
        c.status, c.trace = "FAIL", "Existing exposure plus the proposed amount exceeds the limit."
    elif c.blocking:
        c.status, c.trace = "BLOCKED", "Inputs are not settled."
    else:
        c.status, c.trace = "PASS", "Existing exposure plus the proposed amount is within the limit."
    if limit is not None and not c.blocking:
        c.headroom, c.used = display(limit - max(totals), "INR"), _share(max(totals), limit)
    return c


def evaluate(values, results, latest_fy, pack=PACK) -> list[Check]:
    rules = pack["rules"]
    limit = {k: Decimal(r["threshold"]) if r.get("threshold") else None for k, r in rules.items()}
    checks = [
        _rating(values, rules["R1"]),
        _by_case("R2", "POST_ISSUE_MCAP", results, lambda v: v >= limit["R2"], limit["R2"], "INR", 1),
        _profitability(values, latest_fy),
        _by_case("R4", "FREE_FLOAT", results, lambda v: v >= limit["R4"], limit["R4"], "FRACTION", 1),
        _by_case("R5", "BANK_HOLDING", results, lambda v: v < limit["R5"], limit["R5"], "FRACTION", -1),
    ]
    r6 = _exposure("R6", values, ["CME.INDUSTRY_EXPOSURE", "CME.GROUP_EXPOSURE"], limit["R6"])
    unmapped = [c for c in ("ISSUER.INDUSTRY", "ISSUER.GROUP") if not values.get((c, "-"), MISSING).ok]
    if r6.status == "PASS" and unmapped:
        r6.status, r6.trace = "MANUAL_REVIEW", "Industry and group classification must be confirmed by a person."
    checks.append(r6)
    prices = [(c, values.get((f"PRICE.{c}", "-"), MISSING)) for c in CASES]
    checks.append(Check("R7", "NOT_APPLICABLE", "; ".join(
        f"trigger {display(v.number * (1 - limit['R7']), 'INR_PER_SHARE')} at {c.lower()} band" for c, v in prices if v.ok),
        trace="Monitoring rule. It applies after allotment."))
    for rule_id, code in (("L1", "CME.ISSUER_EXPOSURE"), ("L2", "CME.ANNUAL_UTILISED"), ("L3", "CME.TOTAL_EXPOSURE")):
        checks.append(_exposure(rule_id, values, [code], limit[rule_id]))
    for c in checks:
        c.threshold = rules[c.rule_id]["title"]
    return checks


def headline(checks, pack=PACK) -> dict:
    """The worst status leads, but every certain failure is always listed."""
    by = {s: [c.rule_id for c in checks if c.status == s] for s in PRIORITY}
    worst = next((s for s in PRIORITY if by[s]), "BLOCKED")
    withheld = []
    if by["BLOCKED"]:
        withheld.append(f"{len(by['BLOCKED'])} checks have unsettled inputs")
    if not pack["confirmed"]:
        withheld.append("the rule pack is not confirmed against the Investment Policy extract")
    return {"headline": worst, "by_status": by, "withheld": withheld}
