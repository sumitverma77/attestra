"""Checks a fresh local deployment through its HTTPS address. Used by CI. Usage: python deploy/smoke.py first|again"""
import http.cookiejar
import json
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

SITE, PASSWORD = "https://localhost", "smoke-test-password"
PDF = b"""%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>>>endobj
4 0 obj<</Length 45>>stream
BT /F 12 Tf 50 700 Td (Total equity 5.00) Tj ET
endstream endobj
5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj
trailer<</Root 1 0 R>>
%%EOF"""
jar = http.cookiejar.CookieJar()
trust_anyone = ssl._create_unverified_context()  # localhost gets a self-made certificate
web = urllib.request.build_opener(urllib.request.HTTPSHandler(context=trust_anyone), urllib.request.HTTPCookieProcessor(jar))


def call(path, body=None, data=None):
    data = json.dumps(body).encode() if body is not None else data
    try:
        with web.open(urllib.request.Request(SITE + path, data, {"Content-Type": "application/json"})) as r:
            return r.status, r.read(), r
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e


def check(what, ok):
    print("ok  " if ok else "FAIL", what)
    if not ok:
        sys.exit(1)


env = dict(line.split("=", 1) for line in Path(".env").read_text().splitlines() if "=" in line and line[0] != "#")
if sys.argv[1] == "first":
    status, page, r = call("/")
    check("the screens load over HTTPS", status == 200 and b"<title>Attestra" in page and r.headers["X-Frame-Options"] == "DENY")
    with web.open("http://localhost/") as r:
        check("plain HTTP is sent to HTTPS", r.url.startswith("https://"))
    admin = {"name": "admin", "password": PASSWORD, "test_accounts": True}
    check("setup without the code is refused", call("/api/setup", admin)[0] == 422)
    check("setup with the code works", call("/api/setup", admin | {"code": env["ATTESTRA_SETUP_CODE"]})[0] == 200)
    check("the sign-in cookie is sent over HTTPS only", all(c.secure for c in jar) and len(jar) == 1)
check("sign-in works", call("/api/login", {"name": "maker", "password": PASSWORD})[0] == 200)
if sys.argv[1] == "first":
    status, body, _ = call("/api/appraisals", {"company": "Smoke Test", "latest_fy": 2026})
    check("an appraisal can be made", status == 201)
    status, body, _ = call(f"/api/appraisals/{json.loads(body)['id']}/documents?filename=a.pdf&kind=RHP", data=PDF)
    check("a document can be uploaded", status == 201)
found = [a for a in json.loads(call("/api/appraisals")[1]) if a["company"] == "Smoke Test"]
check("the appraisal is there", len(found) == 1)
v = json.loads(call(f"/api/appraisals/{found[0]['id']}")[1])
check("its document and audit trail are intact", len(v["documents"]) == 1 and v["audit"]["intact"])
status, png, _ = call(f"/api/appraisals/{v['id']}/documents/{v['documents'][0]['id']}/pages/1/image")
check("its page can be shown", status == 200 and png[:4] == b"\x89PNG")
