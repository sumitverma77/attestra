"""Answer key worked out from the round numbers in sample.py, not copied from the engine's output."""
from decimal import Decimal as D
from io import BytesIO

import formulas
import pytest
from openpyxl import load_workbook

from attestra.core import calc
from attestra.outputs import working
from attestra.store import ledger
from attestra.workflow import cases, sample

CR = D(10) ** 7
KEY = {
    ("REV_GROWTH", "FY2026", "-"): D("0.25"),          # 500/400 - 1
    ("PAT_GROWTH", "FY2026", "-"): D(1) / 3,           # 60/45 - 1
    ("EBITDA", "FY2026", "-"): 100 * CR,               # 80 + 10 + 20 - 10
    ("EBITDA", "FY2024", "-"): 62 * CR,                # 40 + 12 + 15 - 5
    ("EBITDA_MARGIN", "FY2026", "-"): D("0.2"),
    ("PAT_MARGIN", "FY2026", "-"): D("0.12"),
    ("DEBT_EQUITY", "FY2026", "-"): D("0.3"),
    ("ROE", "FY2026", "-"): D("0.2"),
    ("ROCE", "FY2026", "-"): D(90) / 390,
    ("FRESH_SHARES", "-", "UPPER"): D(4_000_000),      # 200 cr / 500
    ("FRESH_SHARES", "-", "LOWER"): D(4_210_526),      # 200 cr / 475, rounded down
    ("POST_ISSUE_SHARES", "-", "UPPER"): D(54_000_000),
    ("POST_ISSUE_MCAP", "-", "UPPER"): 2700 * CR,
    ("POST_ISSUE_MCAP", "-", "LOWER"): D(25_749_999_850),
    ("PE_POST", "-", "UPPER"): D(45),
    ("EV", "-", "UPPER"): 2760 * CR,                   # 2700 + 90 - 30
    ("EV_EBITDA", "-", "UPPER"): D("27.6"),
    ("P_S", "-", "UPPER"): D("5.4"),
    ("P_B_POST", "-", "UPPER"): D("5.4"),              # 2700 / (300 + 200)
    ("FREE_FLOAT", "-", "UPPER"): D("13.6") / 54,      # 5.4 - 3.5 - 0.54 crore shares
    ("PROPOSED_SHARES", "-", "UPPER"): D(399_990),     # 13,333 lots of 30
    ("FULL_HOLDING", "-", "UPPER"): D(399_990) / 54_000_000,
    ("EXPECTED_ALLOTMENT", "-", "-"): 10 * CR,         # 20 at 2 times
    ("ALLOTTED_SHARES", "-", "UPPER"): D(199_980),     # 6,666 lots of 30
    ("BANK_HOLDING", "-", "UPPER"): D(199_980) / 54_000_000,
    ("REV_CAGR", "-", "-"): D("0.25"),                 # square root of 500/320
    ("PAT_CAGR", "-", "-"): D(2).sqrt() - 1,           # square root of 60/30
    ("ROE_AVG", "FY2026", "-"): D(60) / 270,           # average of 300 and 240
    ("ISSUE_SIZE", "-", "UPPER"): 250 * CR,            # 200 cr fresh + 10 lakh shares at 500
    ("BOOK_PER_SHARE", "-", "-"): D(60),               # 300 cr / 5 cr shares
    ("EPS_POST", "-", "UPPER"): D(100) / 9,            # 60 cr / 5.4 cr shares
    ("PEER_MEDIAN", "-", "-"): D(40),                  # middle of 36, 40 and 46
    ("PE_PREMIUM", "-", "UPPER"): D("0.125"),          # 45 / 40 - 1
    ("LISTING_PREMIUM", "-", "UPPER"): D("0.1"),       # 50 / 500
    ("ANCHOR_TOP5", "-", "-"): D("0.6"),
    ("ANCHOR_TOP10", "-", "-"): D("0.8"),
    ("ANCHOR_DOMESTIC", "-", "-"): D("0.5"),           # 4.8 + 1.2 of 12 lakh
    ("ANCHOR_AMOUNT", "-", "-"): 60 * CR,              # 12 lakh shares at 500
    ("ANCHOR_TOP", "-", "-"): D("0.25"),               # 3 of 12 lakh
    ("ANCHOR_MF", "-", "-"): D("0.4"),                 # 4.8 of 12 lakh
}


@pytest.fixture
def case(s):
    return cases.load(s, sample.load(s, "t", pending=False, proposal="20"))


def test_matches_answer_key(case):
    results = case.results
    assert {k[0] for k in KEY} == set(calc.BY_CODE), "every metric needs an independent answer"
    for key, expected in KEY.items():
        assert results[key].status == "OK", key
        assert abs(results[key].value - expected) < D("1e-20"), key


def test_policy_outcomes(case):
    checks = {c.rule_id: c for c in case.checks}
    assert [checks[f"R{i}"].status for i in range(1, 8)] == ["PASS"] * 6 + ["NOT_APPLICABLE"]
    assert checks["R6"].headroom == "₹5.00 cr"  # 50 - (25 + 20)
    assert [checks[f"R{i}"].status for i in range(8, 13)] == ["PASS"] * 5
    assert all(checks[f"L{i}"].status == "BLOCKED" for i in (1, 2, 3, 4)), "limits are not invented"
    assert case.head["withheld"]


def test_excel_recalculates_to_the_same_numbers(case, tmp_path):
    path = tmp_path / "w.xlsx"
    path.write_bytes(working.build(case, [], "h"))
    solution = formulas.ExcelModel().loads(str(path)).finish().calculate()
    cells = {k.upper(): v for k, v in solution.items() if isinstance(k, str)}
    for row, r in enumerate(case.results.values(), 3):
        got = float(cells[f"'[W.XLSX]CALCULATIONS'!D{row}"].value[0, 0])
        assert got == pytest.approx(float(r.value), rel=1e-10), r.key


def test_source_text_cannot_become_a_formula(s):
    a = ledger.create_appraisal(s, "=1+1", 2026, "t")
    ledger.propose(s, a, "t", "ISSUER.GROUP", "-", '=HYPERLINK("http://x")', source="=2+2")
    wb = load_workbook(BytesIO(working.build(cases.load(s, a), [], "h")))
    formulas_ = [str(c.value) for ws in wb for row in ws for c in row if c.data_type == "f"]
    assert not [f for f in formulas_ if "HYPERLINK" in f or "2+2" in f or "1+1" in f]  # only Attestra's own formulas
    assert not [c.coordinate for ws in wb if ws.title not in {"IPO Summary", "IPO working"} for row in ws for c in row
                if c.data_type == "f"]
