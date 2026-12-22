"""Finding facts in tables without AI."""
import pytest
from test_api import fact, view
from test_pages import make, upload

P_AND_L = [(50, 50, "Restated Consolidated Statement of Profit and Loss"), (50, 70, "(Rs. in million)"),
           (230, 100, "Note"), (290, 100, "Fiscal 2026"), (380, 100, "Fiscal 2025"), (470, 100, "Fiscal 2024"),
           (50, 130, "I. Revenue from operations"), (235, 130, "24"), (300, 130, "5,000.00"), (390, 130, "4,000.00"), (480, 130, "3,200.00"),
           (50, 155, "Depreciation & amortization expense"), (300, 155, "200.00"), (390, 155, "180.00"), (480, 155, "150.00"),
           (50, 180, "Profit/(loss) for the year"), (300, 180, "600.00"), (390, 180, "(450.00)"), (480, 180, "300.00"),
           (50, 205, "Profit for the year attributable to owners"), (300, 205, "590.00")]


def run(client, pages, kind="RHP"):
    v = view(client.post("/api/appraisals", json={"company": "X", "latest_fy": 2026}))
    v = view(upload(client, v, pages, kind=kind))
    doc = next(d for d in v["documents"])
    return client.post(f"/api/appraisals/{v['id']}/documents/{doc['id']}/find")


def book(*pages):
    import pymupdf
    doc = pymupdf.open()
    for p in pages:
        doc.insert_pdf(pymupdf.open(stream=make(p)))
    return doc.tobytes()


def test_reads_the_statement_and_nothing_else(client):
    r = view(run(client, make(P_AND_L)), 200)
    v = r["appraisal"]
    got = {(f["code"], f["period"]): f["current"]["raw"] for f in v["facts"] if f["current"]}
    assert got == {
        ("FIN.REV_OPS", "FY2026"): "5,000.00", ("FIN.REV_OPS", "FY2025"): "4,000.00", ("FIN.REV_OPS", "FY2024"): "3,200.00",
        ("FIN.DA", "FY2026"): "200.00", ("FIN.DA", "FY2025"): "180.00", ("FIN.DA", "FY2024"): "150.00",
        ("FIN.PAT", "FY2026"): "600.00", ("FIN.PAT", "FY2025"): "(450.00)", ("FIN.PAT", "FY2024"): "300.00"}
    f = fact(v, "FIN.PAT", "FY2025")
    assert (f["display"], f["status"], f["actor"]) == ("₹-45.00 cr", "VERIFIED", "Automatic check")
    assert not f["missing_citation"] and f["evidence"]["box"]


def test_standalone_and_part_year_figures_are_left_out(client):
    standalone = [(x, y, t.replace("Consolidated", "Standalone")) for x, y, t in P_AND_L]
    part = [(x, y, t.replace("Fiscal 2026", "December 31, 2026")) for x, y, t in P_AND_L]
    assert view(run(client, make(standalone)), 200)["summary"]["added"] == 0
    v = view(run(client, make(part)), 200)["appraisal"]
    assert fact(v, "FIN.PAT", "FY2026") is None and fact(v, "FIN.PAT", "FY2025")


def test_another_page_with_another_value_is_reported(client):
    summary_page = [(50, 50, "Summary"), (50, 70, "(Rs. in million)"), (300, 100, "Fiscal 2026"),
                    (50, 130, "Revenue from operations"), (300, 130, "4,999.00")]
    r = view(run(client, book(summary_page, P_AND_L)), 200)
    assert fact(r["appraisal"], "FIN.REV_OPS", "FY2026")["page"] == 2, "the restated statement wins"
    assert any("page 1 shows 4,999.00" in x for x in r["summary"]["skipped"])


@pytest.mark.parametrize("text", ["Price Band: ₹475 to ₹500 per Equity Share", "Price band of Rs. 475 per Equity Share to Rs. 500 per Equity Share",
                                  "Price Range Rs. 475 to Rs. 500 per Equity Share"])
def test_price_band_sentence(client, text):
    import pymupdf
    doc = pymupdf.open()
    doc.new_page().insert_htmlbox(pymupdf.Rect(50, 50, 550, 200), text)
    v = view(run(client, doc.tobytes(), "Price band advertisement"), 200)["appraisal"]
    assert (fact(v, "PRICE.LOWER")["raw"], fact(v, "PRICE.UPPER")["raw"]) == ("475", "500")


def test_exposure_fields_only_come_from_the_exposure_summary(client):
    page = [(50, 50, "(Rs. in crore)"), (50, 80, "Existing industry exposure"), (400, 80, "25.00")]
    assert view(run(client, make(page)), 200)["summary"]["added"] == 0


def test_test_accounts_can_be_added_later(people):
    admin = people("admin")
    assert admin.post("/api/users/test-accounts", json={"password": "long-enough"}).status_code == 422, "all exist"
    assert people("maker").post("/api/users/test-accounts", json={"password": "long-enough"}).status_code == 403


HEAD = [(50, 50, "Restated Consolidated Statement"), (50, 70, "(Rs. million)")]
YEARS = [(300, 100, "2026"), (390, 100, "2025")]


def facts(client, items):
    v = view(run(client, make(HEAD + items)), 200)["appraisal"]
    return {(f["code"], f["period"]): f["current"]["raw"] for f in v["facts"] if f["current"]}


def test_part_year_header_on_the_line_above_is_not_a_full_year(client):
    got = facts(client, [(270, 86, "Nine months ended"), (385, 86, "Fiscal"), *YEARS,
                         (50, 130, "Other income"), (300, 130, "75.00"), (390, 130, "90.00")])
    assert got == {("FIN.OTHER_INCOME", "FY2025"): "90.00"}


def test_stacked_full_year_header_is_read(client):
    got = facts(client, [(265, 72 + 14, "March 31,"), (370, 86, "March 31,"), *YEARS,
                         (50, 130, "Total equity (A)"), (300, 130, "75.00"), (390, 130, "90.00")])
    assert got == {("FIN.TOTAL_EQUITY", "FY2026"): "75.00", ("FIN.TOTAL_EQUITY", "FY2025"): "90.00"}


@pytest.mark.parametrize("label", [
    [(50, 130, "Depreciation and"), (50, 143, "amortisation expense")],   # values on the first line
    [(50, 117, "Depreciation and"), (50, 130, "amortisation expense")],   # values on the last line
    [(50, 123, "Depreciation and"), (50, 137, "amortisation expense")]])  # values between the lines
def test_wrapped_labels(client, label):
    got = facts(client, YEARS + label + [(300, 130, "200.00"), (390, 130, "180.00")])
    assert got == {("FIN.DA", "FY2026"): "200.00", ("FIN.DA", "FY2025"): "180.00"}


def test_a_wrapped_label_is_not_cut_short(client):
    got = facts(client, YEARS + [(50, 130, "Profit for the year"), (300, 130, "590.00"), (390, 130, "480.00"),
                                 (50, 143, "attributable to owners")])
    assert got == {}


@pytest.mark.parametrize("label", ["Profit before tax (III - IV)", "V. Profit before tax (III+IV)", "Profit before tax (Refer Note 12)"])
def test_formula_and_note_references_in_labels(client, label):
    got = facts(client, YEARS + [(50, 130, label), (300, 130, "200.00"), (390, 130, "180.00")])
    assert got == {("FIN.PBT", "FY2026"): "200.00", ("FIN.PBT", "FY2025"): "180.00"}


# Layouts met in a real prospectus, rebuilt with made-up figures.
def raws(v, code):
    return {f["period"]: f["current"]["raw"] for f in v["facts"] if f["code"] == code and f["current"]}


def column(x, *texts, y=100):
    return [(x, y + 12 * i, t) for i, t in enumerate(texts)]


def line(y, label, *values, xs=(290, 360, 430, 500)):
    return [(50, y, label)] + [(x, y, v) for x, v in zip(xs, values)]


def test_one_standalone_column_is_flagged_and_the_others_are_not(client):
    page = [(50, 40, "Restated Consolidated Statement of Profit and Loss"), (50, 55, "(Rs. in million)"),
            (352, 85, "Consolidated"), (500, 85, "Standalone"),
            *column(285, "months ended", "June 30, 2026"), *column(355, "year ended", "March 31, 2026"),
            *column(427, "year ended", "March 31, 2025"), *column(499, "year ended", "March 31, 2024"),
            *line(140, "Revenue from operations", "11.00", "50.00", "40.00", "30.00")]
    r = view(run(client, make(page)), 200)
    v = r["appraisal"]
    assert raws(v, "FIN.REV_OPS") == {"FY2026": "50.00", "FY2025": "40.00", "FY2024": "30.00"}
    flagged = [p for p in ("FY2026", "FY2025", "FY2024") if fact(v, "FIN.REV_OPS", p)["warning"]]
    assert flagged == ["FY2024"]
    assert any(n.startswith("FY2024: the column is headed") for n in r["summary"]["skipped"])


def test_part_year_beside_full_year_with_the_same_year_printed(client):
    page = [(50, 40, "Restated Consolidated Statement of Assets and Liabilities"), (50, 55, "(Rs. in million)"),
            *column(270, "As at", "June 30,", "2026"), *column(345, "As at", "March 31,", "2026"),
            *column(415, "As at", "March 31,", "2025"), *column(485, "As at", "March 31,", "2024"),
            *line(150, "Total Equity", "77.00", "88.00", "66.00", "55.00", xs=(310, 372, 442, 512))]
    v = view(run(client, make(page)), 200)["appraisal"]
    assert raws(v, "FIN.TOTAL_EQUITY") == {"FY2026": "88.00", "FY2025": "66.00", "FY2024": "55.00"}


def test_short_dates_and_a_cash_flow_total_that_differs(client):
    note = [(50, 40, "Notes to the restated consolidated financial statements"), (50, 55, "(Rs. in million)"),
            (290, 100, "30-Jun-26"), (360, 100, "31-Mar-26"), (430, 100, "31-Mar-25"), (500, 100, "31-Mar-24"),
            *line(130, "Total Borrowings", "9.00", "8.00", "7.00", "6.00"),
            *line(150, "Cash and cash equivalents", "1.00", "2.00", "3.00", "4.00")]
    flow = [(50, 40, "Restated Consolidated Statement of Cash Flows"), (50, 55, "(Rs. in million)"),
            (360, 100, "Fiscal 2026"), (430, 100, "Fiscal 2025"), (500, 100, "Fiscal 2024"),
            *line(130, "Cash and cash equivalents at the end of the year", "2.50", "3.00", "4.00", xs=(360, 430, 500))]
    r = view(run(client, book(note, flow)), 200)
    assert raws(r["appraisal"], "FIN.BORROWINGS") == {"FY2026": "8.00", "FY2025": "7.00", "FY2024": "6.00"}
    assert raws(r["appraisal"], "FIN.CASH") == {"FY2026": "2.00", "FY2025": "3.00", "FY2024": "4.00"}
    told = [n for n in r["summary"]["skipped"] if "cash flow statement" in n]
    assert len(told) == 1 and "FY2026" in told[0] and "2.50" in told[0]


def test_the_statement_wins_over_a_reconciliation_that_deducts(client):
    head = [(50, 55, "(Rs. in million)"), (360, 100, "Fiscal 2026"), (430, 100, "Fiscal 2025"), (500, 100, "Fiscal 2024")]
    ratios = [(50, 40, "Notes to the restated consolidated financial statements"), *head,
              *line(130, "Revenue from operations", "50.00", "40.00", "30.00", xs=(360, 430, 500)),
              *line(150, "Finance cost", "5.00", "4.00", "3.00", xs=(360, 430, 500)),
              *line(170, "Other income", "(2.00)", "(1.00)", "(0.50)", xs=(360, 430, 500))]
    statement = [(50, 40, "Summary of restated consolidated statement of profit and loss"), *head,
                 *line(130, "Other income", "2.00", "1.00", "0.50", xs=(360, 430, 500))]
    v = view(run(client, book(ratios, statement)), 200)["appraisal"]
    assert raws(v, "FIN.OTHER_INCOME") == {"FY2026": "2.00", "FY2025": "1.00", "FY2024": "0.50"}


def test_share_counts_and_no_proceeds_from_the_offer_page(client):
    page = [(50, 60, "Offer for Sale"), (260, 60, "Up to 1,234,567 Equity Shares of face value of Rs. 2 each"),
            (50, 90, "Equity Shares outstanding prior to and after the Offer"), (330, 90, "9,876,543 Equity Shares of face value"),
            (50, 120, "Our Company will not receive any portion of the proceeds from the Offer.")]
    r = view(run(client, make(page)), 200)
    v = r["appraisal"]
    assert fact(v, "CAP.PRE_ISSUE_SHARES", "-")["raw"] == "9,876,543"
    assert fact(v, "ISSUE.OFS_SHARES", "-")["raw"] == "1,234,567"
    assert fact(v, "ISSUE.FRESH_AMOUNT", "-") is None  # one statement is not enough, so a person decides
    assert any("no proceeds" in n for n in r["summary"]["skipped"])


def test_years_printed_on_different_lines(client):
    page = [(50, 40, "Restated Consolidated Statement of Profit and Loss"), (50, 55, "(Rs. in million)"),
            *column(270, "months ended", "June 30, 2026"), *column(350, "year ended", "March 31,", "2026"),
            *column(415, "year ended", "March 31, 2025"), *column(495, "year ended", "March 31,", "2024"),
            *line(150, "Revenue from operations", "11.00", "50.00", "40.00", "30.00", xs=(315, 375, 445, 512))]
    v = view(run(client, make(page)), 200)["appraisal"]
    assert raws(v, "FIN.REV_OPS") == {"FY2026": "50.00", "FY2025": "40.00", "FY2024": "30.00"}


@pytest.mark.parametrize("who, told", [("Our Company", True), ("The members of our Promoter Group", False)])
def test_only_the_company_itself_getting_no_proceeds_is_reported(client, who, told):
    r = view(run(client, make([(50, 60, f"{who} will not receive any proceeds from the Offer.")])), 200)
    assert any("no proceeds" in n for n in r["summary"]["skipped"]) == told


def test_proceeds_of_the_offer_for_sale_are_not_the_whole_offer(client):
    r = view(run(client, make([(50, 60, "Our Company will not receive any proceeds from the Offer for Sale.")])), 200)
    assert not any("no proceeds" in n for n in r["summary"]["skipped"])


def test_footnote_mark_joined_to_the_words(client):
    page = [(50, 60, "Offer for Sale(2)"), (260, 60, "Up to 12,34,567 Equity Shares of face value of Rs. 10 each")]
    assert fact(view(run(client, make(page)), 200)["appraisal"], "ISSUE.OFS_SHARES", "-")["raw"] == "12,34,567"


THREE = [(50, 55, "(Rs. in million)"), (360, 100, "Fiscal 2026"), (430, 100, "Fiscal 2025"), (500, 100, "Fiscal 2024")]


@pytest.mark.parametrize("label", ["Restated Profit for the period / year after tax [A]", "PROFIT/(LOSS) FOR THE PERIOD"])
def test_other_wordings_of_profit(client, label):
    page = [(50, 40, "Restated Statement of Profit and Loss"), *THREE,
            *line(130, label, "5.00", "4.00", "(3.00)", xs=(360, 430, 500)),
            *line(150, "Depreciation and amortisation", "31", "March", "2025", xs=(360, 430, 500))]
    r = view(run(client, make(page)), 200)
    assert raws(r["appraisal"], "FIN.PAT") == {"FY2026": "5.00", "FY2025": "4.00", "FY2024": "(3.00)"}
    assert raws(r["appraisal"], "FIN.DA") == {}


def test_borrowings_in_two_parts_are_added_up_for_a_person_to_check(client):
    xs = (360, 430, 500)
    page = [(50, 40, "Restated Statement of Assets and Liabilities"), *THREE,
            *line(130, "(i) Borrowings", "5.00", "4.00", "3.00", xs=xs), *line(170, "(i) Borrowings", "0.50", "0.40", "0.30", xs=xs)]
    r = view(run(client, make(page)), 200)
    assert raws(r["appraisal"], "FIN.BORROWINGS") == {"FY2026": "5.50", "FY2025": "4.40", "FY2024": "3.30"}
    f = fact(r["appraisal"], "FIN.BORROWINGS", "FY2026")
    assert f["status"] == "PROPOSED" and "5.00 + 0.50" in f["row_label"], "the app worked it out, so a person checks it"


def test_borrowings_of_another_company_do_not_replace_the_two_parts(client):
    """A subsidiary's own table can print a total. The balance sheet decides, and the difference is told."""
    xs = (360, 430, 500)
    sheet = [(50, 40, "Restated Statement of Assets and Liabilities"), *THREE,
             *line(130, "(i) Borrowings", "5.00", "4.00", "3.00", xs=xs), *line(170, "(i) Borrowings", "0.50", "0.40", "0.30", xs=xs)]
    other = [(50, 40, "Our subsidiary"), *THREE, *line(130, "Total borrowings", "2.00", "1.00", "0.90", xs=xs)]
    r = view(run(client, book(other, sheet)), 200)
    assert raws(r["appraisal"], "FIN.BORROWINGS") == {"FY2026": "5.50", "FY2025": "4.40", "FY2024": "3.30"}
    assert fact(r["appraisal"], "FIN.BORROWINGS", "FY2026")["status"] == "PROPOSED"
    assert any("page 1 shows another total" in n for n in r["summary"]["skipped"])


def letter(total, third="3,00,000"):
    rows = [("1.", "Fund One", "5,00,000", "50.00%", "100.00", "5,00,00,000.00"), ("2.", "Fund Two", "2,00,000", "20.00%", "100.00", "2,00,00,000.00"),
            ("3.", "Insurer One", third, "30.00%", "100.00", "3,00,00,000.00")]
    items = [(x, 200 + 25 * i, t) for i, row in enumerate(rows) for x, t in zip((50, 80, 200, 290, 360, 430), row)]
    return items + [(50, 300, "TOTAL"), (200, 300, total), (290, 300, "100.00%"), (360, 300, "10,00,00,000.00"),
                    (50, 340, "7,00,000 Equity Shares (i.e. 70.00% of the total) were allocated to 2 domestic Mutual Funds"),
                    (50, 355, "applied through a total of 3 schemes."),
                    (50, 385, "1."), (80, 385, "Fund One"), (200, 385, "5,00,000"), (290, 385, "50.00%"), (360, 385, "100.00"), (430, 385, "5,00,00,000.00")]


def test_anchor_table_is_used_only_when_it_adds_up(client):
    r = run(client, make(letter("10,00,000")), kind="Anchor letter").json()
    v = r["appraisal"]
    got = {c: fact(v, f"ANCHOR.{c}")["raw"] for c in ("SHARES", "TOP_SHARES", "PRICE", "MF_SHARES", "MF_SCHEMES")}
    assert got == {"SHARES": "10,00,000", "TOP_SHARES": "5,00,000", "PRICE": "100.00", "MF_SHARES": "7,00,000", "MF_SCHEMES": "3"}
    assert any("3 rows add up" in n for n in r["summary"]["skipped"])


@pytest.mark.parametrize("page", [letter("9,00,000"), letter("10,00,000", third="2,00,000")])
def test_anchor_table_that_does_not_add_up_is_refused(client, page):
    r = run(client, make(page), kind="Anchor letter").json()
    assert fact(r["appraisal"], "ANCHOR.SHARES") is None and any("was not used" in n for n in r["summary"]["skipped"])


def test_months_after_the_last_full_year_are_kept_apart(client):
    got = facts(client, [(150, 86, "Three months ended"), (170, 100, "June 30, 2026"), (270, 86, "Three months ended"), (290, 100, "June 30, 2025"),
                         (400, 86, "Year ended"), (395, 100, "March 31, 2026"), (50, 130, "Profit before tax"),
                         (200, 130, "(12.00)"), (320, 130, "9.00"), (425, 130, "80.00")])
    assert got == {("INTERIM.PBT", "-"): "(12.00)", ("FIN.PBT", "FY2026"): "80.00", ("INTERIM.PERIOD", "-"): "Three months ended June 30, 2026"}


def test_profit_before_exceptional_items_is_its_own_row(client):
    got = facts(client, [*YEARS, (50, 125, "Profit / (Loss) before exceptional"), (50, 138, "items and tax"), (300, 138, "90.00"), (390, 138, "75.00"),
                         (50, 160, "Exceptional items"), (300, 160, "10.00"), (390, 160, "-"),
                         (50, 180, "Profit before tax"), (300, 180, "80.00"), (390, 180, "75.00")])
    assert got == {("FIN.PBEI", "FY2026"): "90.00", ("FIN.PBEI", "FY2025"): "75.00", ("FIN.PBT", "FY2026"): "80.00", ("FIN.PBT", "FY2025"): "75.00"}


PEER_TABLE = [(50, 60, "Comparison with listed industry peers"), (300, 80, "EPS"), (300, 92, "(Diluted)"), (380, 80, "P/E"), (430, 80, "RoNW"), (500, 80, "NAV"),
              (50, 120, "X Limited"), (305, 120, "5.00"), (380, 120, "[\u25cf]"), (430, 120, "9.00%"), (500, 120, "50.00"),
              (50, 145, "Alpha Glass Ltd.*"), (305, 145, "4.00"), (380, 145, "30.00"), (430, 145, "11.50%"), (500, 145, "40.00"),
              (50, 170, "Beta Glass Limited"), (305, 170, "(2.00)"), (380, 170, "NA"), (430, 170, "(3.00%)"), (500, 170, "20.00"), (50, 200, "Source: filings")]


def test_peer_table(client):
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, text in PEER_TABLE:
        page.insert_htmlbox(pymupdf.Rect(x, y - 10, x + 200, y + 8), text)
    v = view(run(client, doc.tobytes()), 200)["appraisal"]
    got = {(f["code"][5:], f["period"]): f["current"]["display"] for f in v["facts"] if f["current"]}
    assert got == {("NAME", "PEER1"): "Alpha Glass Ltd.", ("EPS", "PEER1"): "\u20b94.00", ("PE", "PEER1"): "30.00x", ("PE", "PEER2"): "Not applicable", ("RONW", "PEER1"): "11.50%", ("NAV", "PEER1"): "\u20b940.00",
                   ("NAME", "PEER2"): "Beta Glass Limited", ("EPS", "PEER2"): "\u20b9-2.00", ("RONW", "PEER2"): "-3.00%", ("NAV", "PEER2"): "\u20b920.00"}
