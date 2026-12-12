"""IPO Working workbook. Inputs are values with citations; every calculation is a live formula."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .calc import BY_CODE, to_excel
from .fields import FIELDS, PROPOSAL, expected_slots
from .policy import PACK

FORMATS = {"INR": "#,##0.00", "INR_PER_SHARE": "#,##0.00", "SHARES": "#,##0", "FRACTION": "0.00%", "X": '0.00"x"'}
UNITS = {"INR": "₹", "INR_PER_SHARE": "₹ per share", "SHARES": "shares", "FRACTION": "%", "X": "times"}
HEAD, FILL = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="14213A")


def _text(cell, value):
    """Source text must never run as a formula."""
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"


def page_check(e) -> str:
    if not e:
        return "Typed reference, no file"
    return "Matched on the page" if e.box else "Page linked, not matched"


def _sheet(wb, title, headers, widths, banner):
    ws = wb.create_sheet(title)
    _text(ws["A1"], banner)
    ws["A1"].font = Font(bold=True)
    ws.append(headers)
    for cell, width in zip(ws[2], widths):
        cell.font, cell.fill = HEAD, FILL
        ws.column_dimensions[cell.column_letter].width = width
    ws.freeze_panes = "A3"
    return ws


def build(appraisal, facts, results, checks, head, audit_hash, evidence=None, documents=()) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    banner = f"{appraisal.company} | DRAFT working, not approved" + (" | SAMPLE DATA" if appraisal.is_sample else "")

    ws = _sheet(wb, "Inputs", ["Field", "Period", "Value", "Unit", "Status", "As printed", "Scale", "Source", "Page",
                               "Row", "Column", "Reason", "Page check"],
                [38, 9, 22, 12, 12, 18, 10, 34, 7, 34, 14, 30, 24], banner)
    cells = {}
    for i, (code, period) in enumerate(expected_slots(appraisal.latest_fy), 3):
        f, v = FIELDS[code], facts.get((code, period))
        row = [f.label, period, None, UNITS.get(f.unit, ""), v.status if v else "MISSING"]
        row += [v.raw, v.scale, v.source, v.page, v.row_label, v.column_header, v.reason,
                v.code != PROPOSAL and page_check((evidence or {}).get(v.id)) or None] if v else []
        for c, x in enumerate(row, 1):
            _text(ws.cell(i, c), x)
        if v and v.status == "VERIFIED":
            cell = ws.cell(i, 3)
            if v.number is None:
                _text(cell, v.raw)
            else:
                cell.value = float(v.number) if "." in v.number else int(v.number)
                cell.number_format = FORMATS[f.unit]
                cell.font = Font(color="0000FF")
        cells[("fact", code, period)] = f"Inputs!$C${i}"

    ws = _sheet(wb, "Calculations", ["Metric", "Period", "Price case", "Value", "Unit", "Status", "Formula", "Note"],
                [34, 9, 12, 22, 12, 18, 46, 46], banner)
    for i, (key, r) in enumerate(results.items(), 3):
        d = BY_CODE[r.code]
        cells[("calc", *key)] = f"Calculations!$D${i}"
        for c, x in enumerate([d.label, r.period, r.case, None, UNITS[d.unit], r.status, d.expr,
                               r.detail or d.note], 1):
            _text(ws.cell(i, c), x)
        cell = ws.cell(i, 4)
        if r.status == "OK":
            refs = {n["name"]: cells[(n["kind"], n["code"], n["period"], *([n["case"]] if n["kind"] == "calc" else []))]
                    for n in r.inputs}
            cell.value, cell.number_format = to_excel(d.expr, refs), FORMATS[d.unit]
        else:
            _text(cell, "n.m." if r.status in {"NOT_MEANINGFUL", "DIV_BY_ZERO"} else "n/a")
            cell.alignment = Alignment(horizontal="right")

    ws = _sheet(wb, "Policy checks", ["Rule", "Requirement", "Status", "Actual", "Headroom", "Explanation", "Blocked by",
                                      "Policy clause"], [8, 46, 16, 46, 18, 52, 60, 22], banner)
    for i, c in enumerate(checks, 3):
        clause = PACK["rules"][c.rule_id]["clause"] or "Not confirmed"
        for n, x in enumerate([c.rule_id, c.threshold, c.status, c.actual, c.headroom, c.trace,
                               "; ".join(c.blocking), clause], 1):
            _text(ws.cell(i, n), x)
            ws.cell(i, n).alignment = Alignment(wrap_text=True, vertical="top")
    docs = _sheet(wb, "Documents", ["File", "Type", "Pages", "SHA-256"], [48, 26, 9, 70], banner)
    for i, d in enumerate(documents, 3):
        for n, x in enumerate([d.filename, d.kind, d.page_count, d.sha256], 1):
            _text(docs.cell(i, n), x)

    end = len(checks) + 4
    _text(ws.cell(end, 1), f"Overall: {head['headline']}" + (
        f". Conclusion withheld: {'; '.join(head['withheld'])}." if head["withheld"] else "."))
    _text(ws.cell(end + 1, 1), f"Rule pack {PACK['name']} {PACK['version']}. {PACK['source']}")
    _text(ws.cell(end + 2, 1), f"Audit hash {audit_hash}")
    wb.calculation.fullCalcOnLoad = True
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
