"""Sign-in, conflicts, policy versions, and the path from draft to approved."""
import copy
import json
from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest
from docx import Document as Word
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import check, fact, view
from test_pages import make, upload

from attestra.store import auth, ledger
from attestra.core.policy import PACK

PAT = ("FIN.PAT", "FY2026")
AMOUNT = "PROP.APPLICATION_AMOUNT"


def rules():
    out = copy.deepcopy(PACK["rules"])
    for k, r in out.items():
        r["clause"] = f"Test clause {k}"
        r["sme"] = "SAME"
    for k in ("L1", "L2", "L3", "L4"):
        out[k]["threshold"] = "0.5"
    out["R8"]["threshold"] = out["R10"]["threshold"] = "1"
    return out


def confirm_policy(people, body=None):
    v = view(people("compliance1").post("/api/policy", json={"rules": body or rules(), "reason": "Test extract"}))
    return view(people("compliance2").post(f"/api/policy/{v['versions'][0]['id']}/approve"), 200)


def put(client, v, code, raw, period="-", verify=True, **extra):
    old = fact(v, code, period)
    body = {"code": code, "period": period, "raw": raw, "base_version": old["version_no"] if old else 0,
            "source": "Board note", "page": 1, "row_label": "x", "reason": "Test reason"} | extra
    v = view(client.post(f"/api/appraisals/{v['id']}/facts", json=body))
    if verify:
        f = fact(v, code, period)
        v = view(client.post(f"/api/appraisals/{v['id']}/facts/{f['id']}/decision", json={"verified": True}), 200)
    return v


@pytest.fixture
def ready(people, client):
    """The sample with a confirmed policy, a proposal and everything verified."""
    confirm_policy(people)
    v = view(client.post("/api/sample"))
    pat = fact(v, *PAT)
    view(client.post(f"/api/appraisals/{v['id']}/facts/{pat['id']}/decision", json={"verified": True}), 200)
    v = put(client, v, "PROP.EXPECTED_SUBSCRIPTION", "2")
    return put(client, v, AMOUNT, "20", scale="CRORE")


def act(client, v, action, ok=True, **body):
    r = client.post(f"/api/appraisals/{v['id']}/{action}", json=body)
    return view(r, 200) if ok else r


def confirm_all(checker, v):
    for item in v["review"]["to_sign"]:
        v = act(checker, v, "confirm", subject=item["subject"], text="Checked and accepted")
    return v


def approved(people, v):
    checker = people("checker")
    v = act(people("maker"), v, "submit")
    v = confirm_all(checker, v)
    return act(checker, v, "approve", content_hash=v["review"]["content_hash"])


# Sign-in and roles

def test_sign_in(people):
    nobody = people("nobody")
    assert nobody.get("/api/appraisals").status_code == 401
    assert nobody.post("/api/login", json={"name": "maker", "password": "wrong"}).status_code == 422
    assert nobody.post("/api/setup", json={"name": "x", "password": "long-enough"}).status_code == 422, "only once"
    maker = people("maker")
    assert maker.get("/api/me").json()["user"]["role"] == "MAKER"
    maker.post("/api/logout")
    assert maker.get("/api/appraisals").status_code == 401


def test_repeated_failures_lock_the_name(people):
    nobody = people("nobody")
    for _ in range(auth.MAX_FAILURES):
        nobody.post("/api/login", json={"name": "viewer", "password": "wrong"})
    r = nobody.post("/api/login", json={"name": "viewer", "password": "test-password"})
    auth._failures.clear()
    assert "Too many" in r.text


def test_passwords_and_sessions_are_not_stored_in_the_clear(people, url):
    with Session(ledger.make_engine(url)) as s:
        assert all("test-password" not in u.password for u in s.scalars(select(auth.User)))
        tokens = {x.token_hash for x in s.scalars(select(auth.Login))}
    assert tokens and people("maker").cookies["attestra_session"] not in tokens


def test_other_sites_cannot_use_the_cookie(client):
    for site in ("cross-site", "same-site"):
        assert client.post("/api/sample", headers={"Sec-Fetch-Site": site}).status_code == 403


def test_roles_are_enforced(people, ready):
    base = f"/api/appraisals/{ready['id']}"
    for who in ("checker", "compliance1", "viewer", "admin"):
        assert people(who).post("/api/sample").status_code == 403, who
        assert people(who).post(f"{base}/submit", json={}).status_code == 403, who
    assert people("maker").post(f"{base}/approve", json={"content_hash": "x"}).status_code == 403
    assert people("maker").post("/api/policy", json={"rules": {}, "reason": "x"}).status_code == 403
    assert people("maker").get("/api/users").status_code == 403
    r = people("admin").post("/api/users", json={"name": "Maker.Two", "password": "long-enough", "role": "MAKER"})
    assert "maker.two" in [u["name"] for u in view(r)]


def test_viewer_sees_approved_notes_only(people, ready):
    viewer, base = people("viewer"), f"/api/appraisals/{ready['id']}"
    assert viewer.get("/api/appraisals").json() == []
    assert viewer.get(base).status_code == 403
    assert viewer.get(f"{base}/files/IC_Note.docx").status_code == 404
    approved(people, ready)
    assert len(viewer.get("/api/appraisals").json()) == 1
    assert viewer.get(f"{base}/files/IC_Note.docx").content[:2] == b"PK"
    assert viewer.get(f"{base}/files/IPO_Working.xlsx").status_code == 403


def test_password_change_and_reset_end_old_sessions(people):
    maker, other, admin = people("maker"), people("nobody"), people("admin")
    other.post("/api/login", json={"name": "maker", "password": "test-password"})
    body = {"current": "wrong", "password": "brand-new-one"}
    assert maker.post("/api/password", json=body).status_code == 422
    assert maker.post("/api/password", json=body | {"current": "test-password", "password": "short"}).status_code == 422
    assert maker.post("/api/password", json=body | {"current": "test-password"}).status_code == 200
    assert maker.get("/api/appraisals").status_code == 200, "stays signed in here"
    assert other.get("/api/appraisals").status_code == 401, "signed out elsewhere"
    assert maker.post("/api/users/checker/password", json={"password": "long-enough"}).status_code == 403
    assert admin.post("/api/users/admin/password", json={"password": "long-enough"}).status_code == 422
    assert admin.post("/api/users/maker/password", json={"password": "reset-by-admin"}).status_code == 200
    assert maker.get("/api/appraisals").status_code == 401
    assert maker.post("/api/login", json={"name": "maker", "password": "reset-by-admin"}).status_code == 200


# Policy versions

def test_policy_needs_two_people_and_complete_rules(people):
    one, two = people("compliance1"), people("compliance2")
    assert one.post("/api/policy", json={"rules": PACK["rules"], "reason": "x"}).status_code == 422, "no clauses"
    bad = rules()
    bad["R4"]["threshold"] = "10"
    assert one.post("/api/policy", json={"rules": bad, "reason": "x"}).status_code == 422, "10 is not 10%"
    for rule, key, value in (("R1", "sme", None), ("R1", "sme", "5"), ("R3", "threshold", "4"), ("L1", "threshold", "5000000000")):
        bad = rules()
        bad[rule][key] = value
        assert one.post("/api/policy", json={"rules": bad, "reason": "x"}).status_code == 422, (rule, key, value)
    v = view(one.post("/api/policy", json={"rules": rules(), "reason": "x"}))
    assert not v["current"]["confirmed"]
    url = f"/api/policy/{v['versions'][0]['id']}/approve"
    assert one.post(url).status_code == 422, "author cannot approve"
    assert view(two.post(url), 200)["current"]["confirmed"]


def test_policy_from_an_older_release_must_be_rewritten(people, client, ready, url):
    from attestra.store import packs
    with Session(ledger.make_engine(url)) as s:
        row = s.scalars(select(packs.PackVersion)).first()
        body = json.loads(row.body)
        body["rules"] = {k: {"title": "Old", "clause": "Old", "grade": "A", "threshold": "5000000000" if k[0] == "L" else r.get("threshold")}
                         for k, r in body["rules"].items() if k in {"R1", "R2", "R3", "R4", "R5", "R6", "R7", "L1", "L2", "L3"}}
        row.body = json.dumps(body)
        s.commit()
    v = view(client.get(f"/api/appraisals/{ready['id']}"), 200)
    assert not v["policy"]["confirmed"] and check(v, "L1") == "BLOCKED"
    assert any("older set of rules" in e["detail"] and e["blocks"] for e in v["exceptions"])


# Conflicts

def second(client, v, code, raw, scale="UNITS", period="-", source="NSE page"):
    return client.post(f"/api/appraisals/{v['id']}/second-sources", json={
        "code": code, "period": period, "raw": raw, "scale": scale, "source": source, "page": 1, "row_label": "x"})


def test_same_value_in_another_scale_is_not_a_conflict(client, ready):
    v = view(second(client, ready, "ISSUE.FRESH_AMOUNT", "2,000", "MILLION"))
    assert [(c["kind"], c["open"]) for c in v["conflicts"]] == [("EQUIVALENT", False)]


def test_rounding_difference_still_needs_a_person(client, ready):
    v = view(second(client, ready, "ISSUE.FRESH_AMOUNT", "200.1", "CRORE"))
    assert [(c["kind"], c["open"]) for c in v["conflicts"]] == [("IMMATERIAL", True)]
    assert check(v, "R2") == "PASS", "work can continue"
    assert act(client, v, "submit", ok=False).status_code == 422


def test_difference_that_flips_a_rule_is_material(client, ready):
    # a profit against zero changes R3, whatever the size of the gap
    v = view(second(client, ready, "FIN.PAT", "0", "CRORE", "FY2026"))
    c = v["conflicts"][0]
    assert c["kind"] == "MATERIAL" and "R3: PASS becomes FAIL" in c["impact"]


def test_material_conflict_blocks_until_resolved(people, client, ready):
    v = view(second(client, ready, "PRICE.UPPER", "510"))
    c = v["conflicts"][0]
    assert c["kind"] == "MATERIAL" and check(v, "R2") == "BLOCKED"
    url = f"/api/appraisals/{v['id']}/second-sources/{c['id']}/resolve"
    body = {"choice": "USE_OTHER", "fact_id": c["fact_id"], "rationale": "short"}
    assert client.post(url, json=body).status_code == 422
    body["rationale"] = "The exchange page is newer than the prospectus"
    assert client.post(url, json=body | {"fact_id": "old"}).status_code == 409
    v = view(client.post(url, json=body), 200)
    assert fact(v, "PRICE.UPPER")["raw"] == "510" and check(v, "R2") == "PASS"
    assert "500" in v["conflicts"][0]["resolution"]["not_used"]
    v = act(client, v, "submit")
    assert any(i["subject"].startswith("CONFLICT:") for i in v["review"]["to_sign"])
    # a later change to the fact reopens the question
    v = act(people("checker"), v, "return", text="Use the prospectus value")
    v = put(client, v, "PRICE.UPPER", "505")
    assert v["conflicts"][0]["open"]


# Submission and approval

def test_submit_lists_what_is_unsettled(client):
    v = view(client.post("/api/sample"))
    r = act(client, v, "submit", ok=False)
    assert r.status_code == 422 and "must be settled" in r.text
    kinds = {e["kind"] for e in v["exceptions"] if e["blocks"]}
    assert {"UNVERIFIED", "MISSING", "POLICY"} <= kinds


def test_full_path_to_approval(people, ready):
    maker, checker = people("maker"), people("checker")
    v = act(maker, ready, "submit")
    body = {"code": "PRICE.UPPER", "raw": "1", "base_version": 2, "reason": "x"}
    assert maker.post(f"/api/appraisals/{v['id']}/facts", json=body).status_code == 422, "locked"
    seen = v["review"]["content_hash"]
    assert act(checker, v, "approve", ok=False, content_hash=seen).status_code == 422, "amount not confirmed"
    v = confirm_all(checker, v)
    assert act(checker, v, "approve", ok=False, content_hash="0" * 64).status_code == 409
    v = act(checker, v, "approve", content_hash=seen)
    assert v["state"] == "APPROVED" and v["audit"]["intact"] and len(v["files"]) == 3
    r = maker.get(f"/api/appraisals/{v['id']}/files/IC_Note.docx")
    assert "IC_Note_v1.docx" in r.headers["content-disposition"]
    assert any("APPROVED" in p.text or "APPROVED" in "".join(t.text or "" for t in p._p.iter() if t.tag.endswith("}t"))
               for p in Word(BytesIO(r.content)).paragraphs)
    v = act(checker, v, "reopen", text="Price band was revised")
    assert (v["state"], v["version_no"]) == ("DRAFT", 2)
    again = maker.get(f"/api/appraisals/{v['id']}/files/IC_Note.docx", params={"version": 1})
    assert again.content == r.content, "the approved file never changes"


def test_return_makes_a_new_version(people, ready):
    v = act(people("maker"), ready, "submit")
    assert act(people("checker"), v, "return", ok=False, text="no").status_code == 422
    v = act(people("checker"), v, "return", text="Please re-check the price band")
    assert (v["state"], v["version_no"]) == ("DRAFT", 2)


def test_someone_who_edited_cannot_approve(people, ready, url):
    """Even after their role changes."""
    v = act(people("maker"), ready, "submit")
    with Session(ledger.make_engine(url)) as s:
        s.get(auth.User, "maker").role = "CHECKER"
        s.commit()
    item = v["review"]["to_sign"][0]
    assert "someone else" in act(people("maker"), v, "confirm", ok=False, subject=item["subject"], text="x" * 12).text
    r = act(people("maker"), v, "approve", ok=False, content_hash=v["review"]["content_hash"])
    assert "someone else" in r.text


def test_policy_change_after_submission_stops_approval(people, ready):
    v = confirm_all(people("checker"), act(people("maker"), ready, "submit"))
    confirm_policy(people)
    r = act(people("checker"), v, "approve", ok=False, content_hash=v["review"]["content_hash"])
    assert r.status_code == 409 and "policy" in r.text


def test_failed_rule_needs_a_recorded_conclusion(people, client, ready):
    v = put(client, ready, "RATING.GRADE", "BB", reason="Downgraded")
    assert check(v, "R1") == "FAIL"
    v = act(client, v, "submit")
    item = next(i for i in v["review"]["to_sign"] if i["subject"].startswith("CHECK:R1"))
    assert act(people("checker"), v, "confirm", ok=False, subject=item["subject"], text="").status_code == 422


def test_open_comment_stops_submission(people, client, ready):
    v = view(people("checker").post(f"/api/appraisals/{ready['id']}/comments", json={"text": "Which table?"}))
    assert act(client, v, "submit", ok=False).status_code == 422
    c = v["review"]["comments"][0]
    view(client.post(f"/api/appraisals/{v['id']}/comments/{c['id']}/settle"), 200)
    assert act(client, v, "submit")["state"] == "SUBMITTED"


def test_not_applicable_needs_a_reason_and_is_reported(client, ready):
    url = f"/api/appraisals/{ready['id']}/facts/not-applicable"
    body = {"code": "ISSUE.OFS_SHARES", "base_version": fact(ready, "ISSUE.OFS_SHARES")["version_no"]}
    assert client.post(url, json=body).status_code == 422
    v = view(client.post(url, json=body | {"reason": "Fresh issue only"}))
    assert fact(v, "ISSUE.OFS_SHARES")["status"] == "NOT_APPLICABLE"
    assert any(e["kind"] == "NOT_APPLICABLE" for e in v["exceptions"])


def test_stale_market_data_stops_submission(client, ready):
    def taken(hours):
        return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    url, data = f"/api/appraisals/{ready['id']}/documents", make([(50, 60, "Subscription"), (300, 60, "3.0")])
    params = {"filename": "nse.pdf", "kind": "NSE data"}
    assert client.post(url, params=params, content=data).status_code == 422, "needs a date"
    assert client.post(url, params=params | {"as_of": taken(-2)}, content=data).status_code == 422, "future"
    v = view(client.post(url, params=params | {"as_of": taken(48)}, content=data))
    assert not any(e["kind"] == "STALE_DATA" for e in v["exceptions"]), "not used yet"
    doc = next(d for d in v["documents"] if d["filename"] == "nse.pdf")
    v = put(client, v, "MARKET.SUBSCRIPTION", "3.0", document_id=doc["id"], verify=False)
    assert any(e["kind"] == "STALE_DATA" and e["blocks"] for e in v["exceptions"])


def test_audit_export_shows_old_and_new_value(client, ready):
    v = put(client, ready, "PRICE.UPPER", "505", reason="Revised band")
    r = client.get(f"/api/appraisals/{v['id']}/files/IPO_Working.xlsx")
    rows = [[c.value for c in row] for row in load_workbook(BytesIO(r.content))["Audit trail"].iter_rows(min_row=2)]
    head = rows[0]
    row = next(dict(zip(head, x)) for x in rows if x[head.index("New value")] == "505")
    assert (row["Original value"], row["Reason"], row["Person"]) == ("500", "Revised band", "maker")


def test_internal_documents_never_reach_the_ai(client, ready, monkeypatch):
    from attestra.ai import claude
    monkeypatch.setattr(claude, "ask", lambda *a: pytest.fail("sent"))
    v = view(upload(client, ready, make([(50, 60, "Limits")]), "policy.pdf", "Investment Policy"))
    doc = next(d for d in v["documents"] if d["kind"] == "Investment Policy")
    r = client.post(f"/api/appraisals/{v['id']}/documents/{doc['id']}/extract")
    assert r.status_code == 422 and "not sent" in r.text


def test_document_details_and_confidence_are_recorded(client):
    from test_pages import TABLE, make
    v = view(client.post("/api/appraisals", json={"company": "X", "latest_fy": 2026}))
    url = f"/api/appraisals/{v['id']}/documents"
    post = lambda n, **q: client.post(url, params={"filename": "a.pdf", **q}, content=make(TABLE + [(50, 400, f"copy {n}")]),
                                      headers={"Content-Type": "application/pdf"})
    assert post(1, kind="Investment Policy", level="PUBLIC").status_code == 422, "internal papers cannot be public"
    assert post(2, kind="RHP", level="SECRET").status_code == 422
    d = view(post(3, kind="RHP", owner="Lead manager", edition="8 October 2026"))["documents"][0]
    assert (d["owner"], d["edition"], d["confidentiality"], d["internal"]) == ("Lead manager", "8 October 2026", "PUBLIC", False)
    d = view(post(4, kind="Other", level="CONFIDENTIAL"))["documents"][1]
    assert d["internal"]
    assert client.post(f"{url}/{d['id']}/extract").status_code == 422, "confidential files never reach the AI service"


def test_confidence_counts_source_checks(client):
    v = view(client.post("/api/sample"))
    f = next(f for f in v["facts"] if f["code"] == "FIN.PAT" and f["period"] == "FY2026")
    assert len(f["current"]["confidence"]) == 5 and all(c["ok"] for c in f["current"]["confidence"])
    typed = view(client.post(f"/api/appraisals/{v['id']}/facts", json={
        "code": "FIN.PAT", "period": "FY2026", "raw": "1", "scale": "CRORE", "source": "Typed", "page": 1, "row_label": "PAT",
        "column_header": "FY2025", "reason": "Test", "base_version": f["current"]["version_no"]}))
    f = next(f for f in typed["facts"] if f["code"] == "FIN.PAT" and f["period"] == "FY2026")
    assert [c["ok"] for c in f["current"]["confidence"]] == [False, False, False, True, False]


def test_offer_for_sale_only_counts_the_fresh_issue_as_zero(people, client, ready):
    f = fact(ready, "ISSUE.FRESH_AMOUNT", "-")
    v = view(client.post(f"/api/appraisals/{ready['id']}/facts/not-applicable", json={
        "code": "ISSUE.FRESH_AMOUNT", "period": "-", "base_version": f["version_no"], "reason": "Offer for sale only"}))
    got = {(r["code"], r["case"]): r["display"] for r in v["results"]}
    assert got["POST_ISSUE_SHARES", "UPPER"] == "5,00,00,000" and got["POST_ISSUE_MCAP", "UPPER"] == "₹2,500.00 cr"
    assert not any(c["status"] == "BLOCKED" for c in v["checks"])
    v = act(client, v, "submit")
    assert any("counted as zero" in i["text"] for i in v["review"]["to_sign"]), "a checker must confirm it"
    r = act(people("checker"), v, "approve", ok=False, content_hash=v["review"]["content_hash"])
    assert r.status_code == 422


def test_a_loss_after_the_last_full_year_is_shown_and_signed(people, client, ready):
    rule = lambda v: next(c for c in v["checks"] if c["rule_id"] == "R3")
    assert "₹16.00 cr" in rule(ready)["actual"]
    v = put(client, ready, "INTERIM.PAT", "(7)", scale="CRORE")
    r3 = rule(v)
    assert r3["status"] == "PASS" and "a loss" in r3["actual"] and "made a loss since" in r3["trace"]
    assert any("loss after the last full year" in e["detail"] for e in v["exceptions"])
    v = act(client, v, "submit")
    assert any(i["subject"].startswith("INTERIM:") and i["needs_remark"] for i in v["review"]["to_sign"])


def test_ebitda_leaves_out_exceptional_items_when_they_are_known(client, ready):
    ebitda = lambda v: next(r for r in v["results"] if r["code"] == "EBITDA" and r["period"] == "FY2026")
    v = put(client, ready, "FIN.PBEI", "85", "FY2026", scale="CRORE", column_header="Fiscal 2026")
    assert ebitda(v)["display"] == "\u20b9105.00 cr"
    old = fact(v, "FIN.PBEI", "FY2026")
    v = view(client.post(f"/api/appraisals/{v['id']}/facts/not-applicable", json={"code": "FIN.PBEI", "period": "FY2026",
             "base_version": old["version_no"], "reason": "Not printed"}))
    assert ebitda(v)["display"] == "\u20b9100.00 cr" and "Profit before tax was used" in ebitda(v)["detail"]


def test_peer_median_waits_for_every_peer_and_falls_back(client, ready):
    result = lambda v, code: next(r for r in v["results"] if r["code"] == code and r["case"] in {"-", "UPPER"})
    v = put(client, ready, "PEER.NAME", "Fourth Limited", "PEER4")
    v = put(client, v, "PEER.PE", "50", "PEER4", verify=False)
    assert result(v, "PEER_MEDIAN")["status"] == "BLOCKED_INPUT"
    f = fact(v, "PEER.PE", "PEER4")
    v = view(client.post(f"/api/appraisals/{v['id']}/facts/{f['id']}/decision", json={"verified": True}), 200)
    assert result(v, "PEER_MEDIAN")["display"] == "43.00x"
    for i in range(1, 5):
        old = fact(v, "PEER.PE", f"PEER{i}")
        v = view(client.post(f"/api/appraisals/{v['id']}/facts/not-applicable", json={"code": "PEER.PE", "period": f"PEER{i}",
                 "base_version": old["version_no"], "reason": "Loss"}))
    assert result(v, "PEER_MEDIAN")["status"] == "MISSING_INPUT"
    assert result(v, "PE_PREMIUM")["display"] == "12.50%" and "Peer average P/E was used" in result(v, "PE_PREMIUM")["detail"]


def test_bank_figures_follow_into_the_next_appraisal_to_be_verified(client):
    def new(company):
        return view(client.post("/api/appraisals", json={"company": company, "latest_fy": 2026}))

    first = new("First Limited")
    put(client, first, "BANK.NET_WORTH", "1000", scale="CRORE", source="Balance sheet", page=1, row_label="Net worth")
    second = new("Second Limited")
    v = next(f["current"] for f in second["facts"] if f["code"] == "BANK.NET_WORTH")
    assert (v["status"], v["raw"]) == ("PROPOSED", "1000")
    assert "First Limited" in v["reason"]
