"""Policy rules as pure functions of eligible facts and calculation results.

There is deliberately no way to set a status by hand: people can only change the inputs.
"""
import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .calc import CASES, Value
from .fields import CONFLICT_FREE, PROPOSAL, RATING_SCALE, SUBSCRIPTION, TECH_LED, describe, years
from .numbers import display

PACK = json.loads((Path(__file__).parents[1] / "data" / "policy_pack.json").read_text(encoding="utf-8"))
PRIORITY = ["BLOCKED", "FAIL", "CONDITIONAL", "MANUAL_REVIEW", "PASS", "NOT_APPLICABLE"]
MISSING = Value(reason="MISSING")
FRACTIONS = ("R4", "R5", "R7", "L1", "L2", "L3", "L4")
YEARS = ("R3", "R8", "R10")
# A limit is a share of one of the bank's own figures, tested on what it already holds plus the new application
LIMITS = {"L1": ("CME.ISSUER_EXPOSURE", "BANK.NET_WORTH"), "L2": ("CME.ANNUAL_UTILISED", "BANK.NET_WORTH"),
          "L3": ("CME.TOTAL_EXPOSURE", "BANK.CAPITAL_RESERVES"), "L4": ("CME.ALL_FORMS", "BANK.NET_WORTH")}
CONCENTRATION = ("CME.INDUSTRY_EXPOSURE", "CME.GROUP_EXPOSURE")
CONDITIONS = {"R8": "COND.TRACK_RECORD", "R9": "COND.NO_LEGAL", "R10": "COND.NO_DEFAULT", "R11": "COND.LISTING",
              "R12": CONFLICT_FREE}
NOT_SET = "Limit not configured: needs the Investment Policy extract"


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


def since_year_end(values) -> str:
    """The result after the last full year, which a rule on full years would not show."""
    pat, covers = values.get(("INTERIM.PAT", "-"), MISSING), values.get(("INTERIM.PERIOD", "-"), MISSING)
    if not pat.ok:
        return ""
    return f"{display(pat.number, 'INR')}{', a loss' if pat.number < 0 else ''} ({covers.text if covers.ok else 'period not recorded'})"


def _profitability(values, latest_fy, count):
    c, loss = Check("R3", ""), []
    parts = []
    for p in years(latest_fy)[:count]:
        v = values.get(("FIN.PAT", p), MISSING)
        if not v.ok:
            c.blocking.append(_why("FIN.PAT", p, v))
            continue
        parts.append(f"{p} {display(v.number, 'INR')}")
        if v.number <= 0:
            loss.append(p)
    c.actual = "; ".join(parts)
    if later := since_year_end(values):
        c.actual += f"; since then {later}"
    if loss:  # certain, whatever the unsettled years turn out to be
        c.status, c.trace = "FAIL", f"No profit in {', '.join(loss)}."
    elif c.blocking:
        c.status, c.trace = "BLOCKED", "Not every year is settled."
    else:
        c.status, c.trace = "PASS", f"Profit above zero in each of the last {count} years."
        pat = values.get(("INTERIM.PAT", "-"), MISSING)
        c.trace += (" The rule tests full years only, and the company made a loss since then." if pat.ok and pat.number < 0
                    else "" if pat.ok else " Results since the last full year are not recorded.")
    return c


def _exposure(rule_id, values, codes, limit, amount, unset=NOT_SET):
    """Each existing exposure plus the new amount must stay within the limit."""
    c = Check(rule_id, "")
    if not amount.ok:
        c.blocking.append(_why(PROPOSAL, "-", amount))
    if limit is None:
        c.blocking.append(unset)
    totals, parts = [], []
    for code in codes:
        v = values.get((code, "-"), MISSING)
        if not v.ok:
            c.blocking.append(_why(code, "-", v))
        # exposures cannot be negative, so the known part is a minimum
        total = (v.number if v.ok else Decimal(0)) + (amount.number if amount.ok else Decimal(0))
        totals.append(total)
        if v.ok and amount.ok:
            parts.append(display(total, "INR") if len(codes) == 1
                         else f"{code.split('.')[1].split('_')[0].lower()} {display(total, 'INR')}")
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


def _on_allotment(full, expected, values, needed) -> Check:
    """The policy tests what the bank is allotted. That is certain only if the full application would pass too."""
    times = values.get((SUBSCRIPTION, "-"), MISSING)
    if full.status in {"PASS", "BLOCKED"}:
        full.trace += " Holds even if the bank is allotted everything it applies for." if full.status == "PASS" else ""
        return full
    if not times.ok:
        full.status, full.trace = "BLOCKED", "Breaches if fully allotted, so the expected subscription decides it."
        full.blocking.append(_why(SUBSCRIPTION, "-", times))
        return full
    if expected.status == "PASS":
        expected.status = "CONDITIONAL"
        expected.trace = (f"Meets the limit only because {display(times.number, 'X')} subscription is expected. "
                          f"It breaches if the category is subscribed less than about {display(needed, 'X')}.")
    elif expected.status == "FAIL":
        expected.trace = (f"Breaches the limit even at the expected {display(times.number, 'X')} subscription."
                          + (f" It would take about {display(needed, 'X')} to stay within it." if needed else ""))
    return expected


def _holding(values, results, limit):
    test = lambda v: v < limit
    full, expected = (_by_case("R5", code, results, test, limit, "FRACTION", -1) for code in ("FULL_HOLDING", "BANK_HOLDING"))
    amount, held, needed = values.get((PROPOSAL, "-"), MISSING), values.get(("BANK.EXISTING_SHARES", "-"), MISSING), []
    if full.status in {"FAIL", "CONDITIONAL"}:
        for case in CASES:
            room = limit * results[("POST_ISSUE_SHARES", "-", case)].value - held.number
            needed.append(amount.number / (room * values[(f"PRICE.{case}", "-")].number) if room > 0 else None)
        if None in needed:  # the shares already held reach the limit
            return full
    return _on_allotment(full, expected, values, max(needed, default=None))


def _concentration(values, limit):
    amount, times = values.get((PROPOSAL, "-"), MISSING), values.get((SUBSCRIPTION, "-"), MISSING)
    full = _exposure("R6", values, CONCENTRATION, limit, amount)
    held = [values.get((c, "-"), MISSING) for c in CONCENTRATION]
    room = limit - max((v.number for v in held if v.ok), default=Decimal(0))
    if not amount.ok or room <= 0:  # nothing to assume: what is already held decides it
        return full
    if not times.ok:
        return _on_allotment(full, full, values, None)
    expected = _exposure("R6", values, CONCENTRATION, limit, Value(amount.number / times.number))
    return _on_allotment(full, expected, values, amount.number / room)


def _condition(rule_id, code, values, years_asked):
    """A condition that only a person can confirm. The app never answers it."""
    v = values.get((code, "-"), MISSING)
    c = Check(rule_id, "", v.text if v.ok else "")
    asked = f" The policy asks for {years_asked} years." if years_asked else ""
    if v.ok:
        c.status, c.trace = ("PASS" if v.text == "YES" else "FAIL"), f"Answered by a person, with the source on record.{asked}"
    elif v.reason in {"MISSING", "NOT_APPLICABLE"}:
        c.status, c.trace = "MANUAL_REVIEW", f"Nobody has answered this yet.{asked}"
    else:
        c.status, c.trace, c.blocking = "BLOCKED", "The answer is not verified.", [_why(code, "-", v)]
    return c


def segment(values) -> str | None:
    v = values.get(("ISSUE.SEGMENT", "-"), MISSING)
    return next((s for s in ("SME", "MAINBOARD") if v.ok and s in v.text.upper().replace(" ", "")), None)


def threshold(rule: dict, sme: bool) -> Decimal | None:
    own = rule.get("sme")
    text = own if sme and own not in (None, "SAME", "NO") else rule.get("threshold")
    return Decimal(text) if text else None


def limit_of(rule_id, values, rule, sme) -> Decimal | None:
    """The limit in rupees. Versions written before limits became shares hold an amount."""
    t, base = threshold(rule, sme), values.get((LIMITS[rule_id][1], "-"), MISSING)
    return t if t is None or t >= 1 else t * base.number if base.ok else None


def _limit(rule_id, values, rule, sme):
    code, base = LIMITS[rule_id]
    bank = values.get((base, "-"), MISSING)
    unset = NOT_SET if bank.ok or threshold(rule, sme) is None else _why(base, "-", bank)
    return _exposure(rule_id, values, [code], limit_of(rule_id, values, rule, sme), values.get((PROPOSAL, "-"), MISSING), unset)


def _amount(rule_id, t) -> str:
    return f"{t} years" if rule_id in YEARS else display(t, "FRACTION" if rule_id in FRACTIONS else "INR")


def evaluate(values, results, latest_fy, pack=PACK) -> list[Check]:
    rules, where = pack["rules"], segment(values)
    sme = where == "SME"
    limit = {k: threshold(r, sme) for k, r in rules.items()}
    tech = values.get((TECH_LED, "-"), MISSING)
    profit_years = int(limit["R3"] or 3)
    if not sme and tech.ok and tech.text == "YES" and rules["R3"].get("tech"):
        profit_years = int(Decimal(rules["R3"]["tech"]))
    checks = [
        _rating(values, rules["R1"]),
        _by_case("R2", "POST_ISSUE_MCAP", results, lambda v: v >= limit["R2"], limit["R2"], "INR", 1),
        _profitability(values, latest_fy, profit_years),
        _by_case("R4", "FREE_FLOAT", results, lambda v: v >= limit["R4"], limit["R4"], "FRACTION", 1),
        _holding(values, results, limit["R5"]),
    ]
    r6 = _concentration(values, limit["R6"])
    unmapped = [c for c in ("ISSUER.INDUSTRY", "ISSUER.GROUP") if not values.get((c, "-"), MISSING).ok]
    if r6.status in {"PASS", "CONDITIONAL"} and unmapped:
        r6.status, r6.trace = "MANUAL_REVIEW", f"Industry and group classification must be confirmed by a person. {r6.trace}"
    checks.append(r6)
    prices = [(c, values.get((f"PRICE.{c}", "-"), MISSING)) for c in CASES]
    checks.append(Check("R7", "NOT_APPLICABLE", "; ".join(
        f"trigger {display(v.number * (1 - limit['R7']), 'INR_PER_SHARE')} at {c.lower()} band" for c, v in prices if v.ok),
        trace="Monitoring rule. It applies after allotment."))
    checks += [_condition(k, code, values, limit[k]) for k, code in CONDITIONS.items() if k in rules]
    checks += [_limit(k, values, rules[k], sme) for k in LIMITS if k in rules]
    for i, c in enumerate(checks):
        rule, own = rules[c.rule_id], rules[c.rule_id].get("sme")
        if where is None and own != "SAME" and c.status != "NOT_APPLICABLE":
            c.status, c.trace = "BLOCKED", "Which rules apply depends on the listing segment."
            c.blocking.append(_why("ISSUE.SEGMENT", "-", values.get(("ISSUE.SEGMENT", "-"), MISSING)))
        elif sme and own == "NO":
            c = checks[i] = Check(c.rule_id, "NOT_APPLICABLE", c.actual, trace="The policy does not apply this rule to SME issues.")
        elif sme and own is None:
            c = checks[i] = Check(c.rule_id, "BLOCKED", c.actual, trace="The policy version does not say how this rule treats SME issues.",
                                  blocking=["SME rule not configured: needs the Investment Policy extract"])
        c.threshold = rule["title"]
        if sme and own not in (None, "SAME", "NO"):
            c.threshold += f" (SME: {_amount(c.rule_id, limit[c.rule_id])})"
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
