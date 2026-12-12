from decimal import Decimal as D

import pytest

from attestra import calc, ledger, policy
from attestra.calc import Value
from attestra.numbers import NumberError, display, normalise, parse_number

CR = D(10) ** 7
YEARS = ("FY2026", "FY2025", "FY2024")
UNVERIFIED = Value(reason="UNVERIFIED")
AMOUNT, PAT = "PROP.APPLICATION_AMOUNT", "FIN.PAT"


def run(changes=None):
    """A company that passes R1 to R6. Tests change one thing at a time."""
    numbers = {"PRICE.LOWER": 475, "PRICE.UPPER": 500, "ISSUE.LOT_SIZE": 30, "ISSUE.FRESH_AMOUNT": 200 * CR,
               "CAP.PRE_ISSUE_SHARES": 50_000_000, "CAP.PROMOTER_POST_SHARES": 35_000_000, "BANK.EXISTING_SHARES": 0,
               "CME.INDUSTRY_EXPOSURE": 25 * CR, "CME.GROUP_EXPOSURE": 10 * CR, AMOUNT: 20 * CR}
    texts = {"RATING.GRADE": "BBB-", "RATING.OUTLOOK": "STABLE", "ISSUER.INDUSTRY": "i", "ISSUER.GROUP": "g"}
    raw = {(PAT, y): 60 * CR for y in YEARS} | {(c, "-"): x for c, x in (numbers | texts).items()}
    for key, x in (changes or {}).items():
        raw[key if isinstance(key, tuple) else (key, "-")] = x
    values = {k: x if isinstance(x, Value) else Value(text=x) if isinstance(x, str) else Value(D(x))
              for k, x in raw.items() if x is not None}
    results = calc.compute(values, 2026)
    return {c.rule_id: c for c in policy.evaluate(values, results, 2026)}, results


def status(rule, changes=None):
    return run(changes)[0][rule].status


@pytest.mark.parametrize("raw,expected", [
    ("1,234.5", "1234.5"), ("12,34,567", "1234567"), ("(5.2)", "-5.2"), ("₹ 7", "7"), ("−3", "-3")])
def test_parse(raw, expected):
    assert parse_number(raw) == D(expected)


@pytest.mark.parametrize("raw", ["-", "", "—", "1,23", "1.2.3", "1e5", "NaN", "Infinity", "abc", "1 234", "(-5)"])
def test_parse_refuses(raw):
    with pytest.raises(NumberError):
        parse_number(raw)


def test_scales_agree():
    assert normalise("1", "CRORE") == normalise("10", "MILLION") == normalise("100", "LAKH") == CR


def test_display_grouping():
    assert display(D(54_000_000), "SHARES") == "5,40,00,000"
    assert display(D("-12345678900"), "INR") == "₹-1,234.57 cr"


@pytest.mark.parametrize("grade,outlook,expected", [
    ("BBB-", "STABLE", "PASS"), ("AAA", "STABLE", "PASS"), ("BB+", "STABLE", "FAIL"),
    ("A", "NEGATIVE", "FAIL"), ("A", "POSITIVE", "MANUAL_REVIEW"),
    (None, None, "MANUAL_REVIEW"), (UNVERIFIED, "STABLE", "BLOCKED"), ("BB", UNVERIFIED, "FAIL")])
def test_r1_rating(grade, outlook, expected):
    assert status("R1", {"RATING.GRADE": grade, "RATING.OUTLOOK": outlook}) == expected


def test_r2_at_threshold_and_across_band():
    # ₹2,000 crore at ₹500 needs exactly 4 crore shares. At ₹475 the same company falls short.
    edge = {"CAP.PRE_ISSUE_SHARES": 36_000_000}
    checks, results = run(edge)
    assert results[("POST_ISSUE_MCAP", "-", "UPPER")].value == 2000 * CR
    assert checks["R2"].status == "CONDITIONAL"
    assert status("R2", edge | {"PRICE.LOWER": 500}) == "PASS"
    assert status("R2", {"CAP.PRE_ISSUE_SHARES": 30_000_000}) == "FAIL"


def test_r3_certain_loss_fails_even_with_unsettled_years():
    assert status("R3", {(PAT, "FY2024"): 0}) == "FAIL"
    assert status("R3", {(PAT, "FY2024"): -1, (PAT, "FY2026"): UNVERIFIED}) == "FAIL"
    assert status("R3", {(PAT, "FY2026"): UNVERIFIED}) == "BLOCKED"


def test_r4_threshold_is_inclusive():
    assert status("R4", {"CAP.PROMOTER_POST_SHARES": 48_600_000, "PRICE.LOWER": 500}) == "PASS"
    assert status("R4", {"CAP.PROMOTER_POST_SHARES": 48_600_001, "PRICE.LOWER": 500}) == "FAIL"


def test_r5_one_percent_is_a_breach():
    # 1% of 5.4 crore shares is 540,000 shares, which is 18,000 lots of 30, or ₹27 crore
    assert status("R5", {AMOUNT: 27 * CR, "PRICE.LOWER": 500}) == "FAIL"
    assert status("R5", {AMOUNT: 27 * CR - 1, "PRICE.LOWER": 500}) == "PASS"


def test_r6_limit_is_inclusive():
    assert status("R6", {AMOUNT: 25 * CR}) == "PASS"
    assert status("R6", {AMOUNT: 25 * CR + 1}) == "FAIL"
    assert status("R6", {"CME.INDUSTRY_EXPOSURE": 51 * CR, AMOUNT: None}) == "FAIL"
    assert status("R6", {"ISSUER.GROUP": None}) == "MANUAL_REVIEW"


def test_no_proposed_amount_blocks_only_the_checks_that_need_it():
    checks, _ = run({AMOUNT: None})
    assert {f"R{i}" for i in range(1, 8) if checks[f"R{i}"].status == "BLOCKED"} == {"R5", "R6"}


def test_negative_profit_gives_no_pe():
    r = run({(PAT, "FY2026"): -5 * CR})[1][("PE_POST", "-", "UPPER")]
    assert (r.status, r.value) == ("NOT_MEANINGFUL", None)


def test_headline_never_hides_a_failure():
    head = policy.headline(list(run({AMOUNT: None, "RATING.GRADE": "D"})[0].values()))
    assert head["headline"] == "BLOCKED" and head["by_status"]["FAIL"] == ["R1"]


def test_audit_chain_detects_tampering(s):
    a = ledger.create_appraisal(s, "X", 2026, "t")
    ledger.propose(s, a, "t", PAT, "FY2026", "5", "CRORE")
    events = ledger.audit_events(s, a.id)
    assert ledger.chain_intact(events)
    events[0].payload = "{}"
    assert not ledger.chain_intact(events)
    with pytest.raises(ledger.LedgerError):
        s.flush()
