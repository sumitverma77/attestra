def view(r, status=201):
    assert r.status_code == status, r.text
    return r.json()


def fact(v, code, period="-"):
    return next(f for f in v["facts"] if (f["code"], f["period"]) == (code, period))["current"]


def check(v, rule):
    return next(c for c in v["checks"] if c["rule_id"] == rule)["status"]


def pe(v):
    return next(r for r in v["results"] if r["code"] == "PE_POST" and r["case"] == "UPPER")


def test_verifying_one_fact_releases_what_depends_on_it(client):
    v = view(client.post("/api/sample"))
    assert check(v, "R3") == "BLOCKED"
    assert pe(v)["status"] == "BLOCKED_INPUT" and pe(v)["display"] is None
    pat = fact(v, "FIN.PAT", "FY2026")
    v = view(client.post(f"/api/appraisals/{v['id']}/facts/{pat['id']}/decision", json={"verified": True}), 200)
    assert check(v, "R3") == "PASS" and pe(v)["display"] == "45.00x"
    assert v["audit"]["intact"]


def test_changing_a_verified_fact_blocks_again_and_needs_a_reason(client):
    v = view(client.post("/api/sample"))
    url = f"/api/appraisals/{v['id']}/facts"
    body = {"code": "PRICE.UPPER", "raw": "510", "base_version": fact(v, "PRICE.UPPER")["version_no"]}
    assert client.post(url, json=body).status_code == 422
    v = view(client.post(url, json=body | {"reason": "Revised band"}))
    assert check(v, "R2") == "BLOCKED"
    assert client.post(url, json=body | {"reason": "again"}).status_code == 409


def test_citation_is_required_to_verify(client):
    v = view(client.post("/api/appraisals", json={"company": "X", "latest_fy": 2026}))
    url = f"/api/appraisals/{v['id']}/facts"
    v = view(client.post(url, json={"code": "FIN.PAT", "period": "FY2026", "raw": "5", "scale": "CRORE"}))
    decision = f"{url}/{fact(v, 'FIN.PAT', 'FY2026')['id']}/decision"
    r = client.post(decision, json={"verified": True})
    assert r.status_code == 422 and "page" in r.json()["detail"]
    assert client.post(decision, json={"verified": False}).status_code == 422


def test_bad_input_is_refused(client):
    v = view(client.post("/api/appraisals", json={"company": "X", "latest_fy": 2026}))
    for body in ({"code": "NOPE", "raw": "1"}, {"code": "FIN.PAT", "period": "FY2019", "raw": "1"},
                 {"code": "PRICE.UPPER", "raw": "5", "scale": "LAKH"}, {"code": "PRICE.UPPER", "raw": "-5"},
                 {"code": "ISSUE.LOT_SIZE", "raw": "1.5"}, {"code": "RATING.GRADE", "raw": "GOOD"}):
        assert client.post(f"/api/appraisals/{v['id']}/facts", json=body).status_code == 422, body


def test_facts_of_another_appraisal_are_out_of_reach(client):
    one, two = view(client.post("/api/sample")), view(client.post("/api/sample"))
    f = fact(one, "FIN.PAT", "FY2026")
    url = f"/api/appraisals/{two['id']}/facts/{f['id']}/decision"
    assert client.post(url, json={"verified": True}).status_code == 422


def test_working_downloads(client):
    v = view(client.post("/api/sample"))
    r = client.get(f"/api/appraisals/{v['id']}/files/IPO_Working.xlsx")
    assert r.status_code == 200 and r.content[:2] == b"PK"
