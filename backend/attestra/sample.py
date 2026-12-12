"""A fictional company with round numbers. Nothing here describes a real issuer."""
import pymupdf

from . import ledger, pages
from .fields import FIELDS, PROPOSAL

LATEST_FY = 2026
FILENAME = "Sample prospectus (fictional).pdf"
_YEARLY = {  # in crore, latest year first
    "FIN.REV_OPS": (500, 400, 320), "FIN.OTHER_INCOME": (10, 8, 5), "FIN.PBT": (80, 60, 40),
    "FIN.FIN_COST": (10, 12, 12), "FIN.DA": (20, 18, 15), "FIN.PAT": (60, 45, 30),
    "FIN.TOTAL_EQUITY": (300, 240, 195), "FIN.BORROWINGS": (90, 100, 110), "FIN.CASH": (30, 25, 20),
}
_ISSUE = {
    "PRICE.LOWER": ("475", "UNITS"), "PRICE.UPPER": ("500", "UNITS"), "ISSUE.LOT_SIZE": ("30", "UNITS"),
    "ISSUE.FRESH_AMOUNT": ("200", "CRORE"), "CAP.PRE_ISSUE_SHARES": ("5,00,00,000", "UNITS"),
    "CAP.PROMOTER_POST_SHARES": ("3,50,00,000", "UNITS"), "RATING.GRADE": ("BBB+", "UNITS"),
    "RATING.OUTLOOK": ("STABLE", "UNITS"),
}
_BANK = {
    "ISSUER.INDUSTRY": ("Sample industry", "UNITS"), "ISSUER.GROUP": ("Sample group", "UNITS"),
    "BANK.EXISTING_SHARES": ("0", "UNITS"), "CME.INDUSTRY_EXPOSURE": ("25", "CRORE"),
    "CME.GROUP_EXPOSURE": ("10", "CRORE"), "CME.ISSUER_EXPOSURE": ("0", "CRORE"),
    "CME.ANNUAL_UTILISED": ("100", "CRORE"), "CME.TOTAL_EXPOSURE": ("300", "CRORE"),
}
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
    for title, rows in (("Issue details", _ISSUE), ("Sample bank exposure summary", _BANK)):
        p = page(title, "Amounts in crore. Prices in rupees.")
        for r, (code, (raw, _)) in enumerate(rows.items()):
            p.insert_text((50, 140 + r * 28), FIELDS[code].label, fontsize=11)
            spots[(code, "-")] = right(p, 540, 140 + r * 28, raw)
    return doc.tobytes(), spots


def load(s, actor, pending=True, proposal=None):
    a = ledger.create_appraisal(s, "Sample Optics Limited (fictional)", LATEST_FY, actor, is_sample=True)
    data, spots = _pdf()
    doc = ledger.add_document(s, a, actor, FILENAME, "RHP", data)
    pdf = ledger.open_document(s, doc)
    rows = [(c, f"FY{LATEST_FY - i}", str(x), "CRORE") for c, xs in _YEARLY.items() for i, x in enumerate(xs)]
    rows += [(c, "-", raw, scale) for c, (raw, scale) in (_ISSUE | _BANK).items()]
    for code, period, raw, scale in rows:
        number, x, y = spots[(code, period)]
        words = pdf.words(number)
        row = [w for w in words if w.y0 <= y <= w.y1 and w.x0 > 0.4]  # the value column, however many words it has
        if period != "-":
            row = [w for w in row if w.x0 <= x <= w.x1]
        found = pages.pick(words, [row[0].x0, row[0].y0, row[-1].x1, row[-1].y1])
        v = ledger.propose(s, a, actor, code, period, raw, scale, page=number, row_label=found["row_label"],
                           column_header=found["column_header"] if period != "-" else "",
                           document_id=doc.id, box=found["box"])
        if not (pending and (code, period) == PENDING):
            ledger.decide(s, a, actor, v.id, True)
    if proposal:
        v = ledger.propose(s, a, actor, PROPOSAL, "-", proposal, "CRORE", reason="Sample proposal")
        ledger.decide(s, a, actor, v.id, True)
    return a
