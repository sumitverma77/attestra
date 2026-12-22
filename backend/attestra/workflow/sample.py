"""A fictional company with round numbers. Nothing here describes a real issuer."""
import pymupdf

from ..core.fields import FIELDS, PROPOSAL, SUBSCRIPTION
from ..documents import finder, pages
from ..documents import passages as reader
from ..outputs import note
from ..store import ledger, passages
from . import cases

LATEST_FY = 2026
FILENAME = "Sample prospectus (fictional).pdf"
_YEARLY = {  # in crore, latest year first
    "FIN.REV_OPS": (500, 400, 320), "FIN.OTHER_INCOME": (10, 8, 5), "FIN.PBEI": (80, 60, 40), "FIN.PBT": (80, 60, 40),
    "FIN.FIN_COST": (10, 12, 12), "FIN.DA": (20, 18, 15), "FIN.PAT": (60, 45, 30),
    "FIN.TOTAL_EQUITY": (300, 240, 195), "FIN.BORROWINGS": (90, 100, 110), "FIN.CASH": (30, 25, 20), "FIN.CFO": (55, 40, 28),
}
_ISSUE = {
    "PRICE.LOWER": ("475", "UNITS"), "PRICE.UPPER": ("500", "UNITS"), "ISSUE.LOT_SIZE": ("30", "UNITS"),
    "ISSUE.FRESH_AMOUNT": ("200", "CRORE"), "CAP.PRE_ISSUE_SHARES": ("5,00,00,000", "UNITS"),
    "CAP.PROMOTER_POST_SHARES": ("3,50,00,000", "UNITS"),
    "CAP.LOCKED_IN_SHARES": ("54,00,000", "UNITS"), "RATING.GRADE": ("BBB+", "UNITS"),
    "RATING.OUTLOOK": ("STABLE", "UNITS"),
}
_COMPANY = {
    "ISSUE.SEGMENT": ("MAINBOARD", "UNITS"), "ISSUE.OPEN_DATE": ("Sample opening date", "UNITS"),
    "ISSUE.CLOSE_DATE": ("Sample closing date", "UNITS"), "ISSUE.OFS_SHARES": ("10,00,000", "UNITS"),
    "ISSUE.LEAD_MANAGERS": ("Sample Capital Advisors", "UNITS"), "ISSUE.OBJECTS": ("New sample factory", "UNITS"),
    "ISSUER.PROMOTERS": ("Sample Family Trust", "UNITS"),
    "ISSUER.BOARD": ("Sample Chair and Sample Director", "UNITS"), "FIN.CONTINGENT": ("12", "CRORE"),
    "ISSUE.EXCHANGES": ("Sample Exchange", "UNITS"), "ISSUE.REGISTRAR": ("Sample Registry", "UNITS"),
    "ANCHOR.SHARES": ("12,00,000", "UNITS"),
    "ANCHOR.PRICE": ("500", "UNITS"), "ANCHOR.TOP_NAME": ("Sample Growth Fund", "UNITS"),
    "ANCHOR.TOP_SHARES": ("3,00,000", "UNITS"), "ANCHOR.MF_SHARES": ("4,80,000", "UNITS"),
    "ANCHOR.TOP5_SHARES": ("7,20,000", "UNITS"), "ANCHOR.TOP10_SHARES": ("9,60,000", "UNITS"),
    "ANCHOR.INSURANCE_SHARES": ("1,20,000", "UNITS"), "ANCHOR.MF_SCHEMES": ("6", "UNITS"),
    "MARKET.SUBSCRIPTION": ("2.5", "UNITS"), "MARKET.PEER_PE": ("40", "UNITS"),
    "MARKET.GMP": ("50", "UNITS"), "MARKET.GMP_DATE": ("Sample date", "UNITS"),
    "RATING.AGENCY": ("Sample Ratings", "UNITS"), "RATING.DATE": ("Sample rating date", "UNITS"),
}
_TEXTS = (  # headings in their own paragraphs, as an offer document prints them; the last value is the gap above
    ("Internal Risk Factors", 24), ("1. We depend on a few large customers.", 24), ("Sample explanation of the first risk.", 24),
    ("2. We import key raw materials.", 24), ("Sample explanation of the second risk.", 24),
    ("3. Our working capital needs are high.", 24), ("Sample explanation of the third risk.", 24),
    ("Our Business", 40), ("Overview", 24), ("We are a maker of sample optical parts.", 24), ("Sample explanation of the business.", 24),
    ("OUR STRATEGIES", 24), ("Open a new sample factory", 24), ("Sample explanation of the first strategy, in a longer line.", 24),
)
_SHORT = {"We import key raw materials.": "Key raw materials are imported."}  # one item in the analyst's own words
_BANK = {
    "ISSUER.INDUSTRY": ("Sample industry", "UNITS"), "ISSUER.GROUP": ("Sample group", "UNITS"),
    "BANK.EXISTING_SHARES": ("0", "UNITS"), "CME.INDUSTRY_EXPOSURE": ("25", "CRORE"),
    "CME.GROUP_EXPOSURE": ("10", "CRORE"), "CME.ISSUER_EXPOSURE": ("0", "CRORE"),
    "CME.ANNUAL_UTILISED": ("100", "CRORE"), "CME.TOTAL_EXPOSURE": ("300", "CRORE"),
    "CME.ALL_FORMS": ("400", "CRORE"), "BANK.NET_WORTH": ("5,000", "CRORE"), "BANK.CAPITAL_RESERVES": ("5,200", "CRORE"),
}
_SINCE = {"INTERIM.PERIOD": ("Three months after the year end", "UNITS"), "INTERIM.REV_OPS": ("130", "CRORE"),
          "INTERIM.PBT": ("22", "CRORE"), "INTERIM.PAT": ("16", "CRORE")}
_PEERS = {"PEER.NAME": ("Sample Lens Limited", "Sample Prism Limited", "Sample Mirror Limited"),
          "PEER.PE": ("36", "40", "46"), "PEER.EPS": ("12", "15", "9"), "PEER.RONW": ("14", "18", "11"), "PEER.NAV": ("86", "83", "82")}
_CONDITIONS = {code: ("YES", "UNITS") for code in ("COND.TRACK_RECORD", "COND.NO_LEGAL", "COND.NO_DEFAULT", "COND.LISTING")}
_JUDGEMENTS = {"COND.NO_CONFLICT": "YES", "ISSUER.TECH_LED": "NO"}  # the bank's own, so a reason instead of a page
PENDING = ("FIN.PAT", f"FY{LATEST_FY}")  # left unverified so its effect on the checks can be seen


def _pdf():
    """Draw the sample document. Returns its bytes and, per fact, the page and a point on the value."""
    doc, spots = pymupdf.open(), {}

    def page(title, note):
        p = doc.new_page(width=595, height=842)
        p.insert_text((50, 40), "SAMPLE DATA. Fictional company, not a real document.", fontsize=9, color=(0.7, 0, 0))
        p.insert_text((50, 80), title, fontsize=15, fontname="hebo")
        p.insert_text((50, 100), note, fontsize=10, fontname="heit")
        return p

    def right(p, x, y, text, font="helv"):
        p.insert_text((x - pymupdf.get_text_length(text, font, 11), y), text, fontsize=11, fontname=font)
        return len(doc), (x - 2) / 595, (y - 4) / 842

    p = page("Summary of restated consolidated financial information", "(Rs. in crore)")
    columns = (350, 445, 540)
    p.insert_text((50, 140), "Particulars", fontsize=11, fontname="hebo")
    for i, x in enumerate(columns):
        right(p, x, 140, f"Fiscal {LATEST_FY - i}", "hebo")
    p.draw_line((50, 148), (545, 148))
    for r, (code, values) in enumerate(_YEARLY.items()):
        y = 172 + r * 26
        p.insert_text((50, y), FIELDS[code].label, fontsize=11)
        for i, (x, value) in enumerate(zip(columns, values)):
            spots[(code, f"FY{LATEST_FY - i}")] = right(p, x, y, str(value))
    p = page("Listed peers", "Prices in rupees. Returns in percent.")
    for r, (code, values) in enumerate(_PEERS.items()):
        for i, value in enumerate(values):
            y = 140 + (i * 5 + r) * 24
            p.insert_text((50, y), FIELDS[code].label, fontsize=11)
            spots[(code, f"PEER{i + 1}")] = right(p, 540, y, value)
    for title, rows in (("Since the last full year", _SINCE), ("Issue details", _ISSUE), ("Company, anchor and market details", _COMPANY), ("Sample bank exposure summary", _BANK), ("Sample conditions checklist", _CONDITIONS)):
        p = page(title, "Amounts in crore. Prices in rupees.")
        step = min(28, 680 // len(rows))
        for r, (code, (raw, _)) in enumerate(rows.items()):
            p.insert_text((50, 140 + r * step), FIELDS[code].label, fontsize=11)
            spots[(code, "-")] = right(p, 540, 140 + r * step, raw)
    p, y = page("Risks and business", "Sample text."), 116
    for line, gap in _TEXTS:
        y += gap
        p.insert_text((50, y), line, fontsize=11)
    return doc.tobytes(), spots


def load(s, actor, pending=True, proposal=None):
    a = ledger.create_appraisal(s, "Sample Optics Limited (fictional)", LATEST_FY, actor, is_sample=True)
    data, spots = _pdf()
    doc = ledger.add_document(s, a, actor, FILENAME, "RHP", data,
                              owner="Sample Optics Limited (fictional)", edition="Sample edition")
    pdf = ledger.open_document(s, doc)
    rows = [(c, f"FY{LATEST_FY - i}", str(x), "CRORE") for c, xs in _YEARLY.items() for i, x in enumerate(xs)]
    rows += [(c, "-", raw, scale) for c, (raw, scale) in (_SINCE | _ISSUE | _COMPANY | _BANK | _CONDITIONS).items()]
    rows += [(c, f"PEER{i + 1}", raw, "UNITS") for c, xs in _PEERS.items() for i, raw in enumerate(xs)]
    for code, period, raw, scale in rows:
        number, x, y = spots[(code, period)]
        words = pdf.words(number)
        row = [w for w in words if w.y0 <= y <= w.y1 and w.x0 > 0.5]  # the value column
        if period.startswith("FY"):
            row = [w for w in row if w.x0 <= x <= w.x1]
        found = pages.pick(words, [row[0].x0, row[0].y0, row[-1].x1, row[-1].y1])
        v = ledger.propose(s, a, actor, code, period, raw, scale, page=number, row_label=found["row_label"],
                           column_header=found["column_header"] if period.startswith("FY") else "",
                           document_id=doc.id, box=found["box"])
        if not (pending and (code, period) == PENDING):
            ledger.decide(s, a, actor, v.id, True)
    for code, raw in _JUDGEMENTS.items():
        v = ledger.propose(s, a, actor, code, "-", raw, reason="Sample answer")
        ledger.decide(s, a, actor, v.id, True)
    texts, _ = reader.read(doc.kind, [(n, pdf.words(n)) for n in range(1, doc.page_count + 1)])
    passages.store(s, a, actor, doc, texts, finder.NAME)
    for i in passages.load(s, a.id):
        passages.save(s, a, actor, i.passage.id, "VERIFIED", _SHORT.get(i.passage.text, ""))
    for section, body in (("GROWTH", "A new sample factory is planned, which the offer would fund."),
                          ("STRENGTHS", "Revenue and profit rose in each year shown, and cash exceeds a year of finance costs.")):
        note.save(s, cases.load(s, a), actor, section, body)
    if proposal:
        for code, raw, scale in ((PROPOSAL, proposal, "CRORE"), (SUBSCRIPTION, "2", "UNITS")):
            v = ledger.propose(s, a, actor, code, "-", raw, scale, reason="Sample proposal")
            ledger.decide(s, a, actor, v.id, True)
    return a
