"""What-if calculations on a copy of the appraisal's values. Nothing here writes to the database."""
from decimal import Decimal

from ..core import calc, policy
from ..core.calc import Value
from ..core.fields import PROPOSAL, SUBSCRIPTION
from ..core.numbers import display, normalise, parse_number
from ..store.ledger import LedgerError

LABEL = "HYPOTHETICAL SCENARIO – NOT A RECOMMENDATION"
_EXPOSURES = {"R6": policy.CONCENTRATION} | {k: (code,) for k, (code, _) in policy.LIMITS.items()}


def run(case, amount_crore: str, price: str, subscription: str) -> dict:
    amount, at, times = normalise(amount_crore, "CRORE"), parse_number(price), parse_number(subscription)
    low, high = (case.values.get((f"PRICE.{c}", "-"), policy.MISSING) for c in calc.CASES)
    if not (low.ok and high.ok):
        raise LedgerError("Verify the price band first.")
    if not low.number <= at <= high.number:
        raise LedgerError(f"Choose a price within the band, {display(low.number, 'INR_PER_SHARE')} to "
                          f"{display(high.number, 'INR_PER_SHARE')}.")
    if amount <= 0 or times <= 0:
        raise LedgerError("The amount and subscription must be above zero.")
    times = max(times, Decimal(1))
    allotted = amount / times
    values = dict(case.values) | {(f"PRICE.{c}", "-"): Value(at) for c in calc.CASES}
    values[(PROPOSAL, "-")], values[(SUBSCRIPTION, "-")] = Value(amount), Value(times)
    results = calc.compute(values, case.a.latest_fy)
    checks = [c for c in policy.evaluate(values, results, case.a.latest_fy, case.pack) if c.rule_id != "R7"]
    shares = results[("ALLOTTED_SHARES", "-", "UPPER")]
    limits, sme = [], policy.segment(values) == "SME"
    for rule_id, codes in _EXPOSURES.items():
        rule = case.pack["rules"].get(rule_id)
        if not rule or sme and rule.get("sme") == "NO":
            continue
        limit = policy.threshold(rule, sme) if rule_id == "R6" else policy.limit_of(rule_id, values, rule, sme)
        used = [case.values.get((c, "-"), policy.MISSING) for c in codes]
        if limit and all(v.ok for v in used):
            room = limit - max(v.number for v in used)
            limits.append({"rule_id": rule_id, "title": rule["title"], "basis": "allotted" if rule_id == "R6" else "applied for",
                           "reached_at": display(max(room, Decimal(0)), "INR")})
    return {"label": LABEL, "allotted": display(allotted, "INR"),
            "shares": display(shares.value, "SHARES") if shares.status == "OK" else None,
            "assumptions": [f"Allotment is the amount divided by the subscription, at most the full amount.",
                            "Holding and concentration are tested on the allotment. The other limits are tested on the full application.",
                            f"Price fixed at {display(at, 'INR_PER_SHARE')}.",
                            "Existing exposures are the verified figures in this appraisal."],
            "checks": [{"rule_id": c.rule_id, "title": c.threshold, "status": c.status,
                        "actual": c.actual.split(";")[0].split(" at ")[0] if c.rule_id in {"R2", "R4", "R5"} else c.actual,
                        "headroom": c.headroom, "trace": c.trace} for c in checks],
            "limits": limits}
