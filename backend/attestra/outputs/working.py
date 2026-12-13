"""Excel outputs. Inputs are values with citations; every calculation is a live formula."""
import json
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from ..core.calc import BY_CODE, to_excel
from ..core.fields import FIELDS, OWN, expected_slots
from ..store.ledger import confidentiality

FORMATS = {"INR": "#,##0.00", "INR_PER_SHARE": "#,##0.00", "SHARES": "#,##0", "FRACTION": "0.00%", "X": '0.00"x"', "COUNT": "#,##0", "PERCENT": '0.00"%"'}
UNITS = {"INR": "₹", "INR_PER_SHARE": "₹ per share", "SHARES": "shares", "FRACTION": "%", "X": "times", "COUNT": "number", "PERCENT": "%"}
HEAD, FILL = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="14213A")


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
