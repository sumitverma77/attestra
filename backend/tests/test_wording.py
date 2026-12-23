"""Finding facts printed in sentences, without AI. The companies and names are made up."""
from datetime import datetime, timezone

import pytest
from test_api import fact, view
from test_finder import book, letter, run
from sqlalchemy import text
from test_pages import make

from attestra.documents import pages
from attestra.store import ledger


def prose(text, width=80, y=60):
    """Text set in lines down a page, as an offer document prints it."""
    import textwrap
    return [(50, y + 14 * i, line) for i, line in enumerate(textwrap.wrap(text, width))]


COVER = ("Our Company was originally incorporated as Lumen Private Limited under the Companies Act, 1956, pursuant to a certificate of "
         "incorporation dated March 4, 2001, issued by the RoC. A fresh certificate of incorporation dated May 5, 2025 was issued. "
         "Registered Office: 12 Lake Road, Pune 411 001, Maharashtra, India Corporate Office: 9 Hill Road, Mumbai 400 001, Maharashtra, India "
         "The face value of the Equity Shares is Rs.5 each. The Equity Shares are proposed to be listed on the Stock Exchanges, being "
         "BSE Limited (BSE) and National Stock Exchange of India Limited (NSE).")
TERMS = ("Promoters The Promoters of our Company, being, Asha Rao and Vikram Sen. For further details, see page 9 "
         "Registrar to the Offer / Registrar Bright Registry Services Limited Retail Individual Investors Individual Bidders "
         "Book Running Lead Managers / BRLMs The book running lead managers to the Offer, being First Capital Limited (formerly known as "
         "Old Capital Limited), Second Markets Limited and Third & Sons Securities Limited Broker Centres Centres notified "
         "Bid / Offer Opening Date The date on which bids start being Thursday, October 15, 2026, which shall be notified. "
         "Bid / Offer Closing Date The date after which no bids are taken, being Monday, October 19, 2026, which shall be notified.")


def text_of(client, *pages, kind="RHP"):
    r = view(run(client, book(*pages), kind=kind), 200)
    return {f["code"]: f["current"]["raw"] for f in r["appraisal"]["facts"] if f["current"] and f["period"] == "-"}, r


def test_details_of_the_offer(client):
    got, r = text_of(client, prose(COVER), prose(TERMS))
    assert got == {
        "ISSUER.INCORPORATED": "March 4, 2001", "ISSUER.REG_OFFICE": "12 Lake Road, Pune 411 001, Maharashtra, India",
        "ISSUE.FACE_VALUE": "5", "ISSUE.EXCHANGES": "BSE Limited (BSE) and National Stock Exchange of India Limited",
        "ISSUER.PROMOTERS": "Asha Rao and Vikram Sen", "ISSUE.REGISTRAR": "Bright Registry Services Limited",
        "ISSUE.LEAD_MANAGERS": "First Capital Limited (formerly known as Old Capital Limited), Second Markets Limited and Third & Sons Securities Limited",
        "ISSUE.OPEN_DATE": "October 15, 2026", "ISSUE.CLOSE_DATE": "October 19, 2026", "COND.LISTING": "YES"}
    registrar = fact(r["appraisal"], "ISSUE.REGISTRAR")
    assert registrar["status"] == "VERIFIED" and registrar["evidence"]["box"] and registrar["page"] == 2


@pytest.mark.parametrize("text", [
    "The Registrar to the Offer shall send the letters. Our bankers are Some Bank Limited.",
    "The book running lead managers to the Offer will not accept any bids.",
    "Bid / Offer Opening Date The date on which bids start being [*], which shall be notified.",
    "Commencement of trading shall be within three Working Days of the Offer closing."])
def test_wording_without_a_value_gives_nothing(client, text):
    assert text_of(client, prose(text))[0] == {}


def test_a_long_list_of_promoters_is_kept_whole(client):
    names = ", ".join(f"Asha Rao {x}" for x in "ABCDEFGHIJKLMNOPQRSTUVWXYZ") + " and Vikram Sen"
    got, _ = text_of(client, prose(f"Promoters The Promoters of our Company, being, {names}. For further details, see page 9"))
    assert got["ISSUER.PROMOTERS"] == names and len(names) > 250


def test_contingent_liabilities_and_promoter_shares(client):
    page = [*prose("SUMMARY OF CONTINGENT LIABILITIES A summary is set forth below: (in Rs. millions)"), (50, 120, "Bank guarantee"), (300, 120, "45.50"),
            (50, 140, "Total"), (300, 140, "45.50"), (50, 160, "Notes: none")]
    held = [(50, 60, "(A) Promoters and Promoter Group"), (250, 60, "4"), (280, 60, "1,06,42,300"), (360, 60, "-"), (380, 60, "1,06,42,300"), (460, 60, "18.57")]
    got, r = text_of(client, page, held)
    assert got == {"FIN.CONTINGENT": "45.50", "CAP.PROMOTER_PRE_SHARES": "1,06,42,300"}
    assert fact(r["appraisal"], "FIN.CONTINGENT")["display"] == "₹4.55 cr"


def test_diluted_earnings_per_share(client):
    got = view(run(client, make([(50, 50, "Restated Consolidated Statement of Profit and Loss"), (290, 100, "Fiscal 2026"), (380, 100, "Fiscal 2025"),
                                 (470, 100, "Fiscal 2024"), (50, 130, "Diluted earnings per share (in Rs.)"), (300, 130, "8.88"), (390, 130, "12.70"),
                                 (480, 130, "(1.63)")])), 200)["appraisal"]
    assert [fact(got, "FIN.EPS_DILUTED", y)["raw"] for y in ("FY2026", "FY2025", "FY2024")] == ["8.88", "12.70", "(1.63)"]


def test_exchange_page_agrees_with_the_offer_document(client):
    """The two documents write the dates differently. That is not a conflict."""
    r = view(run(client, book(prose(TERMS))), 200)["appraisal"]
    page = "Issue Period 15-Oct-2026 to 20-Oct-2026 Face Value Rs. 5 per Equity Share Name of the Registrar Bright Registry Services Limited Address"
    v = view(client.post(f"/api/appraisals/{r['id']}/documents", content=make(prose(page)),
                         params={"filename": "nse.pdf", "kind": "NSE data", "as_of": datetime.now(timezone.utc).isoformat()}))
    doc = next(d for d in v["documents"] if d["filename"] == "nse.pdf")
    v = view(client.post(f"/api/appraisals/{v['id']}/documents/{doc['id']}/find"), 200)["appraisal"]
    kinds = {c["code"]: c["kind"] for c in v["conflicts"]}
    assert (kinds["ISSUE.OPEN_DATE"], kinds["ISSUE.REGISTRAR"], kinds["ISSUE.CLOSE_DATE"]) == ("EQUIVALENT", "EQUIVALENT", "MATERIAL")


RATED = ("Rating Rationale August 14, 2026 | Mumbai Lumen Limited Rating Action Long Term Rating Crisil BBB+/Stable (Assigned) RBI "
         "Short Term Rating Crisil A2 (Assigned) RBI Crisil Ratings has assigned its ratings.")


@pytest.mark.parametrize("other, kind", [("Crisil Ratings Limited", "EQUIVALENT"), ("CRISIL Ratings Ltd.", "EQUIVALENT"),
                                         ("Crisil Ratings Private Limited", "MATERIAL"), ("Crisil Limited", "MATERIAL"),
                                         ("ICRA Limited", "MATERIAL")])
def test_the_legal_ending_of_a_company_name_is_not_a_conflict(client, other, kind):
    a = text_of(client, prose(RATED), kind="Rating rationale")[1]["appraisal"]
    v = view(client.post(f"/api/appraisals/{a['id']}/second-sources", json={"code": "RATING.AGENCY", "period": "-", "raw": other, "scale": "UNITS",
                                                                         "source": "Offer document", "page": 1, "row_label": "x"}))
    c = next(c for c in v["conflicts"] if c["code"] == "RATING.AGENCY")
    assert (c["kind"], c["open"]) == (kind, kind != "EQUIVALENT")


def anchors(*shares):
    total = sum(shares)
    rows = [(f"{i + 1}.", f"Fund {chr(65 + i)}", f"{n:,}", f"{n * 100 / total:.2f}%", "10.00", f"{n * 10:,}.00") for i, n in enumerate(shares)]
    items = [(x, 100 + 20 * i, t) for i, row in enumerate(rows) for x, t in zip((50, 80, 200, 290, 360, 430), row)]
    return [*items, (50, 500, "TOTAL"), (200, 500, f"{total:,}"), (290, 500, "100.00%")]


def test_anchor_sums_and_names(client):
    got, r = text_of(client, anchors(600, 500, 400, 300, 200, 100), kind="Anchor letter")
    assert (got["ANCHOR.TOP_NAME"], got["ANCHOR.TOP5_SHARES"]) == ("Fund A", "2,000") and "ANCHOR.TOP10_SHARES" not in got
    five = fact(r["appraisal"], "ANCHOR.TOP5_SHARES")
    assert five["row_label"] == "Calculated: 600 + 500 + 400 + 300 + 200 (rows 1, 2, 3, 4, 5 of the anchor table)" and five["confidence"][1]["text"] == "Calculation recorded" and not (five["evidence"] or {}).get("box")


def test_names_are_found_again_on_the_page_they_run_onto():
    word = lambda x, y, text: pages.Word(x, y, x + 0.05, y + 0.01, text)
    page = [word(0.1, 0.1, "Fund"), word(0.16, 0.1, "Beta"), word(0.5, 0.1, "500"),
            word(0.1, 0.2, "Fund"), word(0.16, 0.2, "A"), word(0.22, 0.2, "-"), word(0.5, 0.2, "700"), word(0.1, 0.215, "Growth")]
    assert pages.places(page, ["Fund A - Growth", "Fund Z", "Fund 500"]) == [[0.1, 0.2, pytest.approx(0.21), pytest.approx(0.225)]]


def test_equal_anchor_rows_are_shown_as_a_product(client):
    _, r = text_of(client, anchors(500, 500, 500, 300, 200, 100), kind="Anchor letter")
    assert fact(r["appraisal"], "ANCHOR.TOP5_SHARES")["row_label"].startswith("Calculated: 3 × 500 + 300 + 200 (rows")


def test_tied_anchors_are_all_named(client):
    got, r = text_of(client, anchors(500, 500, 300), kind="Anchor letter")
    assert got["ANCHOR.TOP_NAME"] == "Fund A; Fund B (2 tied)" and placed(r, "ANCHOR.TOP_NAME")


def test_tied_anchors_on_two_pages_say_where_each_is(client):
    rows = anchors(500, 300, 500)
    third = [r for r in rows if r[1] == 140]
    got, r = text_of(client, [x for x in rows if x[1] < 140], third + [x for x in rows if x[1] > 140], kind="Anchor letter")
    top = fact(r["appraisal"], "ANCHOR.TOP_NAME")
    assert top["raw"] == "Fund A; Fund C (2 tied)" and top["evidence"]["box"] and top["row_label"].endswith("1 on page 1, 1 on page 2")


def test_a_table_that_does_not_add_up_gives_no_sums(client):
    got, _ = text_of(client, letter("9,00,000"), kind="Anchor letter")
    assert not {"ANCHOR.TOP_NAME", "ANCHOR.TOP5_SHARES"} & set(got)


def test_rating_rationale(client):
    page = ("Rating Rationale August 14, 2026 | Mumbai Lumen Limited Rating Action Long Term Rating Crisil BBB+/Stable (Assigned) RBI "
            "Short Term Rating Crisil A2 (Assigned) RBI Crisil Ratings has assigned its ratings.")
    got, _ = text_of(client, prose(page), kind="Rating rationale")
    assert got == {"RATING.AGENCY": "Crisil Ratings", "RATING.DATE": "August 14, 2026", "RATING.GRADE": "BBB+", "RATING.OUTLOOK": "STABLE"}


def test_category_split_needs_all_three(client):
    qib = "not more than 50% of the Net Offer shall be available for allocation to Qualified Institutional Buyers. "
    nib = "Further, not less than 15% of the Net Offer shall be available to Non-Institutional Bidders "
    retail = "and not less than 35% of the Net Offer shall be available to Retail Individual Bidders."
    assert text_of(client, prose(qib + nib + retail))[0]["ISSUE.RESERVATION"] == \
        "QIB not more than 50%; Non-institutional not less than 15%; Retail not less than 35%"
    assert "ISSUE.RESERVATION" not in text_of(client, prose(qib + retail))[0]


def test_promoter_shares_after_an_offer_for_sale(client):
    sellers = [(50, 60, "A Rao Promoter Selling Shareholder Up to 1,000,000 Equity Shares"),
               (50, 80, "B LLP Promoter Group Selling Shareholder Up to 200,000 Equity Shares"),
               (50, 100, "C Fund Investor Selling Shareholder Up to 900,000 Equity Shares")]
    held = [(50, 60, "(A) Promoters and Promoter Group"), (250, 60, "4"), (280, 60, "5,000,000"), (360, 60, "-"), (380, 60, "5,000,000"), (460, 60, "50.00")]
    got, r = text_of(client, sellers, held)
    assert got["CAP.PROMOTER_POST_SHARES"] == "38,00,000"
    assert "1,000,000 + 200,000" in fact(r["appraisal"], "CAP.PROMOTER_POST_SHARES")["row_label"]
    blank = [*sellers[:1], (50, 80, "B LLP Promoter Group Selling Shareholder Up to [●] Equity Shares")]
    assert "CAP.PROMOTER_POST_SHARES" not in text_of(client, blank, held)[0], "a sale without a share count leaves the sum unknown"
    assert "CAP.PROMOTER_POST_SHARES" not in text_of(client, held)[0], "nothing is assumed when no promoter is named as a seller"


def placed(r, code):
    return bool(fact(r["appraisal"], code)["evidence"]["box"])


def test_values_joined_from_one_page_are_matched_on_it(client):
    table = [(50, 40, "Our Board comprises the following Directors:"), (60, 70, "Name"), (200, 70, "Designation"), (330, 70, "DIN"),
             (50, 90, "Asha"), (200, 90, "Chairperson"), (330, 90, "01234567"), (50, 104, "Rao*"),
             (50, 130, "Vikram Sen"), (200, 130, "Director"), (330, 130, "07654321")]
    split = ("not more than 50% of the Net Offer shall be available to Qualified Institutional Buyers, not less than 15% of the Net Offer to "
             "Non-Institutional Bidders and not less than 35% of the Net Offer to Retail Individual Bidders.")
    got, r = text_of(client, table, prose(split))
    assert got["ISSUER.BOARD"] == "Asha Rao, Vikram Sen" and placed(r, "ISSUER.BOARD") and placed(r, "ISSUE.RESERVATION")


def test_reading_again_adds_a_missing_place_to_an_unverified_value(client, url, monkeypatch):
    monkeypatch.setattr("attestra.workflow.proof.settle", lambda *x: {})
    table = [(50, 40, "Our Board comprises the following Directors:"), (60, 70, "Name"), (200, 70, "Designation"), (330, 70, "DIN"),
             (50, 90, "Asha Rao"), (200, 90, "Chairperson"), (330, 90, "01234567")]
    a = text_of(client, table)[1]["appraisal"]
    engine = ledger.connect(url)
    with engine.begin() as c:  # as stored before places were kept
        c.execute(text("UPDATE evidence SET box = NULL"))
    engine.dispose()
    again = lambda: view(client.post(f"/api/appraisals/{a['id']}/documents/{a['documents'][0]['id']}/find"), 200)
    r = again()
    assert placed(r, "ISSUER.BOARD") and fact(r["appraisal"], "ISSUER.BOARD")["version_no"] == 2
    assert fact(again()["appraisal"], "ISSUER.BOARD")["version_no"] == 2


def test_directors_table_over_two_pages(client):
    head = lambda y: [(60, y, "Name"), (200, y, "Designation"), (330, y, "DIN"), (430, y, "Address")]
    first = [(50, 40, "Our Board comprises the following Directors:"), *head(70), (50, 90, "Asha"), (200, 90, "Chairperson"), (330, 90, "01234567"),
             (430, 90, "1 Lake Road"), (50, 104, "Rao*"), (50, 130, "Vikram Sen"), (200, 130, "Director"), (330, 130, "07654321")]
    second = [*head(40), (50, 60, "Meera Iyer"), (200, 60, "Director"), (330, 60, "02345678"), (50, 110, "*Appointed as a nominee")]
    got, r = text_of(client, first, second)
    assert got["ISSUER.BOARD"] == "Asha Rao, Vikram Sen, Meera Iyer" and placed(r, "ISSUER.BOARD")  # marked where the table starts
    assert fact(r["appraisal"], "ISSUER.BOARD")["row_label"].endswith("2 on page 1, 1 on page 2")


def test_peer_average_and_listing_segment(client):
    assert text_of(client, prose("Particulars P/E Ratio Highest 90.10 Lowest 45.70 Average 81.62 As certified"))[0] == {"MARKET.PEER_PE": "81.62"}


def test_only_our_own_code_can_give_a_worked_value():
    """An AI answer is read as places on a page, so a value it adds is dropped."""
    from attestra.ai.claude import Findings
    from attestra.documents.suggest import Worked
    item = Findings.model_validate({"items": [{"code": "ANCHOR.TOP5_SHARES", "period": "-", "page": 1, "word": None, "quote": None,
                                               "raw": "9", "row_label": "x"}]}).items[0]
    assert not isinstance(item, Worked)


@pytest.mark.parametrize("line, grade, outlook", [
    ("CARE BBB+; Stable", "BBB+", "STABLE"), ("[ICRA]AA- (Positive); assigned", "AA-", "POSITIVE"),
    ("IND A/Stable", "A", "STABLE"), ("Crisil A+ / Negative (Downgraded from Crisil AA/Stable)", "A+", "NEGATIVE")])
def test_ratings_as_each_agency_prints_them(client, line, grade, outlook):
    got, _ = text_of(client, prose(f"Press Release July 3, 2025 Long term facilities {line} Short term facilities A1"), kind="Rating rationale")
    assert (got["RATING.GRADE"], got["RATING.OUTLOOK"], got["RATING.DATE"]) == (grade, outlook, "July 3, 2025")


def test_a_rating_of_someone_else_is_passed_over(client):
    page = "Long term CARE BBB+; Stable. Its customers include Big Limited (rated CARE AA; Stable)."
    assert text_of(client, prose(page), kind="Rating rationale")[0]["RATING.GRADE"] == "BBB+"


def test_two_different_ratings_are_left_to_the_analyst(client):
    got, r = text_of(client, prose("Long term CARE BBB+; Stable. The parent has a rating of CARE AA; Stable."), kind="Rating rationale")
    assert "RATING.GRADE" not in got and "More than one long-term rating" in " ".join(r["summary"]["skipped"])


@pytest.mark.parametrize("line, date", [
    ("Commencement of trading of the Equity Shares on the Stock Exchanges On or about Friday, October 23, 2026", "October 23, 2026"),
    ("Commencement of trading of the Equity Shares on the Stock Exchanges Onor about Friday.October23.2026 Submission", "October 23, 2026"),
    ("Commencement of trading on the Stock Exchanges On or about Friday, October 43, 2026", None),
    ("Commencement of trading on the Stock Exchanges On or about [●]", None)])
def test_listing_date_in_an_advertisement(client, line, date):
    assert text_of(client, prose(line), kind="Price band advertisement")[0].get("ISSUE.LISTING_DATE") == date


def test_category_split_when_most_goes_to_institutions(client):
    page = ("not less than 75% of the Net Issue shall be allotted to QIBs, not more than 15% of the Net Issue to Non-Institutional Bidders "
            "and not more than 10% of the Net Issue to Retail Individual Bidders.")
    assert text_of(client, prose(page))[0]["ISSUE.RESERVATION"] == \
        "QIB not less than 75%; Non-institutional not more than 15%; Retail not more than 10%"


COVER_OFS = ("DETAILS OF THE OFFER TO PUBLIC TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE TOTAL OFFER SIZE Offer for Sale Not applicable "
             "Up to 1,234,567 Equity Shares")
NO_MONEY = "Our Company will not receive any portion of the proceeds from the Offer."


def fresh(client, *pages):
    r = view(run(client, book(*pages), kind="RHP"), 200)
    f = fact(r["appraisal"], "ISSUE.FRESH_AMOUNT")
    return f and (f["status"], f["display"]), r


def test_an_offer_for_sale_only_marks_the_fresh_issue_not_applicable(client):
    got, r = fresh(client, prose(COVER_OFS), prose(NO_MONEY))
    reason = fact(r["appraisal"], "ISSUE.FRESH_AMOUNT")["reason"]
    assert got == ("NOT_APPLICABLE", "₹0.00 cr") and "page 1" in reason and "page 2" in reason and fact(r["appraisal"], "ISSUE.FRESH_AMOUNT")["page"] == 1
    assert fact(r["appraisal"], "ISSUE.FRESH_AMOUNT")["evidence"]["box"], "the words are marked on the page"
    assert any("marked not applicable" in n for n in r["summary"]["skipped"]), "the analyst is told"


@pytest.mark.parametrize("pages", [
    [COVER_OFS], [NO_MONEY],  # one statement only
    [COVER_OFS, NO_MONEY, "The Net Proceeds of the Fresh Issue will be used for new machines."],  # another page disagrees
    ["TYPE FRESH ISSUE SIZE OFFER FOR SALE SIZE Fresh Issue and Offer for Sale Up to [●] Equity Shares", "Our Company will not receive any proceeds from the Offer for Sale."]])
def test_the_fresh_issue_is_left_open_when_it_is_not_certain(client, pages):
    assert not fresh(client, *map(prose, pages))[0]


def test_fresh_issue_amount(client):
    page = "The Offer comprises a Fresh Issue of up to [●] Equity Shares aggregating up to Rs. 2,000.00 million and an Offer for Sale of up to 500,000 Equity Shares aggregating up to Rs. 900.00 million."
    assert fresh(client, prose(page))[0] == ("PROPOSED", "₹200.00 cr")
    other = "The Fresh Issue of up to [●] Equity Shares aggregating up to Rs. 2,500.00 million is planned."
    assert not fresh(client, prose(page), prose(other))[0], "two amounts are not chosen between"
    only_ofs = "The Offer comprises a Fresh Issue of up to [●] Equity Shares and an Offer for Sale aggregating up to Rs. 900.00 million."
    assert not fresh(client, prose(only_ofs))[0], "the amount belongs to the offer for sale"


def test_a_value_already_there_is_not_replaced(client):
    r = view(run(client, book(prose("The Offer comprises a Fresh Issue of up to [●] Equity Shares aggregating up to Rs. 2,000.00 million.")), kind="RHP"), 200)
    a = r["appraisal"]["id"]
    v = view(client.post(f"/api/appraisals/{a}/documents", params={"filename": "later.pdf", "kind": "Other"}, content=book(prose(COVER_OFS), prose(NO_MONEY))))
    doc = next(d["id"] for d in v["documents"] if d["filename"] == "later.pdf")
    r = view(client.post(f"/api/appraisals/{a}/documents/{doc}/find"), 200)
    assert fact(r["appraisal"], "ISSUE.FRESH_AMOUNT")["raw"] == "2,000.00"
    assert any("left as it is" in n for n in r["summary"]["skipped"])


def current(r, code):
    return fact(r["appraisal"], code)


@pytest.mark.parametrize("rule, segment", [("Regulation 6(1)", "MAINBOARD"), ("Regulation 6(2)", "MAINBOARD"), ("Regulation 229(2)", "SME")])
def test_segment_comes_from_the_rule_the_offer_uses(client, rule, segment):
    got, r = text_of(client, prose(f"The Offer is being made in terms of {rule} of the SEBI ICDR Regulations through the book building process."))
    assert got["ISSUE.SEGMENT"] == segment and current(r, "ISSUE.SEGMENT")["status"] == "VERIFIED"


def test_segment_is_left_open_when_both_rules_are_named(client):
    page = "Made under Regulation 6(1) of the SEBI ICDR Regulations. Made under Regulation 229(1) of the SEBI ICDR Regulations."
    assert "ISSUE.SEGMENT" not in text_of(client, prose(page))[0]


def test_default_statement_is_suggested_and_waits_for_a_person(client):
    got, r = text_of(client, prose("None of our Company, our Promoters or Directors is a Wilful Defaulter or a Fraudulent Borrower."))
    f = current(r, "COND.NO_DEFAULT")
    assert got["COND.NO_DEFAULT"] == "YES" and f["status"] == "PROPOSED" and f["page"] == 1
    assert "COND.NO_DEFAULT" not in text_of(client, prose("One of our Directors was a Wilful Defaulter in the past."))[0]


def test_cases_against_the_company_are_pointed_out_not_answered(client):
    got, r = text_of(client, prose("Outstanding litigation Company Against our Company Nil 3 1 N.A. 2 45.10 By our Company Nil Nil Nil N.A. Nil Nil"))
    assert "COND.NO_LEGAL" not in got
    assert any("Nil 3 1 N.A. 2 45.10" in x for x in r["summary"]["skipped"])


def directors(y, *rows, head=True):
    top = [(110, y, "Name"), (250, y, "Designation"), (400, y, "DIN")] if head else []
    return top + [x for n, (name, post, din) in enumerate(rows) for x in ((50, y + 20 + 20 * n, name), (220, y + 20 + 20 * n, post), (390, y + 20 + 20 * n, din))]


def test_directors_with_centred_headings_and_a_second_page(client):
    first = [(50, 40, "Details of our Board as on the date of this document"),
             *directors(60, ("Asha Rao", "Managing Director", "01234567"), ("Vikram Sen", "Whole-time Director", "07654321"))]
    second = directors(40, ("Nila Das", "Independent Director", "01112223"))
    assert text_of(client, first, second)[0]["ISSUER.BOARD"] == "Asha Rao, Vikram Sen, Nila Das"
    assert text_of(client, first, directors(40, ("Nila Das", "Independent Director", "01112223"), head=False))[0]["ISSUER.BOARD"].endswith("Nila Das")


def test_directors_are_left_out_when_a_row_names_no_post(client):
    page = directors(60, ("Asha Rao", "Managing Director", "01234567"), ("Vikram Sen", "Mumbai", "07654321"))
    assert "ISSUER.BOARD" not in text_of(client, page)[0]


def test_objects_with_an_amount_beside_wrapped_text(client):
    page = [(50, 40, "Utilisation of Net Proceeds"), (50, 60, "Particulars"), (400, 60, "Amount (Rs. in million)"),
            (50, 90, "1."), (70, 90, "Repayment of borrowings availed by our"), (70, 104, "Company from banks"), (420, 97, "650.00"),
            (50, 124, "2."), (70, 124, "Funding a new plant"), (420, 124, "350.00"),
            (50, 144, "3."), (70, 144, "General corporate purposes(1)"), (430, 144, "[*]"), (50, 164, "Total"), (430, 164, "[*]")]
    page = [(x, y, s.replace("[*]", "120.00")) for x, y, s in page]
    assert text_of(client, page)[0]["ISSUE.OBJECTS"] == \
        "Repayment of borrowings availed by our Company from banks; Funding a new plant; General corporate purposes"


def test_objects_of_an_offer_for_sale(client):
    page = "The objects of the Offer are to (i) achieve the benefits of listing; and (ii) carry out the Offer for Sale by the sellers. Further text."
    assert text_of(client, prose(page))[0]["ISSUE.OBJECTS"] == \
        "(i) achieve the benefits of listing; and (ii) carry out the Offer for Sale by the sellers"


def test_promoter_shares_must_add_up(client):
    page = ("Promoters 1. Asha Rao 4,000,000 40.00 Total (A) 4,000,000 40.00 Promoter Group 1. Nila Rao 500,000 5.00 Total (B) 500,000 5.00 "
            "Total (A+B) {} 45.00")
    assert text_of(client, prose(page.format("4,500,000")))[0]["CAP.PROMOTER_PRE_SHARES"] == "4,500,000"
    assert "CAP.PROMOTER_PRE_SHARES" not in text_of(client, prose(page.format("4,600,000")))[0]


def test_no_contingent_liabilities(client):
    _, r = text_of(client, prose("As at March 31, 2026 our Company did not have any contingent liabilities requiring disclosure."))
    assert current(r, "FIN.CONTINGENT")["status"] == "NOT_APPLICABLE"


def test_a_rating_in_the_prospectus_waits_for_a_person(client):
    got, r = text_of(client, prose("Long-term rating of our bank facilities: CRISIL BBB+/Stable as of June 1, 2026."))
    assert got["RATING.GRADE"] == "BBB+" and current(r, "RATING.GRADE")["status"] == "PROPOSED"


DESK = ("BOOK RUNNING LEAD MANAGERS NAME CONTACT PERSON TELEPHONE AND E-MAIL First Capital Limited Asha Rao Telephone: +91 22 6630 3030 "
        "E-mail: a@first.example {} Vikram Sen Telephone: +91 22 4325 2183 E-mail: b@second.example REGISTRAR TO THE OFFER")


def test_lead_managers_from_the_contact_table(client):
    assert text_of(client, prose(DESK.format("Second Markets Limited")))[0]["ISSUE.LEAD_MANAGERS"] == "First Capital Limited, Second Markets Limited"


def test_a_list_of_lead_managers_that_is_cut_short_is_not_used(client):
    short = "Book Running Lead Managers The book running lead managers to the Offer, being First Capital Limited and Second Bank. Broker Centres"
    got, r = text_of(client, prose(DESK.format("Second Bank")), prose(short))
    assert "ISSUE.LEAD_MANAGERS" not in got and any("lead manager" in x for x in r["summary"]["skipped"])


def test_lead_managers_named_differently_wait_for_a_person(client):
    other = "The book running lead managers to the Offer, being Third Securities Limited. Broker Centres"
    _, r = text_of(client, prose(DESK.format("Second Markets Limited")), prose(other))
    assert current(r, "ISSUE.LEAD_MANAGERS")["status"] == "PROPOSED"
