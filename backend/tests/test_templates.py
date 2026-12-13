"""The bank's own Word and Excel layouts: upload checks, filling, approval and the number firewall."""
import zipfile
from io import BytesIO

import pytest
from docx import Document as Word
from docx.oxml.ns import qn
from openpyxl import Workbook, load_workbook
from test_api import view
from test_workflow import act, approved, confirm_all, ready  # noqa: F401

from attestra.outputs import templates


def word(*lines, change=None):
    doc = Word()
    for line in lines:
        p = doc.add_paragraph()
        for piece in [line] if isinstance(line, str) else line:
            p.add_run(piece)
    if change:
        change(doc)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def book(cells, title="Bank sheet"):
    wb = Workbook()
    wb.active.title = title
    for k, v in cells.items():
        wb.active[k] = v
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def send(person, kind, data, reason="Bank format"):
    return person.post("/api/templates", params={"kind": kind, "filename": "bank.docx", "reason": reason}, content=data)


def use(people, kind, data):
    t = next(x for x in view(send(people("compliance1"), kind, data))["versions"] if x["kind"] == kind)
    people("compliance2").post(f"/api/templates/{t['id']}/approve").raise_for_status()
    return t


def get(client, v, name):
    r = client.get(f"/api/appraisals/{v['id']}/files/{name}")
    assert r.status_code == 200, r.text
    return r.content


def text(data):
    doc = Word(BytesIO(data))
    return "\n".join("".join(t.text or "" for t in p.iter(qn("w:t"))) for p in doc.element.body.iter(qn("w:p")))


def test_word_reference_split_by_word_keeps_its_formatting_and_source(people, client, ready):  # noqa: F811
    def style(doc):
        for r in doc.paragraphs[0].runs:
            r.bold = True
    use(people, "NOTE", word(["Profit was {{FIN.", "PAT@LA", "TEST}} and {{FIN.PAT@PRIOR}}, form 12B."], change=style))
    data = get(client, ready, "IC_Note.docx")
    assert "Profit was ₹60.00 cr and ₹45.00 cr, form 12B." in text(data)
    assert text(data).startswith("Version 1. DRAFT, not approved. SAMPLE DATA"), "drafts are marked even if the template forgets"
    doc = Word(BytesIO(data))
    sdt = next(x for x in doc.element.body.iter(qn("w:sdt")) if "₹60.00 cr" in "".join(t.text for t in x.iter(qn("w:t"))))
    assert next(sdt.iter(qn("w:tag"))).get(qn("w:val")).startswith("fact:")
    assert next(sdt.iter(qn("w:b"))) is not None
    assert "Sources of the figures" in text(data) and "Profit for the year FY2026" in text(data)
    assert "Audit hash" in doc.sections[0].footer._element.xpath("string(.)")


def test_starters_fill_completely(people, client, ready):  # noqa: F811
    for kind, name in (("NOTE", "IC_Note.docx"), ("WORKING", "IPO_Working.xlsx")):
        data = people("compliance1").get(f"/api/templates/starter/{kind}").content
        t = use(people, kind, data)
        assert t["kind"] == kind and t["report"]["missing"] == []
        out = get(client, ready, name)
        with zipfile.ZipFile(BytesIO(out)) as z:
            assert not any(b"{{" in z.read(n) for n in z.namelist())
    body = text(get(client, ready, "IC_Note.docx"))
    assert "Test clause R1" in body and "To be completed by the authorised officer." in body


def test_excel_numbers_are_numbers_and_standard_sheets_follow(people, client, ready):  # noqa: F811
    use(people, "WORKING", book({"A1": "{{STATUS}}", "B2": "{{FIN.PAT@LATEST}}", "B3": "=B2*2", "B4": "{{CALC.PAT_MARGIN@LATEST}}",
                                 "B5": "{{COMPANY}}: {{CHECK.R1}}", "B6": 7}))
    wb = load_workbook(BytesIO(get(client, ready, "IPO_Working.xlsx")))
    ws = wb["Bank sheet"]
    assert ws["B2"].value == 60 and "cr" in ws["B2"].number_format and "p.1" in ws["B2"].comment.text
    assert ws["B3"].value == "=B2*2" and ws["B4"].value == 0.12 and ws["B5"].value.endswith(": PASS")
    assert "DRAFT" in ws["A1"].value
    assert wb.sheetnames[0] == "Bank sheet" and {"Inputs", "Calculations", "Audit trail"} <= set(wb.sheetnames)


def test_missing_value_is_never_a_zero(people, client):
    v = view(client.post("/api/appraisals", json={"company": "New Co", "latest_fy": 2026}))
    use(people, "WORKING", book({"A1": "{{STATUS}}", "B2": "{{FIN.PAT@LATEST}}"}))
    wb = load_workbook(BytesIO(get(client, v, "IPO_Working.xlsx")))
    assert "not available" in wb["Bank sheet"]["B2"].value


@pytest.mark.parametrize("kind, data, why", [
    ("NOTE", word("{{FIN.PROFITS@LATEST}}"), "Unknown reference"),
    ("NOTE", word("{{FIN.PAT@FY2026}}"), "instead of FY2026"),
    ("NOTE", word("{{FIN.PAT@latest}}"), "not written correctly"),
    ("NOTE", word("See {{TABLE.FINANCIALS}}"), "alone in its paragraph"),
    ("NOTE", word("Nothing here"), "no references"),
    ("NOTE", b"not a file", "must be a .docx"),
    ("NOTE", book({"A1": "{{STATUS}}"}), "must be a .docx"),
    ("WORKING", book({"A1": "{{COMPANY}}"}), "Put {{STATUS}}"),
    ("WORKING", book({"A1": "{{STATUS}}", "A2": "=SUM({{FIN.PAT@LATEST}},1)"}), "inside a formula"),
    ("WORKING", book({"A1": "{{STATUS}}", "A2": '=WEBSERVICE("http://x.test")'}), "outside the file"),
    ("WORKING", book({"A1": "{{STATUS}}", "A2": "{{CHECKS}}"}), "Word template only"),
    ("WORKING", book({"A1": "{{STATUS}}"}, "Inputs"), "Rename the sheet"),
    ("OTHER", word("{{COMPANY}}"), "Choose the IC Note"),
])
def test_refused_at_upload(people, kind, data, why):
    r = send(people("compliance1"), kind, data)
    assert r.status_code == 422 and why in r.json()["detail"], r.text


def repack(data, name, body):
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
        for n in old.namelist():
            if n != name:
                new.writestr(n, old.read(n))
        new.writestr(name, body)
    return out.getvalue()


def test_macros_outside_links_and_hidden_references_are_refused(people):
    good = word("{{COMPANY}}")
    rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate" '
            'Target="http://x.test/t.dotm" TargetMode="External"/></Relationships>')
    for name, body, why in [("word/vbaProject.bin", b"x", "macros"), ("word/_rels/settings.xml.rels", rels, "outside the file"),
                            ("word/footnotes.xml", "<a><b>{{COM</b><b>PANY}}</b></a>", "cannot be filled"),
                            ("word/other.xml", '<!DOCTYPE a [<!ENTITY b "c">]><a/>', "must be a .docx")]:
        r = send(people("compliance1"), "NOTE", repack(good, name, body))
        assert r.status_code == 422 and why in r.json()["detail"], r.text


def test_second_officer_approves_and_stopping_restores_the_built_in_layout(people, client, ready):  # noqa: F811
    one, two = people("compliance1"), people("compliance2")
    assert send(client, "NOTE", word("{{COMPANY}}")).status_code == 403
    t = view(send(one, "NOTE", word("Our own layout for {{COMPANY}}, 10% cap")))["versions"][0]
    assert t["report"]["fixed"] == ["10%"] and "Risks" in t["report"]["missing"]
    assert "Our own layout" not in text(get(client, ready, "IC_Note.docx")), "not used before approval"
    preview = two.get(f"/api/templates/{t['id']}/preview", params={"appraisal": ready["id"]})
    assert "PREVIEW, not for use" in text(preview.content)
    assert one.post(f"/api/templates/{t['id']}/approve").status_code == 422
    assert view(two.post(f"/api/templates/{t['id']}/approve"), 200)["versions"][0]["in_use"]
    assert "Our own layout" in text(get(client, ready, "IC_Note.docx"))
    view(one.post(f"/api/templates/{t['id']}/stop"), 200)
    assert "Our own layout" not in text(get(client, ready, "IC_Note.docx"))


def test_approved_files_use_the_template_and_never_change(people, client, ready):  # noqa: F811
    use(people, "NOTE", word("Layout A {{COMPANY}} {{FIN.PAT@LATEST}} limit 10%"))
    v = approved(people, ready)
    first = get(client, v, "IC_Note.docx")
    assert "Layout A" in text(first) and "APPROVED" in text(first)
    use(people, "NOTE", word("Layout B {{COMPANY}}"))
    assert get(client, v, "IC_Note.docx") == first


def test_new_template_after_submission_needs_a_fresh_review(people, client, ready):  # noqa: F811
    v = confirm_all(people("checker"), act(client, ready, "submit"))
    use(people, "NOTE", word("{{COMPANY}}"))
    r = act(people("checker"), v, "approve", ok=False, content_hash=v["review"]["content_hash"])
    assert r.status_code == 409 and "output template" in r.json()["detail"]


def test_firewall_finds_a_number_the_template_did_not_have():
    t = templates.TemplateVersion(content=word("Limit 10% {{COMPANY}}"))
    assert templates.unsourced(word("Limit 10% and 99 more"), t) == ["99"]
