# Attestra

Evidence-backed IPO appraisal. Every number in the working traces to a verified source, and policy checks use verified facts only.

**Status:** early build. Uses a fictional sample company. No real issuer data is included.

## What works

- **Evidence ledger:** values are stored as printed, with source, page, row and column. Every change is a new version.
- **Verification:** unverified or rejected facts never reach a calculation or policy check.
- **Calculations:** growth, margins, returns and valuation at both ends of the price band, in exact decimal arithmetic.
- **Policy checks:** seven rules and three exposure limits. A check with unsettled inputs is blocked, never passed.
- **IPO Working:** an Excel file with live formulas and citations.
- **Audit trail:** hash-chained events.

## Not built yet

- PDF upload, page highlighting and OCR
- AI-assisted extraction
- Conflict resolution between sources
- IC Note, submission and maker-checker approval
- Login. The "Acting as" menu is a stand-in, so do not put this on a network or enter confidential data.

Policy clause references and the issuer, annual and overall limits are empty until the bank's Investment Policy extract is available. They are edited in `backend/attestra/policy_pack.json`.

## Run it

Needs Python 3.12+ and Node 22+.

```
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -e "backend[dev]"
npm --prefix frontend ci
npm --prefix frontend run build
uvicorn --factory attestra.api:create_app
```

Open http://127.0.0.1:8000 and choose **Create sample appraisal**.

Data goes to a local SQLite file. For PostgreSQL, set `DATABASE_URL=postgresql+psycopg://user:password@host/dbname`.

On Windows, use a short folder path such as `C:\dev\attestra`. Deeply nested folders can break the install.

## Test

```
cd backend
pytest
```

The answer key in `tests/test_golden.py` is worked out separately from the engine. The Excel formulas are recalculated by an independent library and compared. CI runs the tests on SQLite and PostgreSQL.

The full design is in [docs/blueprint.md](docs/blueprint.md).
