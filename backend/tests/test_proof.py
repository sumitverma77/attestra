"""Automatic approval: only when nothing contradicts a value, and never against a person. The companies are made up."""
import pytest
from test_api import fact, view
from test_finder import P_AND_L, book, run
from test_pages import make, upload
from test_passages import ONE, sheet, texts
from test_wording import prose

from attestra.documents import pages, passages as reader
from attestra.store import ledger
from attestra.workflow import cases, proof

HEADS = [(50, 50, "Selected Financial Information"), (50, 70, "(Rs. in million)"), (290, 100, "Fiscal 2026"), (380, 100, "Fiscal 2025")]


def summary_of(revenue="5,000.00", older="4,000.00"):
    return HEADS + [(50, 130, "Revenue from operations"), (300, 130, revenue), (390, 130, older)]


def again(client, a, n=-1):
    return view(client.post(f"/api/appraisals/{a['id']}/documents/{a['documents'][n]['id']}/find"), 200)


def test_a_value_on_two_pages_is_approved(client):
    r = view(run(client, book(P_AND_L, summary_of())), 200)
    f = fact(r["appraisal"], "FIN.REV_OPS", "FY2026")
    assert (f["status"], f["actor"], f["automatic"]) == ("VERIFIED", "Automatic check", True) and r["summary"]["approved"] == r["summary"]["added"]
    assert not f["proof"]["once"]
    assert "The same value is on page 2" in f["reason"]
    once = fact(r["appraisal"], "FIN.REV_OPS", "FY2024")
    assert once["status"] == "VERIFIED" and once["proof"]["once"] and "only once" in once["reason"]


def test_ai_and_worked_out_values_need_a_second_proof(client, monkeypatch):
    from attestra.documents import finder
    monkeypatch.setattr(finder, "NAME", "AI (some model)")
    a = view(run(client, book(P_AND_L, summary_of())), 200)["appraisal"]
    assert fact(a, "FIN.REV_OPS", "FY2026")["status"] == "VERIFIED"
    assert "AI pointed to it" in fact(a, "FIN.REV_OPS", "FY2024")["proof"]["doubts"][0]


def test_a_page_that_differs_leaves_it_to_a_person(client):
    r = view(run(client, book(P_AND_L, summary_of(), summary_of(revenue="4,999.00"))), 200)
    f = fact(r["appraisal"], "FIN.REV_OPS", "FY2026")
    assert f["status"] == "PROPOSED" and any("Page 3" in x and "different value" in x for x in f["proof"]["doubts"])
    assert fact(r["appraisal"], "FIN.REV_OPS", "FY2025")["status"] == "VERIFIED"


def test_a_rejection_and_a_changed_value_are_never_overruled(client):
    a = view(run(client, book(P_AND_L, summary_of(older="4,111.00"))), 200)["appraisal"]
    f = fact(a, "FIN.REV_OPS", "FY2026")
    changed = {k: f[k] for k in ("raw", "scale", "source", "page", "row_label", "column_header")} | f["evidence"]
    a = view(client.post(f"/api/appraisals/{a['id']}/facts", json=changed | {"code": "FIN.REV_OPS", "period": "FY2026", "reason": "Checked again",
                                                                         "base_version": f["version_no"]}), 201)
    assert fact(a, "FIN.REV_OPS", "FY2026")["status"] == "PROPOSED"
    other = fact(a, "FIN.REV_OPS", "FY2025")
    a = view(client.post(f"/api/appraisals/{a['id']}/facts/{other['id']}/decision", json={"verified": False, "reason": "Wrong"}), 200)
    a = again(client, a)["appraisal"]
    assert fact(a, "FIN.REV_OPS", "FY2026")["status"] == "PROPOSED" and fact(a, "FIN.REV_OPS", "FY2025")["status"] != "VERIFIED"


def test_a_later_document_that_differs_withdraws_the_approval(client):
    a = view(run(client, book(P_AND_L, summary_of())), 200)["appraisal"]
    a = view(upload(client, a, make(summary_of(revenue="5,900.00")), kind="Other", name="Later.pdf"))
    r = again(client, a)
    f = fact(r["appraisal"], "FIN.REV_OPS", "FY2026")
    assert r["summary"]["withdrawn"] == 1 and f["status"] != "VERIFIED" and f["raw"] == "5,000.00"
    assert any("Later.pdf" in x for x in f["proof"]["doubts"]) and "withdrawn" in f["reason"]
    assert any(e["blocks"] and e["kind"] == "CONFLICT" for e in r["appraisal"]["exceptions"])
    assert again(client, r["appraisal"], 0)["summary"]["approved"] == 0


def test_a_scan_is_never_approved_automatically(client, monkeypatch):
    monkeypatch.setattr(ledger, "scanned", lambda s, a: {(d.id, n) for d in ledger.documents(s, a) for n in range(1, 9)})
    r = view(run(client, book(P_AND_L, summary_of())), 200)
    assert r["summary"]["approved"] == 0 and any("scan" in x for x in fact(r["appraisal"], "FIN.REV_OPS", "FY2026")["proof"]["doubts"])


def test_a_value_waits_until_its_own_document_is_searched(client, monkeypatch):
    """A file read before automatic approval existed was never searched for a second place."""
    with monkeypatch.context() as m:
        m.setattr(proof, "remember", lambda *x: None)
        m.setattr(proof, "settle", lambda *x: {})
        a = view(run(client, make(P_AND_L)), 200)["appraisal"]
    a = view(upload(client, a, make([(50, 50, "Nothing here")]), kind="Other", name="Later.pdf"))
    a = again(client, a)["appraisal"]
    assert fact(a, "FIN.PAT", "FY2026")["status"] == "PROPOSED"
    assert fact(again(client, a, 0)["appraisal"], "FIN.PAT", "FY2026")["status"] == "VERIFIED"


def test_reading_again_approves_nothing_twice(client):
    a = view(run(client, book(P_AND_L, summary_of())), 200)["appraisal"]
    r = again(client, a)
    assert (r["summary"]["approved"], r["summary"]["withdrawn"]) == (0, 0)
    assert fact(r["appraisal"], "FIN.REV_OPS", "FY2026")["version_no"] == fact(a, "FIN.REV_OPS", "FY2026")["version_no"]


def test_the_checker_confirms_automatic_approvals(client, url):
    from sqlalchemy.orm import Session
    a = view(run(client, book(P_AND_L, summary_of())), 200)["appraisal"]
    with Session(ledger.connect(url)) as s:
        items = cases.to_sign(s, cases.load(s, s.get(ledger.Appraisal, a["id"])))
        assert any(i["subject"].startswith("AUTO:") and "values were approved automatically. 2 are confirmed" in i["text"] for i in items)
        s.query(proof.Place).first().value = "1"
        with pytest.raises(ledger.LedgerError, match="append-only"):
            s.flush()


RISKS = ["We may not be able to hire engineers.", "Our plants can flood.", "Our brand is new.", "Our roof is old.",
         "We derive a large part of our revenue from a few customers.", "There are outstanding litigations against our Company.",
         "We had negative cash flows in the past.", "We import parts and exchange rates may move.", "Our logo is not registered."]


def test_risks_are_chosen_by_subject_not_by_company():
    got = reader.choose("RISK", RISKS)
    assert [n for n, _ in got] == [0, 1, 2, 4, 5, 6, 7] and got[3][1] == "the first risk about dependence on a few customers"
    assert len(reader.choose("RISK", RISKS * 9)) <= 8 and reader.choose("RISK", []) == reader.choose("BUSINESS", []) == []


@pytest.mark.parametrize("first", ["We are a maker of lamps for homes.", "Our Company is engaged in the business of making lamps.",
                                   "Incorporated in 2004, our Company makes lamps for homes.", "Sample Lamps Limited is a maker of lamps for homes."])
def test_texts_are_chosen_once_and_a_persons_choice_stays(client, first):
    page = sheet("OUR BUSINESS", "Overview", first + " We began in a shed.", "OUR STRENGTHS", "Wide range of lamps",
                 "We make more than ninety kinds of lamps for homes and for offices.", "OUR STRATEGIES", "Open plants in new regions",
                 "We plan to open two more plants, as buyers want lamps sooner.", "OUR PRODUCTS")
    r = view(run(client, book(sheet("Internal Risk Factors", ONE, "More text."), page)), 200)
    a = r["appraisal"]
    assert r["summary"]["chosen"] == 4 and all(p["status"] == "VERIFIED" and p["origin"] == "RULE" for p in a["passages"])
    assert list(texts(a, "BUSINESS").values()) == [first]
    assert list(texts(a, "STRENGTH").values()) == ["Wide range of lamps"] and list(texts(a, "STRATEGY").values()) == ["Open plants in new regions"]
    p = next(p for p in a["passages"] if p["kind"] == "RISK")
    view(client.post(f"/api/appraisals/{a['id']}/passages/{p['id']}", json={"status": "REMOVED", "summary": "", "base_version": 1}), 200)
    r = again(client, a)
    assert r["summary"]["chosen"] == 0 and next(x for x in r["appraisal"]["passages"] if x["id"] == p["id"])["status"] is None


def test_listing_condition_follows_from_verified_exchanges(client):
    text = "The Equity Shares offered through this Red Herring Prospectus are proposed to be listed on BSE Limited and National Stock Exchange of India Limited."
    a = view(run(client, book(prose(text))), 200)["appraisal"]
    assert fact(a, "ISSUE.EXCHANGES")["status"] == "VERIFIED"
    assert (fact(a, "COND.LISTING")["raw"], fact(a, "COND.LISTING")["status"]) == ("YES", "VERIFIED")


@pytest.mark.parametrize("numbers", [("1.", "2.", "3."), ("", "", "")])
def test_objects_of_a_fresh_issue_come_from_its_table(client, numbers):
    rows = [("Funding capital expenditure for a new plant", "500.00"), ("Repayment of certain borrowings", "200.00"),
            ("General corporate purposes", "150.00")]
    page = [(50, 50, "OBJECTS OF THE OFFER"), (50, 70, "Gross proceeds of the Fresh Issue"), (400, 70, "900.00"),
            (50, 85, "(Less) Offer expenses"), (400, 85, "50.00"), (50, 100, "Net Proceeds"), (400, 100, "850.00"),
            (50, 120, "Utilisation of Net Proceeds"), (50, 140, "Particulars"), (400, 140, "Amount (Rs. in million)"),
            (50, 230, "Total"), (400, 230, "850.00")]
    for n, (number, (what, amount)) in enumerate(zip(numbers, rows)):
        page += [(70, 160 + 20 * n, what), (400, 160 + 20 * n, amount)] + ([(50, 160 + 20 * n, number)] if number else [])
    f = fact(view(run(client, make(page)), 200)["appraisal"], "ISSUE.OBJECTS")
    assert f["raw"] == "; ".join(what for what, _ in rows) and f["status"] == "VERIFIED"


HEAD3 = [(50, 50, "Restated Consolidated Statement of Profit and Loss"), (50, 70, "(Rs. in million)"), (290, 100, "Fiscal 2026"), (380, 100, "Fiscal 2025"),
         (470, 100, "Fiscal 2024")]


def row(y, label, *values):
    return [(50, y, label), *((x, y, v) for x, v in zip((300, 390, 480), values))]


def test_other_wordings_of_the_statement_lines(client):
    """Numbered without a dot, and impairment printed in the same line as depreciation."""
    page = HEAD3 + row(130, "II Other income", "11.00", "12.00", "13.00") + row(150, "Depreciation, impairment & amortization expense", "21.00", "22.00", "23.00") \
        + row(170, "VII Profit before tax", "31.00", "32.00", "33.00") + row(190, "Restated profit after tax for the year", "41.00", "42.00", "43.00")
    a = view(run(client, make(page)), 200)["appraisal"]
    got = {c: [fact(a, c, y)["raw"] for y in ("FY2026", "FY2025", "FY2024")] for c in ("FIN.OTHER_INCOME", "FIN.DA", "FIN.PBT", "FIN.PAT")}
    assert got == {"FIN.OTHER_INCOME": ["11.00", "12.00", "13.00"], "FIN.DA": ["21.00", "22.00", "23.00"],
                   "FIN.PBT": ["31.00", "32.00", "33.00"], "FIN.PAT": ["41.00", "42.00", "43.00"]}


def test_a_half_year_headed_by_a_date_in_figures_is_not_the_year(client):
    page = [(50, 50, "Our results"), (50, 70, "(Rs. in million)"), (300, 100, "30.09.2026"), (50, 130, "Other income"), (300, 130, "18.24")]
    assert fact(view(run(client, make(page)), 200)["appraisal"], "FIN.OTHER_INCOME", "FY2026") is None
    assert pages.header_warning("31.03.2026", "FY2026") is None and pages.header_warning("30/09/2026", "FY2026")


def test_a_figure_printed_once_outside_the_statement_waits_for_a_person(client):
    page = [(50, 50, "Discussion of our results"), (50, 70, "(Rs. in million)"), (300, 100, "Fiscal 2026"), (50, 130, "Other income"), (300, 130, "18.24")]
    f = fact(view(run(client, make(page)), 200)["appraisal"], "FIN.OTHER_INCOME", "FY2026")
    assert f["status"] == "PROPOSED" and "not in the financial statement" in f["proof"]["doubts"][0]


def test_shares_before_the_offer_come_from_the_capital_structure(client):
    """Another page leaves out a later allotment, so the two differ and a person decides."""
    old, new = prose("Equity Shares outstanding prior to the Offer 1,000,000 Equity Shares"), \
        prose("CAPITAL STRUCTURE ISSUED, SUBSCRIBED AND PAID-UP SHARE CAPITAL BEFORE THE OFFER 1,250,000 Equity Shares of face value of Rs. 1 each")
    f = fact(view(run(client, book(old, new)), 200)["appraisal"], "CAP.PRE_ISSUE_SHARES")
    assert (f["raw"], f["page"], f["status"]) == ("1,250,000", 2, "PROPOSED") and "different value" in f["proof"]["doubts"][0]


def test_a_date_with_footnote_marks_is_read(client):
    a = view(run(client, make(prose("BID/ ISSUE CLOSES ON Wednesday , February 25, 2026(1)(2) *Subject to allotment"))), 200)["appraisal"]
    assert fact(a, "ISSUE.CLOSE_DATE")["raw"].startswith("February 25, 2026")


def test_only_the_size_of_the_fresh_issue_counts(client):
    """Shares kept for employees, or placed before the offer, have an amount of their own."""
    a = view(run(client, make(prose("FRESH ISSUE OF UP TO 100 EQUITY SHARES AGGREGATING UP TO Rs. 4,250.00 MILLION. "
                                    "The Fresh Issue includes a reservation for employees aggregating up to Rs. 40.00 million. "
                                    "Before the Fresh Issue we may make a private placement aggregating up to Rs. 990.00 million."))), 200)["appraisal"]
    assert fact(a, "ISSUE.FRESH_AMOUNT")["raw"] == "4,250.00"


def test_shares_offered_by_a_named_seller(client):
    a = view(run(client, make(prose("Offer for Sale by the Promoter Selling Shareholder of up to 86,000 Equity Shares"))), 200)["appraisal"]
    assert fact(a, "ISSUE.OFS_SHARES")["raw"] == "86,000"
