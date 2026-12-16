"""The bank's layouts: the IC note in the sample order, the IPO sheets, and the check against a validated working."""
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from test_api import view

from attestra.outputs import note, working
from attestra.store import ledger
from attestra.workflow import cases, compare, sample


@pytest.fixture
def case(s):
    return cases.load(s, sample.load(s, "t", pending=False, proposal="20"))


def test_note_follows_the_bank_layout(case):
    sections = note.as_json(case)
    titles = [x["title"] for x in sections]
    assert titles[:2] == ["Memo", "Executive summary"]
    assert titles.index("Limits") < titles.index("Proposal") < titles.index("Investment policy guidelines") \
        < titles.index("Regulatory limits") < titles.index("Recommendation") < titles.index("Sign-off")
    assert titles[-3:] == ["Issue details", "Key financial numbers", "Post-issue P/E and peer comparison"]
    assert sections[-3]["annexure"]  # the annexure starts here and runs to the end
    summary = next(x for x in sections if x["id"] == "SUMMARY")["tables"][0]
    issuer = next(r for r in summary["rows"] if r["label"] == "Issuer")
    assert issuer["cells"][0]["text"] == case.a.company
    limits = next(t for t in next(x for x in sections if x["id"] == "LIMITS")["tables"] if t["title"] == "Limits")
    assert limits["heads"] == ["Narration", "Limit", "Current exposure", "Available limit", "Application"]
    deviation = next(x for x in sections if x["checks"])["deviation"]
    assert deviation == "No deviation." or deviation.startswith("Deviations or open checks")


def test_lists_become_tables(s, case):
    a = case.a
    v = ledger.propose(s, a, "t", "CME.HOLDINGS", "-", "Alpha Ltd: 12.5 crore\nBeta Ltd | 3 crore", "UNITS", 0,
                       reason="bank records", source="Exposure report", page=1, row_label="x", column_header="-")
    ledger.decide(s, a, "t2", v.id, True)
    c = cases.load(s, a)
    table = next(t for t in note.tables(c, note.SECTIONS["LIMITS"]) if t["title"] == "Current exposure summary")
    assert [(r["label"], r["cells"][0]["text"]) for r in table["rows"]] == [("Alpha Ltd", "12.5 crore"), ("Beta Ltd", "3 crore")]
    assert note.unsourced(note.build(c, "h" * 64)) == []


def test_working_starts_with_the_bank_sheets(case):
    wb = load_workbook(BytesIO(working.build(case, [], "h")))
    assert wb.sheetnames[:3] == ["IPO Summary", "IPO working", "Cover"]
    upper = next(r for r in wb["IPO Summary"].iter_rows() if r[0].value == "Upper band")[1].value
    assert upper.startswith("=") and "Inputs!" in upper
    yellow = [r[0].value for r in wb["IPO working"].iter_rows(min_row=3, max_row=12) if r[1].fill.fgColor.rgb == "00FFF2CC"]
    assert "Cost of borrowing (yearly)" in yellow


def _workbook(rows) -> bytes:
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def test_compare_with_a_validated_working(s, case):
    upper = case.values[("PRICE.UPPER", "-")].number
    size = case.results[("ISSUE_SIZE", "-", "UPPER")].value
    data = _workbook([["Company", "X"], ["Upper Band", float(upper)], ["Lot Size", 1],
                      ["Issue Size (In Crs)", float(size / 10_000_000)]])
    out = compare.compare(s, case, "t", "validated.xlsx", data)
    by = {r["item"]: r for r in out["rows"]}
    assert by["Upper band"]["status"] == "MATCH" and by["Upper band"]["where"] == "Sheet!A2"
    assert by["Issue size at the upper band"]["status"] == "MATCH"  # read in crore
    assert by["Lot size"]["status"] == "DIFFERS"
    assert by["Lower band"]["status"] == "ONE_SIDE"
    event = s.scalars(select(ledger.AuditEvent).where(ledger.AuditEvent.action == "WORKING_COMPARED")).one()
    assert '"differs": 1' in event.payload and "sha256" in event.payload


def test_compare_refuses_other_files(s, case):
    with pytest.raises(ledger.LedgerError):
        compare.compare(s, case, "t", "x.xlsx", b"not a workbook")


def test_compare_over_the_api(client):
    v = view(client.post("/api/sample"))
    r = client.post(f"/api/appraisals/{v['id']}/compare", params={"filename": "w.xlsx"}, content=_workbook([["Lot Size", 1]]))
    assert r.status_code == 200 and r.json()["summary"]["DIFFERS"] == 1
