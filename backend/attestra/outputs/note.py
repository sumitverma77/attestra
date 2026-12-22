"""The IC Note and its number firewall.

Narrative text holds references such as {{FIN.PAT@LATEST}}, never typed numbers. In the Word file every number sits in
a tagged content control that names its source, and the finished file is checked for any number that does not.
"""
import json
import re
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from docx import Document as Word
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from ..core import policy
from ..core.calc import BY_CODE, CASES
from ..core.fields import FIELDS, INTERIM, INTERNAL, MOVED, PEERS, PROPOSAL, when as spoken, years
from ..core.numbers import NUMBER_WORDS, display
from ..store import ledger, passages
from ..store.ledger import Base, LedgerError, new_id, now

TEMPLATE = json.loads((Path(__file__).parents[1] / "data" / "note_template.json").read_text(encoding="utf-8"))
OWN_POSITION = {"PROPOSED_SHARES", "BANK_HOLDING", "FULL_HOLDING", "EXPECTED_ALLOTMENT", "ALLOTTED_SHARES"}  # never sent to the AI
SECTIONS = {t["id"]: t for t in TEMPLATE}
REFERENCE = re.compile(r"\{\{\s*([A-Z0-9_.]+)(?:@([A-Z0-9]+))?\s*\}\}")


class NoteVersion(Base):
    __tablename__ = "note_version"
    __table_args__ = (UniqueConstraint("appraisal_id", "section", "version_no"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    section: Mapped[str] = mapped_column(String(20))
    version_no: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(10))  # HUMAN, AI
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))


ledger.APPEND_ONLY += (NoteVersion,)


def current(s, appraisal_id) -> dict[str, NoteVersion]:
    rows = s.scalars(select(NoteVersion).where(NoteVersion.appraisal_id == appraisal_id)
                     .order_by(NoteVersion.version_no))
    return {n.section: n for n in rows}


def typed_numbers(text: str, latest_fy: int) -> list[str]:
    """Numbers in the text that do not come from a reference. The appraisal's own year labels are allowed."""
    rest = REFERENCE.sub(" ", text)
    for label in years(latest_fy):
        rest = re.sub(rf"\b{label}\b", " ", rest)
    found = [m.group() for m in re.finditer(r"\S+", rest) if any(c.isnumeric() for c in m.group())]
    return found + [m.group() for m in NUMBER_WORDS.finditer(rest)]


def _locate(code, when, latest_fy):
    """Turn a reference into ('fact', code, period), ('calc', code, period, case) or a fixed kind."""
    periods = dict(zip(("LATEST", "PRIOR", "EARLIEST"), years(latest_fy))) | {y: y for y in years(latest_fy)}
    if code == "COMPANY" and not when:
        return ("company",)
    if code == "PERIOD" and when in periods:
        return "period", periods[when]
    if code in FIELDS:
        if FIELDS[code].yearly and when in periods:
            return "fact", code, periods[when]
        if FIELDS[code].peer:
            if when in PEERS:
                return "fact", code, when
        elif not FIELDS[code].yearly and not when:
            return "fact", code, "-"
    d = BY_CODE.get(code[5:]) if code.startswith("CALC.") else None
    if d and d.scope in {"YEAR", "GROWTH"} and when in periods:
        return "calc", d.code, periods[when], "-"
    if d and d.scope == "CASE" and when in CASES:
        return "calc", d.code, "-", when
    if d and d.scope == "ONCE" and not when:
        return "calc", d.code, "-", "-"
    raise LedgerError(f"Unknown reference {{{{{code}{'@' + when if when else ''}}}}}.")


def _picked(case, kind) -> list:
    return [i for i in case.passages if i.passage.kind == kind and i.picked]


def _words_of(case, kind, which) -> dict | None:
    """Picked texts for a reference to a field that has moved. None when nothing is picked, so an older fact still shows."""
    if not (items := _picked(case, kind)):
        return None
    items = items if which is None else items[which:which + 1]
    if not items or not all(i.verified for i in items):
        return {"text": "[not available" + (": unverified]" if items else "]"), "tag": "", "mark": "", "cite": "", "missing": True}
    marks = {i.mark for i in items}
    return {"text": "; ".join(i.text.rstrip(".") for i in items), "tag": f"passage:{items[0].passage.id}",
            "mark": "AI" if "AI" in marks else "E" if marks == {"E"} else "",
            "cite": "; ".join(dict.fromkeys(f"{i.source}, p.{i.passage.page}" for i in items))}


def resolve(case, where) -> dict:
    """The text for a reference, its source tag and, for facts, its citation."""
    kind, *key = where
    if kind == "company":
        return {"text": case.a.company, "tag": "meta:company", "mark": "", "cite": ""}
    if kind == "period":
        return {"text": key[0], "tag": f"period:{key[0]}", "mark": "", "cite": ""}
    if kind == "fact":
        code, period = key
        if code in MOVED and (got := _words_of(case, *MOVED[code])):
            return got
        v, fact = case.values.get((code, period)), case.facts.get((code, period))
        if v is None or not v.ok:
            why = "not applicable" if v and v.reason == "NOT_APPLICABLE" else "not available" + (
                f": {v.reason.lower()}" if v else "")
            return {"text": f"[{why}]", "tag": "", "mark": "", "cite": "", "missing": True}
        text = display(v.number, FIELDS[code].unit) if v.number is not None else v.text
        return {"text": text, "tag": f"fact:{fact.id}", "mark": "E",
                "cite": f"{fact.source}, p.{fact.page}" if fact.page else ""}
    r = case.results.get(tuple(key))
    if r is None or r.status != "OK":
        text = "n.m." if r and r.status in {"NOT_MEANINGFUL", "DIV_BY_ZERO"} else "[not available]"
        return {"text": text, "tag": "", "mark": "", "cite": "", "missing": True}
    return {"text": display(r.value, BY_CODE[r.code].unit), "tag": "calc:" + ":".join(key), "mark": "C", "cite": ""}


def parts(case, body: str) -> list[dict]:
    """Split a narrative into plain text and resolved references."""
    out, at = [], 0
    for m in REFERENCE.finditer(body):
        if m.start() > at:
            out.append({"text": body[at:m.start()]})
        out.append(resolve(case, _locate(m[1], m[2], case.a.latest_fy)) | {"ref": m[0]})
        at = m.end()
    if at < len(body):
        out.append({"text": body[at:]})
    return out


def body_of(case, section_id) -> tuple[str, str, str]:
    n = case.notes.get(section_id)
    return (n.body, n.origin, n.actor) if n else (SECTIONS[section_id]["default"], "TEMPLATE", "")


def _cellv(text, tag="", mark=""):
    return {"text": text, "tag": tag, "mark": mark, "cite": ""}


def tables(case, section) -> list[dict]:
    out = []
    if section.get("facts"):  # label and text side by side, as in the bank's memo layout
        sign = section.get("signatures")
        out.append({"heads": ["Name", "Signature"] if sign else ["Details"], "title": "", "kind": "facts", "rows": [
            {"label": label, "cells": [{"parts": (p := parts(case, text)), "text": "".join(x["text"] for x in p),
                                        "tag": "", "mark": "", "cite": ""}] + ([_cellv("")] if sign else [])}
            for label, text in section["facts"]]})
    interim = case.values.get(("INTERIM.PERIOD", "-")) if section.get("interim") else None
    interim_fact = case.facts.get(("INTERIM.PERIOD", "-")) if interim and interim.ok else None
    kind, rows = section.get("passages"), section["rows"]
    if kind and (items := [i for i in _picked(case, kind) if i.verified]):
        out.append({"heads": ["Details"], "title": "", "kind": "facts", "rows": [
            {"label": f"{passages.KINDS[kind]} {n}", "cells": [_cellv(i.text, f"passage:{i.passage.id}", i.mark)
                                                              | {"cite": f"{i.source}, p.{i.passage.page}"}]} for n, i in enumerate(items, 1)]})
    elif kind and not _picked(case, kind):  # an appraisal from before these had their own area
        old = [c for c, (k, _) in MOVED.items() if k == kind]
        rows = rows + (old if any((c, "-") in case.facts for c in old) else [])
    groups = {}
    for ref in rows:
        d, f = (BY_CODE[ref[5:]], None) if ref.startswith("CALC.") else (None, FIELDS[ref])
        yearly = False
        if d and d.scope == "CASE":
            heads, whens = ("Lower band", "Upper band"), CASES
        elif (d and d.scope in {"YEAR", "GROWTH"}) or (f and f.yearly):
            heads = whens = tuple(years(case.a.latest_fy))
            yearly = True
        else:
            heads, whens = ("Value",), (None,)
        cells = []
        for w in whens:
            where = _locate(ref, w, case.a.latest_fy)
            cells.append(_cellv("n/a") if where[0] == "calc" and where[1:] not in case.results else resolve(case, where))
        if yearly and interim_fact:  # the months since the last full year come first, as in the bank's layout
            heads = (interim.text, *heads)
            cells.insert(0, resolve(case, ("fact", INTERIM[ref], "-")) if ref in INTERIM else _cellv("-"))
        groups.setdefault(heads, []).append({"label": (d or f).label, "cells": cells})
    tags = {interim.text: f"fact:{interim_fact.id}"} if interim_fact else {}
    out += [{"heads": list(h), "title": "", "tags": tags, "rows": rows} for h, rows in groups.items()]
    if section.get("limits") and (limits := _limits_table(case)):
        out.append(limits)
    for spec in section.get("lines", []):
        if lines := _lines_table(case, spec):
            out.append(lines)
    return out + ([peers] if section.get("peers") and (peers := _peer_table(case)) else [])


def _limits_table(case) -> dict | None:
    """Each limit as the bank lays it out: the rule, the amount, what is used, what is left and this application."""
    rules, sme = case.pack["rules"], policy.segment(case.values) == "SME"
    prop = case.values.get((PROPOSAL, "-"))
    rows = []
    for rid, (code, base) in policy.LIMITS.items():
        if rid not in rules:
            continue
        tag = f"policy:{case.pack['id']}#{rid}"
        t, limit = policy.threshold(rules[rid], sme), policy.limit_of(rid, case.values, rules[rid], sme)
        b, cur = case.values.get((base, "-")), case.values.get((code, "-"))
        if t is None:
            narration = policy.NOT_SET
        elif t < 1:
            narration = f"{display(t, 'FRACTION')} of {FIELDS[base].label[0].lower()}{FIELDS[base].label[1:]}" + (
                f" ({display(b.number, 'INR')})" if b and b.ok else "")
        else:
            narration = "Fixed amount"
        used = cur.number if cur and cur.ok else None
        rows.append({"label": rules[rid]["title"], "cells": [
            _cellv(narration, tag), _cellv(display(limit, "INR") if limit is not None else "Not set", tag, "C"),
            _cellv(display(used, "INR") if used is not None else "Not entered", tag, "C"),
            _cellv(display(limit - used, "INR") if limit is not None and used is not None else "-", tag, "C"),
            _cellv(display(prop.number, "INR") if prop and prop.ok else "Not entered", tag, "C")]})
    return {"heads": ["Narration", "Limit", "Current exposure", "Available limit", "Application"], "title": "Limits",
            "rows": rows} if rows else None


_SPLIT = re.compile(r"\s*(?:\||:|\s[-\u2013\u2014]\s)\s*")


def _lines_table(case, spec) -> dict | None:
    """A list kept as one text, one item per line, such as the bank's holdings or the board."""
    v, fact = case.values.get((spec["field"], "-")), case.facts.get((spec["field"], "-"))
    if not v or not v.ok or not v.text:
        return None
    rows = []
    for line in filter(None, (x.strip() for x in v.text.splitlines())):
        bits = _SPLIT.split(line, maxsplit=1)
        rows.append({"label": bits[0], "cells": [_cellv(bits[1] if len(bits) > 1 else "", f"fact:{fact.id}", "E")]})
    return {"heads": spec["heads"], "title": spec["title"], "rows": rows}


def deviation(case) -> str:
    """The sample note's Deviation line. Only a full pass reads as no deviation."""
    open_ = [c for c in case.checks if c.status not in {"PASS", "NOT_APPLICABLE"}]
    if not open_:
        return "No deviation."
    return "Deviations or open checks: " + "; ".join(f"{c.rule_id} {c.status.replace('_', ' ').lower()}" for c in open_) + "."


def _peer_table(case) -> dict | None:
    """The company next to its listed peers."""
    named = [p for p in PEERS if (v := case.values.get(("PEER.NAME", p))) and v.ok]
    if not named:
        return None
    own = (("calc", "EPS_POST", "-", "UPPER"), ("calc", "PE_POST", "-", "UPPER"),
           ("calc", "ROE_AVG", years(case.a.latest_fy)[0], "-"), ("calc", "BOOK_PER_SHARE", "-", "-"))
    rows = [{"label": f"{case.a.company}, at the upper price", "cells": [resolve(case, x) for x in own]}]
    rows += [{"label": case.values[("PEER.NAME", p)].text,
              "cells": [resolve(case, ("fact", c, p)) for c in ("PEER.EPS", "PEER.PE", "PEER.RONW", "PEER.NAV")]} for p in named]
    return {"heads": ["EPS", "P/E", "Return on net worth", "Net asset value per share"], "title": "Peer comparison", "rows": rows}


def needs_text(case, section) -> bool:
    """A required section with nothing in it. Verified items are enough, so no text has to be written for them."""
    return bool(section.get("required")) and not body_of(case, section["id"])[0] and not any(
        i.verified for i in _picked(case, section.get("passages")))


def save(s, case, actor, section_id, body, origin="HUMAN", base_version=0) -> NoteVersion:
    section = SECTIONS.get(section_id)
    if not section:
        raise LedgerError("No such section.")
    body = body.strip()
    parts(case, body)  # refuses unknown references
    if REFERENCE.sub("", body).count("{{"):
        raise LedgerError("A reference is not written correctly. Use the form {{FIN.PAT@LATEST}}.")
    if origin == "AI" and (section.get("human_only") or typed_numbers(body, case.a.latest_fy)):
        raise LedgerError("The draft contained a number without a source, so it was refused. Try again.")
    previous = case.notes.get(section_id)
    if (previous.version_no if previous else 0) != base_version:
        raise ledger.StaleVersion("This section changed since you opened it. Reload and try again.")
    n = NoteVersion(appraisal_id=case.a.id, section=section_id, version_no=base_version + 1, body=body,
                    origin=origin, actor=actor, created_at=now())
    s.add(n)
    s.flush()
    ledger.record(s, case.a.id, actor, "NOTE_SAVED", section=section_id, note_id=n.id, version=n.version_no,
                  origin=origin, body=body)
    return n


def as_json(case) -> list[dict]:
    out = []
    for t in TEMPLATE:
        body, origin, actor = body_of(case, t["id"])
        n = case.notes.get(t["id"])
        out.append({"id": t["id"], "title": t["title"], "body": body, "origin": origin, "actor": actor,
                    "version_no": n.version_no if n else 0, "parts": parts(case, body), "tables": tables(case, t),
                    "typed_numbers": typed_numbers(body, case.a.latest_fy), "checks": t.get("checks", False),
                    "human_only": t.get("human_only", False), "required": needs_text(case, t),
                    "annexure": t.get("annexure", False), "deviation": deviation(case) if t.get("checks") else ""})
    return out


# Word output

COLOURS = {"E": RGBColor(0x1D, 0x4E, 0xD8), "C": RGBColor(0x0F, 0x76, 0x6E), "AI": RGBColor(0x7E, 0x22, 0xCE)}


def _write(p, text, tag="", mark="", bold=False, italic=False, small=False):
    run = p.add_run(text)
    run.bold, run.italic = bold, italic
    if small:
        run.font.size = Pt(8)
    if mark:
        run.font.color.rgb = COLOURS[mark]
    if tag:  # wrap the run in a content control that names the source
        sdt, props, content = (OxmlElement(f"w:{n}") for n in ("sdt", "sdtPr", "sdtContent"))
        t = OxmlElement("w:tag")
        t.set(qn("w:val"), tag)
        props.append(t)
        sdt.extend([props, content])
        run._r.addprevious(sdt)
        content.append(run._r)


def _cell(cell, c):
    p = cell.paragraphs[0]
    for part in c.get("parts") or [c]:
        _write(p, part["text"], part.get("tag", ""), part.get("mark", ""))
    if c.get("cite"):
        _write(p, f" [{c['cite']}]", "cite:" + c["tag"], small=True)


def write_tables(case, section, new_grid):
    """Yields after each table, so the caller can add space."""
    for table in tables(case, section):
        grid = new_grid(1 + len(table["heads"]))
        if table.get("title"):
            _write(grid.rows[0].cells[0].paragraphs[0], table["title"], bold=True)
        for cell, head in zip(grid.rows[0].cells[1:], table["heads"]):
            tag = table.get("tags", {}).get(head) or (f"period:{head}" if head.startswith("FY") else "")
            _write(cell.paragraphs[0], head, tag, bold=True)
        for row in table["rows"]:
            cells = grid.add_row().cells
            _write(cells[0].paragraphs[0], row["label"], f"label:{row['label']}")
            for cell, c in zip(cells[1:], row["cells"]):
                _cell(cell, c)
        yield


def _result(c) -> str:
    """What was found, the room left under a limit, and the reason whenever a check is not a plain pass."""
    if not c.actual:
        return c.trace
    out = c.actual + (f". Headroom {c.headroom}" if c.status == "PASS" and c.used is not None else "")
    return out if c.status in {"PASS", "NOT_APPLICABLE"} else f"{out}. {c.trace}"


def write_checks(case, new_grid, new_paragraph):
    grid = new_grid(5)
    for cell, head in zip(grid.rows[0].cells, ("Particulars", "Investment policy guideline", "Clause", "Company", "Status")):
        _write(cell.paragraphs[0], head, bold=True)
    for c in case.checks:
        tag = f"policy:{case.pack['id']}#{c.rule_id}"
        values = (c.rule_id, c.threshold, case.pack["rules"][c.rule_id]["clause"] or "Not confirmed",
                  _result(c), c.status.replace("_", " "))
        for cell, text in zip(grid.add_row().cells, values):
            _write(cell.paragraphs[0], text, tag)
    _write(new_paragraph(), "Deviation: ", bold=True)
    _write(new_paragraph(), deviation(case), f"policy:{case.pack['id']}")
    if case.head["withheld"]:
        _write(new_paragraph(), f"No overall conclusion: {'; '.join(case.head['withheld'])}.", f"policy:{case.pack['id']}")


def build(case, audit_hash: str) -> bytes:
    doc = Word()
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10.5)
    _write(doc.add_heading(level=0), "Investment Committee Note")
    _write(doc.add_paragraph(), case.a.company, "meta:company", bold=True)
    p = doc.add_paragraph()
    _write(p, f"Version {case.version_no}. {'APPROVED' if case.state == 'APPROVED' else 'DRAFT, not approved'}."
              f" Policy {case.pack['name']} {case.pack['version']}"
              f"{'' if case.pack['confirmed'] else ' (not confirmed)'}.", "meta:version")
    if case.a.is_sample:
        _write(doc.add_paragraph(), "SAMPLE DATA. This company is fictional.", bold=True)
    p = doc.add_paragraph()
    _write(p, "Extracted fact", mark="E")
    _write(p, "  |  ")
    _write(p, "System calculation", mark="C")
    _write(p, "  |  ")
    _write(p, "AI-drafted text", mark="AI")

    def grid(columns):
        return doc.add_table(rows=1, cols=columns, style="Light Grid Accent 1")

    annexed = False
    for t in TEMPLATE:
        if t.get("annexure") and not annexed:
            annexed = True
            doc.add_page_break()
            _write(doc.add_heading(level=1), "Annexure 1", "meta:annexure")
        if t["id"] != "MEMO":
            _write(doc.add_heading(level=2 if annexed else 1), t["title"])
        body, origin, _ = body_of(case, t["id"])
        if t["id"] == "RECOMMENDATION" and not body:
            body = "To be completed by the authorised officer."
        for line in filter(None, (x.strip() for x in body.split("\n"))):
            p = doc.add_paragraph()
            for part in parts(case, line):
                _write(p, part["text"], part.get("tag", ""), part.get("mark") or ("AI" if origin == "AI" else ""))
        for _ in write_tables(case, t, grid):
            doc.add_paragraph()
        if t.get("checks"):
            write_checks(case, grid, doc.add_paragraph)
    _write(doc.sections[0].footer.paragraphs[0], f"Audit hash {audit_hash}", "meta:audit", small=True)
    doc.core_properties.comments = f"Audit hash {audit_hash}"
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def unsourced(data: bytes) -> list[str]:
    """Every number in the finished file that is not inside a source tag."""
    doc = Word(BytesIO(data))
    bad = []
    for root in [doc.element.body, *(x._element for sec in doc.sections for x in (sec.header, sec.footer))]:
        for t in root.iter(qn("w:t")):
            tagged = any(a.tag == qn("w:sdt") for a in t.iterancestors())
            if not tagged and (any(c.isnumeric() for c in t.text or "") or NUMBER_WORDS.search(t.text or "")):
                bad.append(t.text)
    return bad


def fact_sheet(case) -> str:
    """What the AI may refer to. The bank's own exposure and proposal are left out."""
    lines = []

    def add(ref, label, where):
        r = resolve(case, where)
        if not r.get("missing"):
            lines.append(f"{{{{{ref}}}}} = {label}: {r['text']}")

    for code in MOVED:
        add(code, FIELDS[code].label, ("fact", code, "-"))
    for (code, period), v in case.values.items():
        f = FIELDS[code]
        if code not in MOVED and v.ok and f.section not in INTERNAL:
            ref = code if period == "-" else f"{code}@{period}"
            add(ref, f"{f.label} {spoken(period)}".strip(), ("fact", code, period))
    for (code, period, price), r in case.results.items():
        if r.status == "OK" and code not in OWN_POSITION:
            when = price if price != "-" else period
            label = BY_CODE[code].label + {"LOWER": " at the lower band", "UPPER": " at the upper band"}.get(
                price, "" if period == "-" else " " + period)
            add(f"CALC.{code}" + ("" if when == "-" else f"@{when}"), label, ("calc", code, period, price))
    return "\n".join(lines)
