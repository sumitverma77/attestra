"""Excel outputs. Inputs are values with citations; every calculation is a live formula."""
import json
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from ..core.calc import BY_CODE, to_excel
from ..core.fields import FIELDS, OWN, expected_slots
from ..store.passages import KINDS
from ..store.ledger import confidentiality

FORMATS = {"INR": "#,##0.00", "INR_PER_SHARE": "#,##0.00", "SHARES": "#,##0", "FRACTION": "0.00%", "X": '0.00"x"', "COUNT": "#,##0", "PERCENT": '0.00"%"'}
UNITS = {"INR": "₹", "INR_PER_SHARE": "₹ per share", "SHARES": "shares", "FRACTION": "%", "X": "times", "COUNT": "number", "PERCENT": "%"}
HEAD, FILL = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="14213A")
ENTER = PatternFill("solid", fgColor="FFF2CC")  # the bank's own assumptions, typed in by staff
SUBSCRIPTIONS = (25, 50, 75, 100, 150, 200)


def _text(cell, value):
    """Source text must never run as a formula."""
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"


def _banner(case):
    state = "APPROVED" if case.state == "APPROVED" else "DRAFT, not approved"
    return f"{case.a.company} | Version {case.version_no}, {state}" + (" | SAMPLE DATA" if case.a.is_sample else "")


def _sheet(wb, case, title, headers, widths, rows=()):
    ws = wb.create_sheet(title)
    _text(ws["A1"], _banner(case))
    ws["A1"].font = Font(bold=True)
    ws.append(headers)
    for cell, width in zip(ws[2], widths):
        cell.font, cell.fill = HEAD, FILL
        ws.column_dimensions[cell.column_letter].width = width
    ws.freeze_panes = "A3"
    for i, row in enumerate(rows, 3):
        for n, x in enumerate(row, 1):
            _text(ws.cell(i, n), x)
            ws.cell(i, n).alignment = Alignment(wrap_text=True, vertical="top")
    return ws


def page_check(case, v) -> str | None:
    if v.code in OWN or v.status == "NOT_APPLICABLE":
        return None
    e = case.evidence.get(v.id)
    if not e:
        return "Typed reference, no file"
    if not e.box:
        return "Page linked, not matched"
    return "Matched on scanned text" if (e.document_id, v.page) in case.scanned else "Matched on the page"


def score(case, v) -> str | None:
    """Source checks passed, such as '4 of 5'."""
    from ..workflow.cases import confidence
    found = confidence(case, v)
    return f"{sum(c['ok'] for c in found)} of {len(found)}" if found else None


def _save(wb, case, audit_hash) -> bytes:
    wb.properties.description = f"Audit hash {audit_hash}"
    wb.calculation.fullCalcOnLoad = True
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def _exceptions(wb, case, problems):
    _sheet(wb, case, "Exceptions", ["Severity", "Type", "Detail", "Stops submission"], [12, 26, 100, 18],
           [[e["severity"], e["kind"].replace("_", " "), e["detail"], "Yes" if e["blocks"] else "No"] for e in problems])


def _audit(wb, case):
    rows, last = [], {}
    for e in case.events:
        p = json.loads(e.payload)
        slot = (p.get("code"), p.get("period"))
        value = f"{p['raw']} {p['scale'].lower()}" if p.get("raw") and p.get("scale") not in (None, "UNITS") else p.get("raw")
        before = last.get(slot) if p.get("code") else None
        rows.append([e.seq, e.created_at, e.actor, e.action.replace("_", " ").lower(),
                     " ".join(x for x in slot if x and x != "-") or p.get("section") or p.get("filename") or "",
                     p.get("source"), p.get("page"), before, value, p.get("reason"), p.get("version"), e.hash])
        if p.get("code"):
            last[slot] = value
    _sheet(wb, case, "Audit trail", ["No.", "Time (UTC)", "Person", "Action", "Item", "Source", "Page", "Original value",
                                     "New value", "Reason", "Version", "Hash"],
           [7, 26, 24, 24, 30, 34, 7, 22, 22, 50, 9, 68], rows)


def _meta(case, d):
    m = case.metas.get(d.id)
    return m.owner if m else "", m.edition if m else "", confidentiality(d, m).lower()


def exception_report(case, problems, audit_hash) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    _exceptions(wb, case, problems)
    _audit(wb, case)
    return _save(wb, case, audit_hash)


def _ipo_sheets(wb, case, cells):
    """The bank's own IPO Summary and IPO working layouts, as live formulas over the cited inputs and calculations."""
    first = wb.sheetnames.index("Cover")

    def ref(kind, code, case_="UPPER"):
        key = ("fact", code, "-") if kind == "fact" else ("calc", code, "-", case_)
        return cells.get(key)

    def put(ws, row, label, value, fmt=None, note=None, enter=False, literal=False):
        """Formulas are only ever Attestra's own; text from a document or a person is written as text."""
        _text(ws.cell(row, 1), label)
        c = ws.cell(row, 2)
        if isinstance(value, str) and value.startswith("=") and not literal:
            c.value = value
        elif value is None:
            c.value = None
        else:
            _text(c, value)
        if fmt:
            c.number_format = FORMATS.get(fmt, fmt)
        if enter:
            c.fill = ENTER
        if note:
            _text(ws.cell(row, 3), note)
        return f"$B${row}"

    def link(r, fallback="n/a"):
        return f'=IFERROR(IF({r}="","not available",{r}),"{fallback}")' if r else fallback

    ws = wb.create_sheet("IPO Summary", first)
    _text(ws["A1"], _banner(case))
    ws["A1"].font = Font(bold=True)
    for col, w in zip("ABCDEF", (44, 22, 60, 16, 16, 16)):
        ws.column_dimensions[col].width = w
    r = 3
    rows = [("Company", case.a.company, None), ("Issue size at the upper band", link(ref("calc", "ISSUE_SIZE")), "INR"),
            ("Issue size at the lower band", link(ref("calc", "ISSUE_SIZE", "LOWER")), "INR"),
            ("Fresh issue amount", link(ref("fact", "ISSUE.FRESH_AMOUNT")), "INR"),
            ("Offer for sale shares", link(ref("fact", "ISSUE.OFS_SHARES")), "SHARES"),
            ("Issue opens", link(ref("fact", "ISSUE.OPEN_DATE")), None), ("Issue closes", link(ref("fact", "ISSUE.CLOSE_DATE")), None),
            ("Tentative listing date", link(ref("fact", "ISSUE.LISTING_DATE")), None),
            ("Listing", link(ref("fact", "ISSUE.EXCHANGES")), None)]
    at = {}
    for label, value, fmt in rows:
        at[label] = put(ws, r, label, value, fmt, literal=label == "Company")
        r += 1
    r += 1
    for label, value, fmt in [("Lower band", link(ref("fact", "PRICE.LOWER")), "INR_PER_SHARE"),
                              ("Upper band", link(ref("fact", "PRICE.UPPER")), "INR_PER_SHARE"),
                              ("EPS (latest year, post-issue shares)", link(ref("calc", "EPS_POST")), "INR_PER_SHARE"),
                              ("P/E at the upper band", link(ref("calc", "PE_POST")), "X"),
                              ("P/E at the lower band", link(ref("calc", "PE_POST", "LOWER")), "X"),
                              ("Face value", link(ref("fact", "ISSUE.FACE_VALUE")), "INR_PER_SHARE"),
                              ("Lot size", link(ref("fact", "ISSUE.LOT_SIZE")), "SHARES"),
                              ("Grey market premium (unofficial)", link(ref("fact", "MARKET.GMP")), "INR_PER_SHARE"),
                              ("Price / book at the upper band", link(ref("calc", "P_B_POST")), "X")]:
        at[label] = put(ws, r, label, value, fmt)
        r += 1
    at["GMP %"] = put(ws, r, "Grey market premium as % of the upper band", f'=IFERROR({at["Grey market premium (unofficial)"]}/{at["Upper band"]},"n/a")', "FRACTION")
    r += 2
    _text(ws.cell(r, 1), "Category split (enter the shares of the issue from the prospectus)")
    ws.cell(r, 1).font = Font(bold=True)
    for c, h in zip("BCD", ("Share of issue", "Shares", "Amount at the upper band")):
        _text(ws[f"{c}{r}"], h)
        ws[f"{c}{r}"].font = Font(bold=True)
    r += 1
    issue_shares = f'IFERROR({at["Offer for sale shares"]},0)+IFERROR({ref("calc", "FRESH_SHARES") or 0},0)'
    at["Issue shares"] = put(ws, r, "Issue size (equity shares)", f"={issue_shares}", "SHARES")
    r += 1
    split = {}
    for label in ("QIB (including anchor)", "of which anchor (share of QIB)", "Non-institutional", "Retail", "Employee reservation"):
        split[label] = r
        put(ws, r, label, None, "FRACTION", enter=True)
        base = f"$B${split['QIB (including anchor)']}*" if label.startswith("of which") else ""
        ws.cell(r, 3).value = f'=IF($B${r}="","",ROUND({at["Issue shares"]}*{base}$B${r},0))'
        ws.cell(r, 3).number_format = FORMATS["SHARES"]
        ws.cell(r, 4).value = f'=IF($C${r}="","",$C${r}*{at["Upper band"]})'
        ws.cell(r, 4).number_format = FORMATS["INR"]
        r += 1
    a = split["of which anchor (share of QIB)"]
    at["Full book"] = put(ws, r, "Full book size (issue less anchor) at the upper band",
                          f'=IFERROR({at["Issue size at the upper band"]}-N($D${a}),"n/a")', "INR")
    r += 2
    pre, post, fv = ref("fact", "CAP.PRE_ISSUE_SHARES"), ref("calc", "POST_ISSUE_SHARES"), at["Face value"]
    for label, value, fmt in [("Pre-issue equity shares", link(pre), "SHARES"), ("Post-issue equity shares", link(post), "SHARES"),
                              ("Post-issue market cap at the upper band", link(ref("calc", "POST_ISSUE_MCAP")), "INR")]:
        at[label] = put(ws, r, label, value, fmt)
        r += 1
    for label, x in (("Pre-issue share capital", "Pre-issue equity shares"), ("Post-issue share capital", "Post-issue equity shares")):
        at[label] = put(ws, r, label, f'=IFERROR({at[x]}*{fv},"n/a")', "INR")
        r += 1
    for pct in (1, 5, 30):
        put(ws, r, f"{pct}% of post-issue capital (face value)", f'=IFERROR({at["Post-issue share capital"]}*{pct}/100,"n/a")', "INR",
            note=f'=IFERROR(ROUND({at["Post-issue equity shares"]}*{pct}/100,0)&" shares","")')
        r += 1
    r += 1
    app = put(ws, r, "Application amount", link(ref("fact", "PROP.APPLICATION_AMOUNT")), "INR")
    r += 1
    put(ws, r, "Shares applied for at the upper band", f'=IFERROR(ROUNDDOWN({app}/{at["Upper band"]}/{at["Lot size"]},0)*{at["Lot size"]},"n/a")', "SHARES")
    r += 2
    for c, h in zip("ABCD", ("Expected subscription (times)", "Allotment amount", "Shares allotted", "% of post-issue shares")):
        _text(ws[f"{c}{r}"], h)
        ws[f"{c}{r}"].font = Font(bold=True)
    r += 1
    for x in SUBSCRIPTIONS:
        ws.cell(r, 1).value = x
        ws.cell(r, 2).value, ws.cell(r, 2).number_format = f'=IFERROR({app}/$A{r},"n/a")', FORMATS["INR"]
        ws.cell(r, 3).value = f'=IFERROR(ROUNDDOWN($B{r}/{at["Upper band"]}/{at["Lot size"]},0)*{at["Lot size"]},"n/a")'
        ws.cell(r, 3).number_format = FORMATS["SHARES"]
        ws.cell(r, 4).value, ws.cell(r, 4).number_format = f'=IFERROR($C{r}/{at["Post-issue equity shares"]},"n/a")', "0.0000%"
        r += 1

    w = wb.create_sheet("IPO working", first + 1)
    _text(w["A1"], _banner(case))
    w["A1"].font = Font(bold=True)
    for col, width in zip("ABCDEFGHI", (40, 18, 18, 18, 18, 18, 18, 18, 18)):
        w.column_dimensions[col].width = width
    S = "'IPO Summary'!"
    inp = {}
    r = 3
    for label, value, fmt, enter in [("Application amount", f"={S}{app}", "INR", False),
                                     ("Bid margin (share of the application blocked)", None, "FRACTION", True),
                                     ("Cost of borrowing (yearly)", None, "FRACTION", True),
                                     ("Fixed deposit rate (yearly), for comparison", None, "FRACTION", True),
                                     ("Days the money is blocked", None, "#,##0", True),
                                     ("Upper band", f"={S}{at['Upper band']}", "INR_PER_SHARE", False),
                                     ("Lot size", f"={S}{at['Lot size']}", "SHARES", False),
                                     ("Expected listing premium per share", f"={S}{at['Grey market premium (unofficial)']}", "INR_PER_SHARE", True)]:
        inp[label] = put(w, r, label, value, fmt, enter=enter)
        r += 1
    _text(w.cell(r, 1), "Yellow cells are the bank's own assumptions. The listing premium starts as the unofficial grey market premium; replace it with the desk's view.")
    r += 1
    cost = put(w, r, "Cost of funds", f'=IF(OR({inp["Bid margin (share of the application blocked)"]}="",{inp["Cost of borrowing (yearly)"]}="",{inp["Days the money is blocked"]}=""),"enter the yellow cells",'
               f'{inp["Application amount"]}*{inp["Bid margin (share of the application blocked)"]}*{inp["Cost of borrowing (yearly)"]}*{inp["Days the money is blocked"]}/365)', "INR")
    r += 2
    heads = ["Subscription (times)", "Allotment amount", "Shares allotted", "Allotted value", "Expected listing price",
             "Listing gain", "Net return after cost of funds", "Annualised return"]
    for c, h in enumerate(heads, 1):
        _text(w.cell(r, c), h)
        w.cell(r, c).font, w.cell(r, c).fill = HEAD, FILL
    r += 1
    up, lot, prem = inp["Upper band"], inp["Lot size"], inp["Expected listing premium per share"]
    for x in SUBSCRIPTIONS:
        f = {2: f'=IFERROR({inp["Application amount"]}/$A{r},"n/a")', 3: f'=IFERROR(ROUNDDOWN($B{r}/{up}/{lot},0)*{lot},"n/a")',
             4: f'=IFERROR($C{r}*{up},"n/a")', 5: f'=IFERROR({up}+{prem},"n/a")', 6: f'=IFERROR($C{r}*{prem},"n/a")',
             7: f'=IFERROR($F{r}-{cost},"n/a")',
             8: f'=IFERROR($G{r}/{inp["Application amount"]}*365/{inp["Days the money is blocked"]},"n/a")'}
        w.cell(r, 1).value = x
        for c, formula in f.items():
            w.cell(r, c).value = formula
            w.cell(r, c).number_format = {3: FORMATS["SHARES"], 8: "0.00%"}.get(c, FORMATS["INR"])
        r += 1


def build(case, problems, audit_hash, wb=None) -> bytes:
    """Adds the standard sheets to a new workbook, or after the sheets of the bank's own template."""
    if wb is None:
        wb = Workbook()
        wb.remove(wb.active)
    pack = case.pack
    _sheet(wb, case, "Cover", ["Item", "Detail"], [28, 90], [
        ["Company", case.a.company], ["Version", f"{case.version_no}, {case.state.lower()}"],
        ["Policy", f"{pack['name']} {pack['version']}" + ("" if pack["confirmed"] else ", not confirmed")],
        ["Policy source", pack["source"]], ["Policy result", case.head["headline"].replace("_", " ")],
        ["Conclusion withheld", "; ".join(case.head["withheld"]) or "No"], ["Audit hash", audit_hash]])

    ws = _sheet(wb, case, "Inputs", ["Field", "Period", "Value", "Unit", "Status", "As printed", "Scale", "Source",
                                     "Page", "Row", "Column", "Reason", "Page check", "Confidence"],
                [38, 9, 22, 12, 16, 18, 10, 34, 7, 34, 14, 30, 24, 14])
    cells = {}
    for i, (code, period) in enumerate(expected_slots(case.a.latest_fy), 3):
        f, v = FIELDS[code], case.facts.get((code, period))
        value = case.values.get((code, period))
        status = "MISSING" if v is None else value.reason or v.status
        row = [f.label, period, None, UNITS.get(f.unit, ""), status.replace("_", " ")]
        row += [v.raw, v.scale, v.source, v.page, v.row_label, v.column_header, v.reason, page_check(case, v), score(case, v)] if v else []
        for c, x in enumerate(row, 1):
            _text(ws.cell(i, c), x)
        if value and value.ok:
            cell = ws.cell(i, 3)
            if value.number is None:
                _text(cell, value.text)
            else:
                number = format(value.number, "f")
                cell.value = float(number) if "." in number else int(number)
                cell.number_format = FORMATS[f.unit]
                cell.font = Font(color="0000FF")
        cells[("fact", code, period)] = f"Inputs!$C${i}"

    ws = _sheet(wb, case, "Calculations", ["Metric", "Period", "Price case", "Value", "Unit", "Status", "Formula", "Note"],
                [34, 9, 12, 22, 12, 18, 46, 46])
    for i, (key, r) in enumerate(case.results.items(), 3):
        d = BY_CODE[r.code]
        cells[("calc", *key)] = f"Calculations!$D${i}"
        for c, x in enumerate([d.label, r.period, r.case, None, UNITS[d.unit], r.status.replace("_", " "), d.expr,
                               r.detail or d.note], 1):
            _text(ws.cell(i, c), x)
        cell = ws.cell(i, 4)
        if r.status == "OK":
            refs = {}
            for n in r.inputs:
                at = cells[(n["kind"], n["code"], n["period"], *([n["case"]] if n["kind"] == "calc" else []))]
                refs[n["name"]] = f"{refs[n['name']]},{at}" if n["name"] in refs else at  # the peers share one name
            cell.value, cell.number_format = to_excel(d.expr, refs), FORMATS[d.unit]
        else:
            _text(cell, "n.m." if r.status in {"NOT_MEANINGFUL", "DIV_BY_ZERO"} else "n/a")
            cell.alignment = Alignment(horizontal="right")

    _ipo_sheets(wb, case, cells)
    _sheet(wb, case, "Business and risks", ["Type", "Text in the note", "Exact text", "Source", "Page", "Status", "Wording", "Decided by"],
           [12, 70, 90, 34, 7, 14, 18, 18],
           [[KINDS[i.passage.kind], i.text if i.verified else "", i.passage.text, i.source, i.passage.page, i.version.status.lower(),
             {"E": "Exact", "AI": "Drafted by AI", "": "Analyst's words"}[i.mark], i.version.actor] for i in case.passages if i.picked])
    _sheet(wb, case, "Policy checks", ["Rule", "Requirement", "Clause", "Status", "Actual", "Headroom", "Explanation",
                                       "Blocked by", "Limit used"], [8, 46, 24, 16, 46, 18, 52, 60, 12],
           [[c.rule_id, c.threshold, pack["rules"][c.rule_id]["clause"] or "Not confirmed", c.status.replace("_", " "),
             c.actual, c.headroom, c.trace, "; ".join(c.blocking), "" if c.used is None else f"{c.used:.1%}"] for c in case.checks])
    _sheet(wb, case, "Conflicts", ["Field", "Period", "Type", "Value in use", "Source in use", "Other value",
                                   "Other source", "Why", "Decision", "Value not used", "Reason", "Decided by"],
           [34, 9, 14, 20, 34, 20, 34, 44, 18, 40, 50, 18],
           [[FIELDS[c.fact.code].label, c.fact.period, c.kind, c.fact.raw, f"{c.fact.source}, p.{c.fact.page}",
             c.alternative.raw, f"{c.alternative.source}, p.{c.alternative.page}", c.reason,
             "Open" if c.open else c.resolution.choice.replace("_", " ").lower() if c.resolution else "Not needed",
             c.resolution.not_used if c.resolution else "", c.resolution.rationale if c.resolution else "", c.resolution.actor if c.resolution else ""]
            for c in case.conflicts])
    _sheet(wb, case, "Documents", ["File", "Type", "Pages", "Taken at", "Uploaded by", "Uploaded at", "SHA-256",
                                   "Document ID", "Source owner", "Version or date", "Confidentiality"],
           [48, 26, 9, 24, 16, 28, 70, 36, 28, 24, 16],
           [[d.filename, d.kind, d.page_count, case.infos[d.id].as_of if d.id in case.infos else None, d.actor,
             d.created_at, d.sha256, d.id, *_meta(case, d)] for d in case.documents])
    _exceptions(wb, case, problems)
    _audit(wb, case)
    return _save(wb, case, audit_hash)
