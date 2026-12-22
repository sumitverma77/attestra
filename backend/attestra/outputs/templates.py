"""The bank's own Word and Excel layouts, filled with verified figures.

A template holds the same references as the note text, such as {{FIN.PAT@LATEST}}. One compliance officer uploads it and
a different one approves it. Anything that cannot be filled is refused at upload, so it never reaches a finished file.
"""
import copy
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO

from docx import Document as Word
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from sqlalchemy import Integer, LargeBinary, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, deferred, mapped_column

from ..core.calc import BY_CODE, CASES
from ..core.fields import FIELDS, OWN, PEERS, when as spoken
from ..core.numbers import NUMBER_WORDS, SCALES
from ..core.policy import PACK
from ..store.ledger import Base, LedgerError, new_id, now
from . import note, working

KINDS = {"NOTE": ("IC Note", "docx", "word/document.xml"), "WORKING": ("IPO Working", "xlsx", "xl/workbook.xml")}
MAX_BYTES, MAX_UNPACKED = 10 * 1024 * 1024, 100 * 1024 * 1024
OWN_SHEETS = {"cover", "inputs", "calculations", "policy checks", "conflicts", "documents", "exceptions", "audit trail", "ipo summary", "ipo working", "business and risks"}
MONEY = '"₹"#,##0.00" cr"'
_FILLED = re.compile(r"/word/(document|header\d*|footer\d*)\.xml")
_FETCH = re.compile(r"\b(DDE|DDEAUTO|INCLUDETEXT|INCLUDEPICTURE|LINK|IMPORT|DATABASE)\b", re.I)
_UNSAFE = re.compile(r"\b(WEBSERVICE|FILTERXML|RTD|CALL|REGISTER\.ID|EXEC|IMAGE)\s*\(|\[\d+\]|\|", re.I)


class TemplateVersion(Base):
    __tablename__ = "output_template"
    __table_args__ = (UniqueConstraint("kind", "number"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(10))
    number: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(Text)
    report: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    author: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))
    approver: Mapped[str | None] = mapped_column(String(80))
    approved_at: Mapped[str | None] = mapped_column(String(40))
    stopped_by: Mapped[str | None] = mapped_column(String(80))
    stopped_at: Mapped[str | None] = mapped_column(String(40))


# Versions

def current(s) -> dict[str, TemplateVersion]:
    """The newest approved template of each kind. Stopping it brings back the built-in layout."""
    rows = s.scalars(select(TemplateVersion).where(TemplateVersion.approver.is_not(None)).order_by(TemplateVersion.number))
    return {k: t for k, t in {t.kind: t for t in rows}.items() if not t.stopped_by}


def find(s, template_id) -> TemplateVersion:
    t = s.get(TemplateVersion, template_id)
    if not t:
        raise LedgerError("No such template.")
    return t


def as_json(s) -> dict:
    live = {t.id for t in current(s).values()}
    rows = s.scalars(select(TemplateVersion).order_by(TemplateVersion.kind, TemplateVersion.number.desc()))
    return {"kinds": [{"kind": k, "name": name, "ext": ext} for k, (name, ext, _) in KINDS.items()],
            "versions": [{k: getattr(t, k) for k in ("id", "kind", "filename", "reason", "sha256", "author", "created_at",
                                                     "approver", "approved_at", "stopped_by")}
                         | {"version": f"v{t.number}", "in_use": t.id in live, "report": json.loads(t.report)} for t in rows]}


def propose(s, actor, kind, filename, data, reason) -> TemplateVersion:
    if not reason.strip():
        raise LedgerError("Say where this template comes from or why it changes.")
    report = inspect(kind, data)
    last = s.scalar(select(TemplateVersion.number).where(TemplateVersion.kind == kind)
                    .order_by(TemplateVersion.number.desc()).limit(1)) or 0
    t = TemplateVersion(kind=kind, number=last + 1, filename=filename, reason=reason.strip(), content=data,
                        report=json.dumps(report, ensure_ascii=False), sha256=hashlib.sha256(data).hexdigest(),
                        author=actor, created_at=now())
    s.add(t)
    s.flush()
    return t


def approve(s, actor, template_id):
    t = find(s, template_id)
    if t.approver:
        raise LedgerError("This template is not waiting for approval.")
    if t.author == actor:
        raise LedgerError("You uploaded this template, so someone else must approve it.")
    newest = s.scalar(select(TemplateVersion.number).where(TemplateVersion.kind == t.kind, TemplateVersion.approver.is_not(None))
                      .order_by(TemplateVersion.number.desc()).limit(1)) or 0
    if t.number < newest:
        raise LedgerError("A newer template has already been approved.")
    t.approver, t.approved_at = actor, now()
    s.flush()


def stop(s, actor, template_id):
    t = find(s, template_id)
    if t.id not in {x.id for x in current(s).values()}:
        raise LedgerError("This template is not in use.")
    t.stopped_by, t.stopped_at = actor, now()
    s.flush()


# Checks at upload

def _open_safely(kind, data) -> zipfile.ZipFile:
    if kind not in KINDS:
        raise LedgerError("Choose the IC Note or the IPO Working.")
    name, ext, main = KINDS[kind]
    if len(data) > MAX_BYTES:
        raise LedgerError("A template can be up to 10 MB.")
    wrong = LedgerError(f"The {name} template must be a .{ext} file without a password.")
    try:
        z = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile:
        raise wrong from None
    names = z.namelist()
    if main not in names:
        raise wrong
    if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
        raise LedgerError("This file is too large once unpacked.")
    if any("vbaproject" in n.lower() or "/activex/" in n.lower() or ("/embeddings/" in n and n.lower().endswith(".bin")) for n in names):
        raise LedgerError("Templates with macros or embedded programs are not accepted.")
    try:
        for n in names:
            if n.endswith((".xml", ".rels")):
                body = z.read(n)
                if b"<!D" in body.replace(b"\0", b""):
                    raise wrong
                if n.endswith(".rels") and any(r.get("TargetMode") == "External" and not r.get("Type", "").endswith("/hyperlink")
                                               for r in ET.fromstring(body)):
                    raise LedgerError("This template loads something from outside the file. Remove the link and upload it again.")
    except (zipfile.BadZipFile, ET.ParseError, RuntimeError, NotImplementedError):
        raise wrong from None
    return z


def _where(code, when):
    """Like the note's references, plus blocks, the status line and policy results."""
    if not when:
        kind, _, rest = code.partition(".")
        if (kind in {"SECTION", "TABLE"} and rest in note.SECTIONS) or (kind == "CHECK" and rest in PACK["rules"]):
            return kind.lower(), rest
        if code in {"STATUS", "AUDIT_HASH", "CHECKS"}:
            return (code.lower(),)
    if when and when.startswith("FY"):
        raise LedgerError(f"Use LATEST, PRIOR or EARLIEST instead of {when}, so the template works for every company.")
    return None


def _check_text(text, place, blocks: bool) -> list[str]:
    """The references in a text. Refuses any that cannot be filled."""
    found = []
    for m in note.REFERENCE.finditer(text):
        where = _where(m[1], m[2])
        if where is None:
            note._locate(m[1], m[2], 2026)  # any year will do, this only checks that the reference exists
        elif where[0] in {"table", "checks"} or (blocks and where[0] == "section"):
            if not blocks:
                raise LedgerError(f"{m[0]} is a table, so it works in the Word template only.")
            if text.strip() != m[0]:
                raise LedgerError(f"{m[0]} must be alone in its paragraph ({place}).")
        found.append(m[0])
    if "{{" in note.REFERENCE.sub("", text):
        raise LedgerError(f"A reference is not written correctly ({place}): {text.strip()[:80]}")
    return found


def _elsewhere(z, handled):
    """References in places that are never filled, such as footnotes and shapes."""
    for n in z.namelist():
        if n.endswith(".xml") and not handled(n) and "{{" in re.sub(r"<[^>]+>", "", z.read(n).decode("utf-8", "ignore")):
            raise LedgerError(f"References in {n.rsplit('/', 1)[-1]} cannot be filled. Move them into the main text or cells.")


def inspect(kind, data) -> dict:
    z = _open_safely(kind, data)
    try:
        return (_inspect_note if kind == "NOTE" else _inspect_working)(z, data)
    except LedgerError:
        raise
    except Exception as e:  # the file opens as a zip but not as an Office document
        raise LedgerError("This file could not be read. Open it in Office, save it again and retry.") from e


def _inspect_note(z, data) -> dict:
    doc, found = Word(BytesIO(data)), []
    for root in _roots(doc):
        for p in root.iter(qn("w:p")):
            found += _check_text("".join(t.text or "" for t in _texts(p)), "Word text", True)
        codes = [t.text or "" for t in root.iter(qn("w:instrText"))] + [f.get(qn("w:instr")) or "" for f in root.iter(qn("w:fldSimple"))]
        if any(_FETCH.search(c) for c in codes):
            raise LedgerError("This template has a field that loads outside content. Remove it and upload again.")
    _elsewhere(z, lambda n: _FILLED.fullmatch("/" + n))
    if not found:
        raise LedgerError("This template has no references to fill. Download the starter file to see how they look.")
    inside = {re.sub(r"\W*(SECTION|TABLE)\.|\W", "", f) for f in found}
    missing = [t["title"] for t in note.TEMPLATE if t["id"] not in inside or (t.get("checks") and "CHECKS" not in inside)]
    return {"references": list(dict.fromkeys(found)), "missing": missing, "fixed": list(dict.fromkeys(_loose(doc))), "formulas": 0}


def _inspect_working(z, data) -> dict:
    wb, found, fixed, formulas = load_workbook(BytesIO(data)), [], [], 0
    for ws in wb.worksheets:
        if ws.title.lower() in OWN_SHEETS:
            raise LedgerError(f"Rename the sheet '{ws.title}'. Attestra adds its own sheet with that name.")
        headers = [p.text or "" for h in (ws.oddHeader, ws.evenHeader, ws.firstHeader, ws.oddFooter, ws.evenFooter, ws.firstFooter)
                   for p in (h.left, h.center, h.right)]
        if any("{{" in h for h in headers):
            raise LedgerError(f"References in the page header of '{ws.title}' cannot be filled. Move them into cells.")
        for c in list(ws._cells.values()):
            place = f"{ws.title}!{c.coordinate}"
            if c.data_type == "f":
                text = str(getattr(c.value, "text", c.value))
                if "{{" in text:
                    raise LedgerError(f"{place} has a reference inside a formula. Put it in its own cell and point the formula there.")
                if _UNSAFE.search(text):
                    raise LedgerError(f"The formula in {place} reaches outside the file, so it is not accepted.")
                formulas += 1
            elif isinstance(c.value, str):
                found += _check_text(c.value, place, False)
            elif isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
                fixed.append(f"{place}: {c.value}")
    if any(_UNSAFE.search(d.attr_text or "") for d in wb.defined_names.values()):
        raise LedgerError("A named range reaches outside the file, so it is not accepted.")
    _elsewhere(z, lambda n: n == "xl/sharedStrings.xml" or n.startswith("xl/worksheets/"))
    if "{{STATUS}}" not in (re.sub(r"\s", "", f) for f in found):
        raise LedgerError("Put {{STATUS}} in a cell, so every copy shows whether it is a draft or approved.")
    return {"references": list(dict.fromkeys(found)), "missing": [], "fixed": fixed, "formulas": formulas}


# Filling

def _status(case, t, preview) -> str:
    state = "PREVIEW, not for use" if preview else "APPROVED" if case.state == "APPROVED" else "DRAFT, not approved"
    return (f"Version {case.version_no}. {state}. {'SAMPLE DATA, fictional company. ' if case.a.is_sample else ''}"
            f"Policy {case.pack['name']} {case.pack['version']}{'' if case.pack['confirmed'] else ' (not confirmed)'}. Template v{t.number}.")


def _inline(case, m, status, audit_hash, used) -> tuple[str, str]:
    """Text and source tag for a reference inside a line."""
    where = _where(m[1], m[2])
    if where == ("status",):
        return status, "meta:version"
    if where == ("audit_hash",):
        return audit_hash, "meta:audit"
    if where and where[0] == "check":
        check = next(c for c in case.checks if c.rule_id == where[1])
        return check.status.replace("_", " "), f"policy:{case.pack['id']}#{where[1]}"
    if where and where[0] == "section":
        return _narrative(case, where[1])[0], f"section:{where[1]}"
    at = note._locate(m[1], m[2], case.a.latest_fy)
    r = note.resolve(case, at)
    if at[0] in {"fact", "calc"}:
        used[at] = r
    return r["text"], r["tag"]


def _narrative(case, section_id) -> tuple[str, str]:
    body, origin, _ = note.body_of(case, section_id)
    if section_id == "RECOMMENDATION" and not body:
        body = "To be completed by the authorised officer."
    return "".join(p["text"] for p in note.parts(case, body)), origin


def _roots(doc):
    return [p.element for p in doc.part.package.iter_parts() if _FILLED.fullmatch(str(p.partname)) and hasattr(p, "element")]


def _texts(p):
    """The text pieces of a paragraph, without those of a text box inside it."""
    return [t for t in p.iter(qn("w:t")) if next(t.iterancestors(qn("w:p"))) is p]


def _loose(doc) -> list[str]:
    """Numbers outside any source tag. Word splits text freely, so each paragraph is joined first."""
    out = []
    for root in _roots(doc):
        for p in root.iter(qn("w:p")):
            text = "".join(" " if next(t.iterancestors(qn("w:sdt")), None) is not None else t.text or "" for t in _texts(p))
            text = note.REFERENCE.sub(" ", text)
            out += [w for w in text.split() if any(c.isnumeric() for c in w)] + [m.group() for m in NUMBER_WORDS.finditer(text)]
    return out


def unsourced(data: bytes, template: TemplateVersion) -> list[str]:
    """Numbers in the filled file that have no source and were not in the approved template."""
    known = set(_loose(Word(BytesIO(template.content))))
    return [w for w in _loose(Word(BytesIO(data))) if w not in known]


def _set(t, text):
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _tagged(text, tag, props):
    run = OxmlElement("w:r")
    if props is not None:
        run.append(copy.deepcopy(props))
    t = OxmlElement("w:t")
    _set(t, text)
    run.append(t)
    if not tag:
        return run
    sdt, about, content, mark = (OxmlElement(f"w:{n}") for n in ("sdt", "sdtPr", "sdtContent", "tag"))
    mark.set(qn("w:val"), tag)
    about.append(mark)
    content.append(run)
    sdt.extend([about, content])
    return sdt


def _replace(p, m, text, tag):
    """Put a tagged value where the match is, in the same formatting, even if Word split the reference into pieces."""
    nodes, at, spans = _texts(p), 0, []
    for t in nodes:
        spans.append((t, at, at + len(t.text or "")))
        at = spans[-1][2]
    touched = [(t, a, b) for t, a, b in spans if a < m.end() and b > m.start()]
    first, start, _ = touched[0]
    after = ""
    for t, a, b in touched:
        rest = (t.text or "")[m.end() - a:] if b > m.end() else ""
        if t is first:
            after, before = rest, (t.text or "")[:m.start() - a]
        else:
            _set(t, rest)
    run = first.getparent()
    tail = copy.deepcopy(run)
    place = list(run).index(first)
    _set(first, before)
    for x in list(run)[place + 1:]:
        run.remove(x)
    for x in list(tail)[:place]:
        if x.tag != qn("w:rPr"):
            tail.remove(x)
    _set(next(x for x in tail if x.tag == qn("w:t")), after)
    value = _tagged(text, tag, run.find(qn("w:rPr")))
    run.addnext(value)
    value.addnext(tail)


def _block(case, doc, p, where):
    """Replace a paragraph with text or tables."""
    props = next((r.find(qn("w:rPr")) for r in p.iter(qn("w:r")) if r.find(qn("w:t")) is not None), None)

    def line():
        new = OxmlElement("w:p")
        if (style := p.find(qn("w:pPr"))) is not None:
            new.append(copy.deepcopy(style))
            for end in new.iter(qn("w:sectPr")):
                end.getparent().remove(end)
                break
        p.addprevious(new)
        return Paragraph(new, None)

    def grid(columns):
        table = _bordered(doc, columns)
        p.addprevious(table._tbl)
        return table

    if where[0] == "section":
        body, *_ = note.body_of(case, where[1])
        if where[1] == "RECOMMENDATION" and not body:
            body = "To be completed by the authorised officer."
        for text in filter(None, (x.strip() for x in body.split("\n"))):
            new = line()._p
            for part in note.parts(case, text):
                new.append(_tagged(part["text"], part.get("tag", ""), props))
    elif where[0] == "table":
        for _ in note.write_tables(case, note.SECTIONS[where[1]], grid):
            line()
    else:
        note.write_checks(case, grid, line)
    for x in list(p):
        if x.tag != qn("w:pPr"):
            p.remove(x)
    if p.getparent().tag != qn("w:tc") and next(p.iter(qn("w:sectPr")), None) is None:
        p.getparent().remove(p)


def _bordered(doc, columns):
    table = doc.add_table(rows=1, cols=columns)
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{side}")
        for k, v in (("val", "single"), ("sz", "4"), ("space", "0"), ("color", "A6B1C2")):
            b.set(qn(f"w:{k}"), v)
        borders.append(b)
    props = table._tbl.tblPr
    later = [x for x in props if x.tag in {qn(f"w:{n}") for n in ("shd", "tblLayout", "tblCellMar", "tblLook")}]
    later[0].addprevious(borders) if later else props.append(borders)
    return table


def fill_note(case, t, audit_hash, preview=False) -> bytes:
    doc, status, used, ai, has_status = Word(BytesIO(t.content)), _status(case, t, preview), {}, [], False
    for root in _roots(doc):
        for p in list(root.iter(qn("w:p"))):
            text = "".join(x.text or "" for x in _texts(p))
            matches = list(note.REFERENCE.finditer(text))
            where = _where(matches[0][1], matches[0][2]) if matches else None
            if where and where[0] in {"section", "table", "checks"}:
                _block(case, doc, p, where)
                if where[0] == "section":
                    body, origin, _ = note.body_of(case, where[1])
                    ai += [note.SECTIONS[where[1]]["title"]] if origin == "AI" else []
                    for m in note.REFERENCE.finditer(body):
                        at = note._locate(m[1], m[2], case.a.latest_fy)
                        if at[0] in {"fact", "calc"}:
                            used[at] = note.resolve(case, at)
                continue
            values = [_inline(case, m, status, audit_hash, used) for m in matches]
            has_status |= any(_where(m[1], m[2]) == ("status",) for m in matches)
            for m, value in reversed(list(zip(matches, values))):  # from the end, so earlier positions stay right
                _replace(p, m, *value)
    if not has_status and (case.state != "APPROVED" or case.a.is_sample or preview):
        first = OxmlElement("w:p")
        doc.element.body.insert(0, first)
        note._write(Paragraph(first, None), status, "meta:version", bold=True)
    _sources(case, doc, used, ai)
    for i, section in enumerate(doc.sections):
        footers = [section.footer] + ([section.first_page_footer] if section.different_first_page_header_footer else [])
        footers += [section.even_page_footer] if doc.settings.odd_and_even_pages_header_footer else []
        for f in footers:
            if i == 0 or not f.is_linked_to_previous:
                note._write(f.add_paragraph(), f"{status} Audit hash {audit_hash}", "meta:audit", small=True)
    doc.core_properties.comments = f"Audit hash {audit_hash}"
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def _source(case, at, r) -> str:
    if at[0] == "calc":
        return "Calculated by Attestra, see the IPO Working"
    if r["cite"]:
        return r["cite"]
    return "Proposed by the maker" if at[1] in OWN else "Not available" if r.get("missing") else (
        f"Marked not applicable. {v.source}, p.{v.page}" if (v := case.facts[at[1:]]).source and v.status == "NOT_APPLICABLE" else v.source or "Marked not applicable")


def _label(at) -> str:
    if at[0] == "fact":
        return f"{FIELDS[at[1]].label} {spoken(at[2])}".strip()
    case = {"LOWER": " at the lower band", "UPPER": " at the upper band"}.get(at[3], "")
    return BY_CODE[at[1]].label + ("" if at[2] == "-" else f" {at[2]}") + case


def _sources(case, doc, used, ai):
    """Every figure the template asked for, with its page. Added at the end of each note."""
    if not used and not ai:
        return
    note._write(doc.add_paragraph(), "Sources of the figures", bold=True)
    if used:
        grid = _bordered(doc, 3)
        for cell, head in zip(grid.rows[0].cells, ("Figure", "Value", "Source")):
            note._write(cell.paragraphs[0], head, bold=True)
        for at, r in used.items():
            tag = r["tag"] or "meta:missing"
            for cell, text in zip(grid.add_row().cells, (_label(at), r["text"], _source(case, at, r))):
                note._write(cell.paragraphs[0], text, tag)
    if ai:
        note._write(doc.add_paragraph(), f"Text drafted with AI and reviewed by people: {', '.join(dict.fromkeys(ai))}.")


def fill_working(case, t, problems, audit_hash, preview=False) -> bytes:
    """The bank's sheets first, then the standard sheets with live formulas and citations."""
    wb, status = load_workbook(BytesIO(t.content)), _status(case, t, preview)
    for ws in wb.worksheets:
        for c in list(ws._cells.values()):
            if c.data_type == "f" or not isinstance(c.value, str) or "{{" not in c.value:
                continue
            used, only = {}, note.REFERENCE.fullmatch(c.value.strip())
            text = note.REFERENCE.sub(lambda m: _inline(case, m, status, audit_hash, used)[0], c.value)
            number, unit = _number(case, next(iter(used))) if only and used else (None, None)
            if number is None:
                working._text(c, text)
            else:
                c.value = float(number / SCALES["CRORE"] if unit == "INR" else number)
                if c.number_format == "General":
                    c.number_format = MONEY if unit == "INR" else working.FORMATS[unit]
            if used:
                lines = [f"{_label(at)}: {_source(case, at, r)}" for at, r in used.items()]
                old = c.comment.text + "\n" if c.comment else ""
                c.comment = Comment(old + "\n".join(lines), "Attestra", width=320, height=110)
    return working.build(case, problems, audit_hash, wb)


def _number(case, at):
    if at[0] == "fact":
        v = case.values.get(at[1:])
        return (v.number if v and v.ok else None), FIELDS[at[1]].unit
    r = case.results.get(at[1:])
    return (r.value if r and r.status == "OK" else None), BY_CODE[at[1]].unit


# Starter files

def _whens(scope, yearly, peer=False):
    return PEERS if peer else CASES if scope == "CASE" else ("LATEST", "PRIOR", "EARLIEST") if yearly else ("",)


def catalogue() -> list[tuple[str, str]]:
    """Every figure that can be used, with its reference."""
    rows = []
    for code, f in FIELDS.items():
        rows += [(f"{f.label} {w.lower()}".strip(), f"{{{{{code}{'@' + w if w else ''}}}}}") for w in _whens(None, f.yearly, f.peer)]
    for d in BY_CODE.values():
        rows += [(f"{d.label} {w.lower()}".strip(), f"{{{{CALC.{d.code}{'@' + w if w else ''}}}}}")
                 for w in _whens(d.scope, d.scope in {"YEAR", "GROWTH"})]
    return rows + [(f"Result of {r}", f"{{{{CHECK.{r}}}}}") for r in PACK["rules"]]


def starter(kind) -> bytes:
    """A working template to restyle in Office."""
    out = BytesIO()
    if kind == "NOTE":
        doc = Word()
        doc.add_heading("Investment Committee Note", 0)
        doc.add_paragraph("{{COMPANY}}")
        doc.add_paragraph("{{STATUS}}")
        for t in note.TEMPLATE:
            doc.add_heading(t["title"], 1)
            doc.add_paragraph(f"{{{{SECTION.{t['id']}}}}}")
            if t["rows"]:
                doc.add_paragraph(f"{{{{TABLE.{t['id']}}}}}")
            if t.get("checks"):
                doc.add_paragraph("{{CHECKS}}")
        doc.save(out)
    elif kind == "WORKING":
        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        for row in [("Company", "{{COMPANY}}"), ("Status", "{{STATUS}}"), *catalogue()]:
            ws.append(row)
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 52, 44
        wb.save(out)
    else:
        raise LedgerError("No such template.")
    return out.getvalue()
