"""Business, strategies and risks: listing, picking, short versions and the note. The companies are made up."""
from io import BytesIO

import pytest
from docx import Document as Word
from openpyxl import load_workbook
from test_api import view
from test_finder import book, run
from test_wording import prose

from attestra.ai import claude
from attestra.core.fields import MOVED, expected_slots
from attestra.documents import passages as reader
from attestra.outputs import note
from attestra.store import ledger, passages
from attestra.workflow import cases, sample



@pytest.fixture(autouse=True)
def nothing_chosen_by_the_app(monkeypatch):
    """These tests are about a person's choices. The app's own choice is tested in test_proof.py."""
    monkeypatch.setattr(reader, "choose", lambda kind, texts: [])


def sheet(*paragraphs, y=60, indent=()):
    """Paragraphs down a page with a clear gap between them. Those listed in `indent` start further right."""
    out = []
    for i, text in enumerate(paragraphs):
        lines = prose(text, y=y)
        out += [(x + (60 if i in indent else 0), at, line) for x, at, line in lines]
        y = lines[-1][1] + 30
    return out


ONE = "1. We depend on a small number of suppliers; 40.00% of our costs were paid to one of them. We may not find others."
TWO = "2. Our plants are all in one region that can flood."
THREE = "3. A few customers account for most of our revenue, which was Rs. 12.50 crore."
TOP = sheet("Internal Risk Factors", ONE, "We buy our parts abroad. More text here about it.", TWO, "The region had two floods.")


def listed(client, *pages_, kind="RHP"):
    r = view(run(client, book(*pages_), kind=kind), 200)
    return r["appraisal"], r["summary"]


def texts(a, kind="RISK"):
    return {p["number"] or i: p["text"] for i, p in enumerate(a["passages"]) if p["kind"] == kind}


def put(client, a, p, status, summary="", code=200, version=None):
    r = client.post(f"/api/appraisals/{a['id']}/passages/{p['id']}",
                    json={"status": status, "summary": summary, "base_version": p["version_no"] if version is None else version})
    return view(r, code)


def risk(a, number):
    return next(p for p in a["passages"] if p["number"] == number)


def test_every_numbered_risk_is_listed_in_full_with_its_page(client):
    a, summary = listed(client, TOP, sheet(THREE, "We sell to them each year."))
    assert texts(a) == {1: ONE[3:], 2: TWO[3:], 3: THREE[3:]} and summary["texts"] == 3
    assert [p["page"] for p in a["passages"]] == [1, 1, 2] and all(len(p["box"]) == 4 for p in a["passages"])
    assert all(p["status"] is None for p in a["passages"])


def test_a_list_inside_a_risk_is_not_taken_for_risks(client):
    a, _ = listed(client, sheet("Risks Relating to our Business", ONE, "The reasons are:", "1. The Parts are made to order for us",
                                "2. The Makers are few and far apart", "3. The Orders are small in size"), sheet(TWO, "Text."), sheet(THREE, "Text."))
    assert texts(a) == {1: ONE[3:], 2: TWO[3:], 3: THREE[3:]}


def test_a_heading_that_runs_on_to_the_next_page_is_joined(client):
    wide = "2. Our plants are all in one region that can flood and which has seen many heavy storms in the past years and"
    first = sheet("Internal Risk Factors", ONE, "More text.") + [(50, 700, wide)]
    a, _ = listed(client, first, sheet("may see more of them.", "The region had two floods."))
    assert risk(a, 2)["text"] == wide[3:] + " may see more of them." and risk(a, 2)["page"] == 1


def test_a_missing_or_very_long_risk_is_reported_not_cut(client):
    long = "2. While we sell to many, " + "we sell to many buyers in many places, " * 45 + "some matter a great deal."
    a, summary = listed(client, TOP[:4], prose(long, y=40), sheet("4. We have few engineers.", "Text."))
    assert set(texts(a)) == {1, 4}
    assert any("Risk 2 on page 2 is too long" in n for n in summary["skipped"]) and any("Risk 3 was not found" in n for n in summary["skipped"])


def test_heading_and_body_in_one_paragraph_gives_the_first_sentence():
    body = "We buy many parts. " * 100
    assert reader._heading("We depend on a small number of suppliers for parts. " + body) == "We depend on a small number of suppliers for parts."


def test_strategies_and_business(client):
    a, _ = listed(client, sheet("OUR BUSINESS", "Overview", "We are a maker of lamps for homes and offices. We began in a shed.", "OUR STRATEGIES",
                                "Open plants in new regions", "We plan to open two more plants, as buyers want lamps sooner.",
                                "Grow our range of lamps", "We will add lamps for gardens and for streets in the coming years.",
                                "OUR PRODUCTS", "Table lamps and wall lamps", "These are sold in many shops across the country."))
    assert list(texts(a, "STRATEGY").values()) == ["Open plants in new regions", "Grow our range of lamps"]
    assert list(texts(a, "BUSINESS").values()) == ["We are a maker of lamps for homes and offices."]


@pytest.mark.parametrize("page", [sheet("The risks are described on page 20.", "1. This list is about something else."),
                                  sheet("Internal Risk Factors ..... 20", ONE)])
def test_nothing_is_listed_outside_the_risk_section(client, page):
    assert listed(client, page)[0]["passages"] == []


def test_reading_again_adds_nothing(client):
    a, _ = listed(client, TOP)
    r = view(client.post(f"/api/appraisals/{a['id']}/documents/{a['documents'][0]['id']}/find", json={}), 200)
    assert r["summary"]["texts"] == 0 and len(r["appraisal"]["passages"]) == 2


def shown(a, section="RISKS"):
    return [c["text"] for t in next(n for n in a["note"] if n["id"] == section)["tables"] for r in t["rows"] for c in r["cells"]]


def test_only_verified_items_reach_the_note(client):
    a, _ = listed(client, TOP)
    assert shown(a) == []
    a = put(client, a, risk(a, 1), "PROPOSED")
    assert shown(a) == [] and any(e["kind"] == "UNVERIFIED" and e["blocks"] and e["subject"] == "TEXT" for e in a["exceptions"])
    a = put(client, a, risk(a, 1), "VERIFIED")
    a = put(client, a, risk(a, 2), "VERIFIED", "One flood could stop all plants.")
    assert shown(a) == [ONE[3:], "One flood could stop all plants."] and risk(a, 2)["text"] == TWO[3:]
    assert not any(e["detail"].startswith("Risks has no text") for e in a["exceptions"])
    a = put(client, a, risk(a, 1), "PROPOSED", "One supplier matters a great deal.")  # a change needs a new check
    assert shown(a) == ["One flood could stop all plants."]
    a = put(client, a, risk(a, 2), "REMOVED")
    assert shown(a) == [] and any(e["detail"].startswith("Risks has no text") for e in a["exceptions"])


def test_a_short_version_cannot_bring_in_a_number(client):
    a, _ = listed(client, TOP, sheet(THREE, "Text."))
    for text in ("45% of costs go to one supplier.", "Half of our costs go to one supplier."):
        assert "not in the exact text" in put(client, a, risk(a, 1), "VERIFIED", text, 422)["detail"]
    assert risk(put(client, a, risk(a, 1), "VERIFIED", "One supplier is 40.00% of costs."), 1)["status"] == "VERIFIED"
    assert risk(put(client, a, risk(a, 3), "VERIFIED", "Revenue of Rs. 12.50 crore depends on a few customers."), 3)["status"] == "VERIFIED"


def test_an_old_screen_cannot_overwrite_a_newer_choice(client):
    a, _ = listed(client, TOP)
    put(client, a, risk(a, 1), "PROPOSED")
    assert "changed since" in put(client, a, risk(a, 1), "VERIFIED", code=409)["detail"]


def test_text_marked_on_a_page_is_copied_exactly(client):
    a, _ = listed(client, sheet("Our lamps are sold in many shops across the country and in some places abroad each year.", "Other text."))
    doc = a["documents"][0]["id"]
    words = view(client.get(f"/api/appraisals/{a['id']}/documents/{doc}/pages/1"), 200)
    ends = {"start": words[0], "end": words[5]}
    seen = view(client.post(f"/api/appraisals/{a['id']}/documents/{doc}/pages/1/span", json=ends), 200)
    a = view(client.post(f"/api/appraisals/{a['id']}/passages", json={"kind": "BUSINESS", "document_id": doc, "page": 1} | ends), 201)
    assert a["passages"][0]["text"] == seen["text"] == "Our lamps are sold in many" and a["passages"][0]["status"] == "PROPOSED"
    again = client.post(f"/api/appraisals/{a['id']}/passages", json={"kind": "BUSINESS", "document_id": doc, "page": 1} | ends)
    assert "already in the list" in view(again, 422)["detail"]


def test_an_ai_draft_waits_for_a_person_and_keeps_its_mark(client, monkeypatch):
    a, _ = listed(client, TOP)
    a = put(client, a, risk(a, 1), "PROPOSED")
    asked = []

    def ask(system, user, schema):
        asked.append(user)
        return claude.Draft(paragraphs=["It pays 99% to one supplier." if len(asked) == 1 else "One supplier gets much of the cost."])

    monkeypatch.setattr(claude, "ask", ask)
    a = view(client.post(f"/api/appraisals/{a['id']}/passages/{risk(a, 1)['id']}/draft", json={"base_version": 1}), 200)
    p = risk(a, 1)
    assert len(asked) == 2 and "99" in asked[1] and p["summary"] == "One supplier gets much of the cost."
    assert p["status"] == "PROPOSED" and p["origin"] == "AI" and shown(a) == []
    a = put(client, a, p, "VERIFIED", p["summary"])
    assert risk(a, 1)["origin"] == "AI" and next(n for n in a["note"] if n["id"] == "RISKS")["tables"][0]["rows"][0]["cells"][0]["mark"] == "AI"
    a = put(client, a, risk(a, 1), "VERIFIED", "One supplier gets much of what we pay.")
    assert risk(a, 1)["origin"] == "HUMAN"


def test_the_exact_text_cannot_be_changed(s):
    a = sample.load(s, "maker")
    passages.load(s, a.id)[0].passage.text = "Something else"
    with pytest.raises(ledger.LedgerError, match="append-only"):
        s.flush()


def test_files_and_sign_off_show_both_wordings(s):
    a = sample.load(s, "maker", pending=False)
    case = cases.load(s, a)
    files = cases.files(case)
    assert note.unsourced(files["IC_Note.docx"]) == []
    word = " ".join(c.text for t in Word(BytesIO(files["IC_Note.docx"])).tables for r in t.rows for c in r.cells)
    rows = list(load_workbook(BytesIO(files["IPO_Working.xlsx"]))["Business and risks"].iter_rows(min_row=3, values_only=True))
    assert ("Risk", "Key raw materials are imported.", "We import key raw materials.") in [r[:3] for r in rows] and len(rows) == 5
    item = next(i for i in cases.to_sign(s, case) if i["subject"].startswith("TEXT:"))
    assert item["text"].startswith("Business and risks: 3 of 3 listed risks, 0 strengths, 1 strategies and 1 business text are in the note, 1 in short form")
    before = cases.content_hash(case)
    p = next(i for i in case.passages if i.passage.number == 1)
    passages.save(s, a, "maker", p.passage.id, "REMOVED", base_version=1)
    assert cases.content_hash(cases.load(s, a)) != before


def test_references_to_the_old_fields_still_work(s):
    a = sample.load(s, "maker")
    case = cases.load(s, a)
    say = lambda code: note.resolve(case, note._locate(code, None, 2026))["text"]
    assert say("ISSUER.BUSINESS") == "We are a maker of sample optical parts" and say("ISSUER.STRATEGIES") == "Open a new sample factory"
    assert say("RISK.KEY_2") == "Key raw materials are imported"
    assert not {c for c, _ in expected_slots(2026)} & set(MOVED)


def test_an_older_appraisal_keeps_its_facts(s):
    """Before this area existed, risks were facts. They still show until something is picked."""
    a = ledger.create_appraisal(s, "Old Limited", 2026, "maker")
    for code in ("RISK.KEY_1", "ISSUER.BUSINESS"):
        ledger.append_version(s, a, "FACT_VERIFIED", "maker", None, code=code, period="-", status="VERIFIED", raw="Old wording", scale="UNITS",
                              number=None, source="Old.pdf", page=1, row_label="x", column_header="", reason="")
    case = cases.load(s, a)
    assert note.resolve(case, ("fact", "ISSUER.BUSINESS", "-"))["text"] == "Old wording"
    assert "Old wording" in [c["text"] for t in note.tables(case, note.SECTIONS["RISKS"]) for r in t["rows"] for c in r["cells"]]
    assert not any(e["detail"].startswith(("Key risks", "Business:")) for e in cases.exceptions(case))


def test_a_picked_text_missing_from_a_newer_prospectus_is_flagged(client):
    a, _ = listed(client, TOP)
    a = put(client, put(client, a, risk(a, 1), "VERIFIED"), risk(a, 2), "VERIFIED")
    new = sheet("Internal Risk Factors", ONE.replace("40.00%", "55.00%"), "More.", TWO, "Text.")
    r = client.post(f"/api/appraisals/{a['id']}/documents?filename=New.pdf&kind=RHP", content=book(new))
    a = view(r, 201)
    a = view(client.post(f"/api/appraisals/{a['id']}/documents/{a['documents'][-1]['id']}/find", json={}), 200)["appraisal"]
    stale = [e["detail"] for e in a["exceptions"] if e["kind"] == "STALE_DATA"]
    assert len(stale) == 1 and "not worded the same in New.pdf" in stale[0]


def test_only_a_maker_can_change_it(client, people):
    a, _ = listed(client, TOP)
    checker = people("checker")
    assert checker.post(f"/api/appraisals/{a['id']}/passages/{risk(a, 1)['id']}", json={"status": "VERIFIED"}).status_code == 403
