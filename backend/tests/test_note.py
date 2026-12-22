"""The number firewall, the Word note, scenarios, scanned pages and AI suggestions (with a fake AI service)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO

import pymupdf
import pytest
from docx import Document as Word
from sqlalchemy import func, select, text
from test_api import fact, view
from test_pages import TABLE, make, upload

from attestra.ai import claude
from attestra.outputs import note
from attestra.store import ledger
from attestra.workflow import cases, sample, scenario
from attestra.documents.pages import Pdf


@pytest.fixture
def case(s):
    return cases.load(s, sample.load(s, "t", pending=False, proposal="20"))


@pytest.mark.parametrize("body,bad", [
    ("Revenue was {{FIN.REV_OPS@LATEST}} in FY2026.", False), ("No figures here.", False),
    ("Revenue was 500.", True), ("Profit doubled.", True), ("About ५ percent", True), ("It rose in FY2019.", True),
    ("Grew by a third, or 33%", True), ("worth ₹2 crore", True), ("Clause IV of twelve", True)])
def test_typed_numbers(body, bad):
    assert bool(note.typed_numbers(body, 2026)) == bad


def test_references_resolve_with_their_source(case):
    got = note.parts(case, "PAT {{FIN.PAT@LATEST}}, P/E {{CALC.PE_POST@UPPER}}")
    assert [p["text"] for p in got] == ["PAT ", "₹60.00 cr", ", P/E ", "45.00x"]
    assert got[1]["tag"].startswith("fact:") and got[3]["tag"] == "calc:PE_POST:-:UPPER"


@pytest.mark.parametrize("ref", ["{{FIN.PAT}}", "{{FIN.PAT@FY2019}}", "{{NOPE}}", "{{CALC.PE_POST@LATEST}}", "{{fin}}"])
def test_bad_references_are_refused(s, case, ref):
    with pytest.raises(ledger.LedgerError):
        note.save(s, case, "t", "SUMMARY", f"x {ref}")


def test_word_file_has_no_unsourced_number(case):
    data = note.build(case, "a1b2" * 16)
    assert note.unsourced(data) == []
    doc = Word(BytesIO(data))
    doc.add_paragraph("Revenue was 500")
    out = BytesIO()
    doc.save(out)
    assert note.unsourced(out.getvalue()) == ["Revenue was 500"]


def test_typed_number_is_kept_but_stops_submission(client):
    v = view(client.post("/api/sample"))
    v = view(client.post(f"/api/appraisals/{v['id']}/note/SUMMARY", json={"body": "Sales of 500 crore"}), 200)
    assert next(n for n in v["note"] if n["id"] == "SUMMARY")["typed_numbers"] == ["500", "crore"]
    assert any(e["kind"] == "UNSOURCED_NUMBER" and e["blocks"] for e in v["exceptions"])


def test_recommendation_is_left_to_the_officer(case):
    paragraphs = [p.text for p in Word(BytesIO(note.build(case, "h"))).paragraphs]
    assert "To be completed by the authorised officer." in paragraphs


# Scenarios

def test_scenario_calculates_and_changes_nothing(s, case):
    def counts():
        return [s.scalar(select(func.count()).select_from(t)) for t in ledger.Base.metadata.sorted_tables]

    before = counts()
    r = scenario.run(case, "40", "500", "2")
    assert r["label"] == "HYPOTHETICAL SCENARIO – NOT A RECOMMENDATION"
    assert r["allotted"] == "₹20.00 cr" and r["shares"] == "3,99,990"
    r6 = {c["rule_id"]: c["status"] for c in scenario.run(case, "60", "500", "1")["checks"]}["R6"]
    assert r6 == "FAIL"  # 25 + 60 > 50
    assert next(x for x in r["limits"] if x["rule_id"] == "R6")["reached_at"] == "₹25.00 cr"
    assert counts() == before and not s.new and not s.dirty
    assert case.values[("PROP.APPLICATION_AMOUNT", "-")].number == 20 * 10**7
    for bad in (("40", "900", "1"), ("0", "500", "1"), ("40", "500", "0"), ("x", "500", "1")):
        with pytest.raises(ValueError):
            scenario.run(case, *bad)


# Scanned pages

def scan(items):
    """The same page as a picture, so it has no text of its own."""
    png = pymupdf.open(stream=make(items))[0].get_pixmap(dpi=200).tobytes("png")
    doc = pymupdf.open()
    doc.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), stream=png)
    return doc.tobytes()


def test_scanned_page_can_be_read_and_is_flagged(client):
    v = view(client.post("/api/appraisals", json={"company": "X", "latest_fy": 2026}))
    v = view(upload(client, v, scan([(50, 100, "Profit for the year"), (400, 100, "987.00")])))
    doc = v["documents"][0]["id"]
    base = f"/api/appraisals/{v['id']}/documents/{doc}/pages/1"
    assert client.get(base).json() == []
    view(client.post(f"{base}/ocr"), 200)
    assert client.post(f"{base}/ocr").status_code == 422, "once is enough"
    box = next(b for b in client.get(base).json() if b[0] > 0.6)
    got = view(client.post(f"{base}/pick", json={"box": box}), 200)
    assert got["raw"] == "987.00"
    body = {"code": "FIN.PAT", "period": "FY2026", "page": 1, "document_id": doc, "scale": "CRORE"}
    v = view(client.post(f"/api/appraisals/{v['id']}/facts", json=got | body))
    assert fact(v, "FIN.PAT", "FY2026")["scanned"]
    assert any(e["kind"] == "LOW_CONFIDENCE" and "scan" in e["detail"] for e in v["exceptions"])


# AI suggestions

def index_of(words, wanted):
    return next(i for i, w in enumerate(words) if w.text == wanted)


@pytest.fixture
def ai_page(client, monkeypatch):
    items = [*TABLE, (50, 200, "BBB-/Stable")]
    v = view(client.post("/api/appraisals", json={"company": "X", "latest_fy": 2026}))
    v = view(upload(client, v, make(items)))
    words, asked = Pdf(make(items)).words(1), []

    def run(*found):
        def fake(system, user, schema):
            asked.append(user)
            return claude.Findings(items=[claude.Found(**f) for f in found] if len(asked) == 1 else [])
        asked.clear()
        monkeypatch.setattr(claude, "ask", fake)
        r = client.post(f"/api/appraisals/{v['id']}/documents/{v['documents'][0]['id']}/extract")
        return view(r, 200), asked
    return words, run


def found(code, period="-", word=None, quote=None, page=1):
    return {"code": code, "period": period, "page": page, "word": word, "quote": quote}


def test_ai_points_and_code_reads(ai_page):
    words, run = ai_page
    r, asked = run(found("FIN.PAT", "FY2026", index_of(words, "(1,234.50)")), found("RATING.GRADE", quote="BBB-/Stable"))
    assert r["summary"]["added"] == 2, r["summary"]
    f = fact(r["appraisal"], "FIN.PAT", "FY2026")
    assert (f["status"], f["raw"], f["scale"], f["display"]) == ("PROPOSED", "(1,234.50)", "MILLION", "₹-123.45 cr")
    assert f["actor"].startswith("AI") and f["column_header"] == "March 31, 2026"
    assert fact(r["appraisal"], "RATING.GRADE")["raw"] == "BBB-"
    assert not any("CME." in a or "PROP." in a for a in asked), "internal fields are never asked for"


def test_ai_mistakes_are_dropped_with_a_reason(ai_page):
    words, run = ai_page
    r, _ = run(found("FIN.PAT", "FY2026", index_of(words, "987.00")),  # the FY2025 column
               found("FIN.PBT", "FY2026", 9999), found("FIN.CASH", "FY2026", index_of(words, "Other")),
               found("ISSUER.PROMOTERS", quote="Nobody on this page"), found("CME.GROUP_EXPOSURE", word=0),
               found("FIN.DA", "FY2026", 0, page=99), found("MADE.UP"))
    assert r["summary"]["added"] == 0 and len(r["summary"]["skipped"]) == 7, r["summary"]
    assert not any(f["current"] for f in r["appraisal"]["facts"])


def test_ai_does_not_replace_a_value_from_the_same_document(ai_page):
    words, run = ai_page
    item = found("FIN.PAT", "FY2026", index_of(words, "(1,234.50)"))
    run(item)
    assert run(item)[0]["summary"] | {"skipped": 0} == {"added": 0, "second_source": 0, "same": 1, "skipped": 0,
                                                         "approved": 0, "withdrawn": 0, "chosen": 0}


def test_ai_draft_with_a_number_is_refused(client, monkeypatch):
    v = view(client.post("/api/sample"))
    url = f"/api/appraisals/{v['id']}/note/STRENGTHS/draft"
    monkeypatch.setattr(claude, "ask", lambda *a: claude.Draft(paragraphs=["Revenue grew 25%."]))
    assert client.post(url).status_code == 503
    sent = []
    monkeypatch.setattr(claude, "ask", lambda system, user, schema: sent.append(user) or claude.Draft(
        paragraphs=["Revenue grew {{CALC.REV_GROWTH@FY2026}}."]))
    v = view(client.post(url), 200)
    n = next(n for n in v["note"] if n["id"] == "STRENGTHS")
    assert (n["origin"], n["parts"][1]["text"], n["typed_numbers"]) == ("AI", "25.00%", [])
    assert "CME." not in sent[0] and "BANK_HOLDING" not in sent[0]
    assert client.post(url.replace("STRENGTHS", "RECOMMENDATION")).status_code == 422


def test_ai_without_credentials_gives_a_clear_message(client, monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "ANTHROPIC_BASE_URL", "OPENAI_API_KEY",
                 "ATTESTRA_AI_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    for name in ("HOME", "USERPROFILE", "APPDATA"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")  # never leaves this machine
    v = view(client.post("/api/sample"))
    r = client.post(f"/api/appraisals/{v['id']}/note/STRENGTHS/draft")
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.text


def test_database_works_with_rows_from_before(s):
    """New tables only: an appraisal made by an earlier version has no document_info row."""
    a = sample.load(s, "t")
    s.execute(text("DELETE FROM document_info"))
    assert cases.files(cases.load(s, a))


@pytest.mark.parametrize("stop,ok", [("end_turn", True), ("refusal", False), ("max_tokens", False)])
def test_ai_request_on_the_wire(monkeypatch, stop, ok):
    """The real client against a local stand-in server, so a wrong parameter cannot hide behind a fake."""
    seen = {}

    class Service(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["headers"] = dict(self.headers)
            seen["body"] = json.loads(self.rfile.read(int(self.headers["content-length"])))
            reply = {"id": "m", "type": "message", "role": "assistant", "model": "x", "stop_reason": stop,
                     "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
                     "content": [{"type": "text", "text": '{"paragraphs": ["Fine."]}'}] if ok else []}
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.delenv("ATTESTRA_AI_PROVIDER", raising=False)
    try:
        if ok:
            assert claude.ask("s", "u", claude.Draft).paragraphs == ["Fine."]
        else:
            with pytest.raises(claude.AiError, match=stop):
                claude.ask("s", "u", claude.Draft)
    finally:
        server.shutdown()
    body = seen["body"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "medium" and body["output_config"]["format"]["type"] == "json_schema"
    assert "server-side-fallback-2026-07-01" in seen["headers"]["anthropic-beta"]
    assert not {"temperature", "tool_choice", "thinking"} & set(body)


@pytest.mark.parametrize("finish,ok", [("stop", True), ("length", False)])
def test_openai_request_on_the_wire(monkeypatch, finish, ok):
    """OpenAI is chosen by its key alone, and asked for the same checked structure as Claude."""
    seen = {}

    class Service(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"], seen["body"] = self.path, json.loads(self.rfile.read(int(self.headers["content-length"])))
            reply = {"id": "c", "object": "chat.completion", "created": 0, "model": "x", "usage": None,
                     "choices": [{"index": 0, "finish_reason": finish, "logprobs": None, "message": {
                         "role": "assistant", "refusal": None, "content": '{"paragraphs": ["Fine."]}' if ok else '{"para'}}]}
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ("ANTHROPIC_API_KEY", "ATTESTRA_AI_PROVIDER", "ATTESTRA_AI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    try:
        assert claude.provider() == "openai"
        if ok:
            assert claude.ask("s", "u", claude.Draft).paragraphs == ["Fine."]
        else:
            with pytest.raises(claude.AiError):
                claude.ask("s", "u", claude.Draft)
    finally:
        server.shutdown()
    body = seen["body"]
    assert seen["path"].endswith("/chat/completions") and body["model"] == claude.DEFAULT_OPENAI_MODEL
    assert body["response_format"]["type"] == "json_schema" and body["response_format"]["json_schema"]["strict"] is True
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
