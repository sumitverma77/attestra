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
    assert (f["display"], f["status"], f["actor"]) == ("₹-45.00 cr", "PROPOSED", "Table reader")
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


@pytest.mark.parametrize("text", ["Price Band: ₹475 to ₹500 per Equity Share", "Price band of Rs. 475 per Equity Share to Rs. 500 per Equity Share"])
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
