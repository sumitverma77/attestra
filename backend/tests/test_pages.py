import pymupdf
import pytest
from test_api import fact, view

from attestra.api import deps
from attestra.core.fields import OWN
from attestra.documents.pages import PageError, Pdf, confirm, header_warning, pick


def make(items, rotate=0, size=(595, 842)):
    doc = pymupdf.open()
    p = doc.new_page(width=size[0], height=size[1])
    for x, y, text in items:
        p.insert_text((x, y), text, fontsize=11)
    p.set_rotation(rotate)
    return doc.tobytes()


TABLE = [(50, 60, "(Rs. in million, unless otherwise stated)"),
         (250, 100, "March 31, 2026"), (400, 100, "March 31, 2025"),
         (50, 130, "Profit for the year"), (220, 130, "24"), (290, 130, "(1,234.50)"), (440, 130, "987.00"),
         (50, 160, "Other"), (285, 160, "("), (293, 160, "5.2"), (314, 160, ")")]


def at(words, text):
    return next(list(w[:4]) for w in words if w.text == text)


@pytest.mark.parametrize("rotate", [0, 90])
def test_pick_reads_row_column_and_scale(rotate):
    words = Pdf(make(TABLE, rotate)).words(1)
    assert all(0 <= v <= 1 for w in words for v in w[:4])
    if rotate:  # the page is shown sideways, so only the value itself is expected to be found
        assert pick(words, at(words, "(1,234.50)"))["raw"] == "(1,234.50)"
        return
    got = pick(words, at(words, "(1,234.50)"))
    assert got["raw"] == "(1,234.50)"
    assert got["row_label"] == "Profit for the year"
    assert got["column_header"] == "March 31, 2026"
    assert got["scale"] == "MILLION"
    assert pick(words, at(words, "987.00"))["column_header"] == "March 31, 2025"


def test_detached_brackets_are_kept():
    words = Pdf(make(TABLE)).words(1)
    got = pick(words, at(words, "5.2"))
    assert got["raw"].replace(" ", "") == "(5.2)"
    confirm(words, got["box"], "(5.2)", "INR")
    with pytest.raises(PageError):
        confirm(words, got["box"], "5.2", "INR")
    with pytest.raises(PageError):  # even when only the digits were selected
        confirm(words, at(words, "5.2"), "5.2", "INR")


def test_scale_is_not_guessed_when_the_page_mentions_two():
    words = Pdf(make(TABLE + [(50, 300, "All figures in crore")])).words(1)
    assert pick(words, at(words, "987.00"))["scale"] is None


def test_rating_must_match_whole_grade():
    words = Pdf(make([(50, 60, "BBB-/Stable")])).words(1)
    box = [0, 0, 1, 1]
    confirm(words, box, "BBB-", "RATING")
    confirm(words, box, "STABLE", "OUTLOOK")
    for wrong in ("BBB", "BB", "B-"):
        with pytest.raises(PageError):
            confirm(words, box, wrong, "RATING")


@pytest.mark.parametrize("header,warns", [
    ("Fiscal 2026", False), ("March 31, 2026", False), ("2025-26", False), ("FY26", False), ("", False),
    ("Fiscal 2025", True), ("2024-25", True), ("FY25", True), ("December 31, 2026", True),
    ("Nine months ended 2026", True)])
def test_header_warning(header, warns):
    assert bool(header_warning(header, "FY2026")) == warns


def upload(client, v, data, name="a.pdf", kind="RHP"):
    return client.post(f"/api/appraisals/{v['id']}/documents", params={"filename": name, "kind": kind}, content=data)


@pytest.fixture
def opened(client):
    v = view(client.post("/api/appraisals", json={"company": "X", "latest_fy": 2026}))
    return view(upload(client, v, make(TABLE)))


def test_upload_rules(client, opened, monkeypatch):
    assert opened["documents"][0]["page_count"] == 1
    assert upload(client, opened, b"not a pdf").status_code == 422
    assert upload(client, opened, make([(9, 9, "x")]), kind="Nope").status_code == 422
    locked = pymupdf.open(stream=make([(9, 9, "x")])).tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="p")
    assert "password" in upload(client, opened, locked).text
    monkeypatch.setattr(deps, "MAX_UPLOAD", 10)
    assert upload(client, opened, b"x" * 11).status_code == 413


def test_same_file_twice_is_refused(client):
    v = view(client.post("/api/appraisals", json={"company": "X", "latest_fy": 2026}))
    data = make(TABLE)
    view(upload(client, v, data))
    assert "already uploaded" in upload(client, v, data, "b.pdf").text


def test_pick_store_verify_keeps_the_place(client, opened):
    doc = opened["documents"][0]["id"]
    base = f"/api/appraisals/{opened['id']}"
    boxes = client.get(f"{base}/documents/{doc}/pages/1").json()
    words = Pdf(make(TABLE)).words(1)
    assert len(boxes) == len(words)
    got = view(client.post(f"{base}/documents/{doc}/pages/1/pick", json={"box": at(words, "(1,234.50)")}), 200)
    body = {"code": "FIN.PAT", "period": "FY2026", "page": 1, "document_id": doc} | got
    assert client.post(f"{base}/facts", json=body | {"raw": "1,234.50"}).status_code == 422, "lost minus sign"
    v = view(client.post(f"{base}/facts", json=body))
    f = fact(v, "FIN.PAT", "FY2026")
    assert (f["display"], f["source"], f["warning"]) == ("₹-123.45 cr", "a.pdf", None)
    v = view(client.post(f"{base}/facts/{f['id']}/decision", json={"verified": True}), 200)
    assert fact(v, "FIN.PAT", "FY2026")["evidence"] == {"document_id": doc, "box": got["box"]}
    assert v["audit"]["intact"]
    wrong_year = view(client.post(f"{base}/facts", json=body | {"period": "FY2025"}))
    assert "FY2025" in fact(wrong_year, "FIN.PAT", "FY2025")["warning"]


def test_pages_and_search(client, opened):
    doc = f"/api/appraisals/{opened['id']}/documents/{opened['documents'][0]['id']}"
    assert client.get(f"{doc}/pages/1/image").content[:4] == b"\x89PNG"
    assert client.get(f"{doc}/pages/2/image").status_code == 422
    assert client.get(f"{doc}/search", params={"q": "PROFIT  for"}).json() == [1]
    assert client.get(f"{doc}/search", params={"q": "absent"}).json() == []


def test_document_of_another_appraisal_is_out_of_reach(client, opened):
    other = view(client.post("/api/appraisals", json={"company": "Y", "latest_fy": 2026}))
    doc = opened["documents"][0]["id"]
    assert client.get(f"/api/appraisals/{other['id']}/documents/{doc}/pages/1").status_code == 422
    body = {"code": "FIN.PAT", "period": "FY2026", "raw": "1", "page": 1, "document_id": doc}
    assert client.post(f"/api/appraisals/{other['id']}/facts", json=body).status_code == 422


def test_every_sample_fact_is_matched_on_its_page(client):
    v = view(client.post("/api/sample"))
    stored = [f["current"] for f in v["facts"] if f["current"] and f["code"] not in OWN]
    assert len(stored) == 106 and all(f["evidence"]["box"] and not f["warning"] for f in stored)
    assert fact(v, "FIN.PAT", "FY2025")["column_header"] == "Fiscal 2025"
