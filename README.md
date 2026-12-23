# Attestra

Evidence-backed IPO appraisal. Every number in the working traces to a verified source, and policy checks use verified facts only.

**Status:** working prototype. It ships with a fictional sample company. No real issuer data is included. The table reader has been measured on a small sample (see below); time saved has not been measured.

![Attestra overview of an appraisal: progress, policy checks and key ratios, shown for the fictional sample company](docs/screens/03-maker-overview.png)

**[User guide with screenshots of every page and role](docs/guide.md)**

## What works

- **Sign-in and roles:** maker, checker, compliance, viewer and admin. Viewers can open approved notes only.
- **Evidence ledger:** values are stored as printed, with source, page, row and column. Every change is a new version.
- **Documents:** upload a PDF with its source owner, version and confidentiality, search it, and click a number to capture its value, row, column and scale. The server confirms the value is really at that place.
- **Source confidence:** every value shows which source checks it passes, such as whether it matches the page and sits in the right year's column. Nothing is estimated.
- **Scanned pages:** read on this machine (OCR) and always flagged for a check by eye.
- **Overview:** shows what is done, what is left and who does the next step. Facts can be checked one after another, each beside its page.
- **Find facts in tables:** reads known rows from financial tables on this machine, without AI. It also reads the months since the last full year and the table of listed peers. It skips standalone statements and earlier part-years, and reports pages that show a different value.
- **Facts from sentences:** the same button reads the segment, directors, promoters, use of the money, category split, lead managers and dates from the document's text. It suggests an answer on defaults from the company's own statement, and points to the page that counts legal cases. A person answers both.
- **Automatic approval:** a value is approved without a person when it is matched to its place on a page and nothing contradicts it. A second document, another page or figures that add up confirm it, or it is marked as found only once. Scans, AI suggestions and worked-out values need that confirmation or a person. If a later document differs, the approval is withdrawn. A value that a person changed or rejected is never approved automatically. The bank's own data and judgements always need a person. The rules are in `workflow/proof.py`.
- **AI suggestions (optional):** the AI points at a place on a page, and code reads the value from that place. A person must verify every suggestion. Only documents marked public can be sent.
- **Conflicts:** record a second source for a fact. Equal values are linked, rounding differences need a confirmation, and anything that matters blocks the dependent checks until someone decides and says why.
- **Calculations:** growth, margins, returns, valuation, the peer median and anchor allocation, in exact decimal arithmetic. EBITDA starts from profit before exceptional items when the document prints it.
- **Loss since the last full year:** shown with the profitability rule, listed under Open items and confirmed by the checker with a remark.
- **Policy checks:** twelve rules and four limits, with the share of each limit used and the headroom. Mainboard and SME issues follow their own rules. The holding and concentration rules are tested on the expected allotment, and the check names the subscription below which they would breach. Limits are a share of the bank's net worth or capital. Conditions such as legal cases are answered by a person with a source. A check with unsettled inputs is blocked, never passed. One compliance officer writes the rules and another approves them.
- **IC Note (Word):** every number comes from a fact, calculation or policy rule and carries a tag naming it. A typed number is flagged and stops submission. The recommendation is left to the authorised officer.
- **IPO Working and exception report (Excel):** live formulas, citations, conflicts, open items and the full audit trail with old and new values.
- **Output templates:** upload the bank's own Word or Excel layout with references such as `{{FIN.PAT@LATEST}}`. One compliance officer uploads it, another previews and approves it. Word notes get a list of sources at the end, and Excel files keep the standard sheets after the bank's own. Files with macros, outside links or references that cannot be filled are refused.
- **Scenarios:** what-if calculations on a copy of the data. They never change the appraisal.
- **Maker-checker:** submission is refused while anything critical is open. The checker confirms each sensitive item, and nobody can approve a version they edited. Approved files are stored and never change.
- **Audit trail:** hash-chained events. Altering one breaks the chain.

## Before real use

- The Investment Policy clauses, limits and SME rules are confidential, so they are not included. Compliance enters them under **Policy rules**, or fills the form from a rules file, and a second officer approves them. Nothing can be submitted until then.
- NSE data is treated as stale after one day. This is a placeholder until the policy says otherwise (`FRESH_DAYS` in `backend/attestra/workflow/cases.py`).
- To let other people connect, follow [docs/deploy.md](docs/deploy.md), or [docs/aws.md](docs/aws.md) for AWS with Terraform and a release pipeline. It sets up HTTPS, PostgreSQL, backups and a code that protects first-time setup. An admin can reset passwords. There is no single sign-on yet.
- The audit hash is printed in each file. Copies held outside the app are what reveal a rewritten database; there is no separate write-once log.
- AI suggestions have been tested with a stand-in service only. The table reader was measured on three real prospectuses it had never seen (the three newest on SEBI's list on 12 December 2026: two manufacturers and one lender). Of 81 yearly figures it got 75 right (93%), 0 wrong, and left 6 blank. After fixes it gets 78 right on those same files, but only the first score is a fair measure. The last 3 are a total that the prospectus never prints, so the reader points to its two parts. The sample is small, and it covers only nine financial items, not prices, promoter holdings or text such as risks.

## Limits of page reading

Row, column and scale are suggested by rules, and can be wrong on unusual layouts such as merged or rotated cells. They are shown for a person to check before verifying.

Page reading uses PyMuPDF, which is licensed under AGPL or a commercial licence. Check that this suits you before distributing or hosting the app.

## Where things are

```
backend/attestra/
  api/         web addresses, one file per area
  core/        fields, numbers, calculations, policy checks (no database or network)
  documents/   reading PDFs, tables and anchor letters
  ai/          the optional Claude service
  workflow/    an appraisal from draft to approval, conflicts, scenarios, the sample
  outputs/     Word note, Excel working, the bank's templates
  store/       database: facts, documents, audit trail, users, policy versions
  data/        default policy rules and note layout
backend/tests/ tests
frontend/src/  App.jsx, screens/ (one file per screen), components/ (shared parts)
infra/         AWS, with Terraform
deploy/        running on any server with Docker
docs/          guides and the design
.github/       tests and releases
```

| To add | Change |
|---|---|
| A field | `core/fields.py`, and its row labels in `documents/finder.py` if the reader should find it |
| A calculation | `core/calc.py`, with its answer in `tests/test_golden.py` |
| A policy rule | `data/policy_pack.json` and `core/policy.py` |
| A note section | `data/note_template.json` |
| Something stored | the table in the code, then a migration (see below) |
| A web address | the matching file in `api/` |
| A screen | a file in `frontend/src/screens/`, listed in `App.jsx` |

## Database migrations

The app brings its database up to date when it starts, using Alembic. All missing migrations are applied, or none. On a laptop (SQLite), a copy named `...-before-upgrade-from-...` is saved next to the database first. On a server, each release starts with a backup.

To change a table, edit the code and then, in `backend`:

```
alembic upgrade head
alembic revision --autogenerate --rev-id 0003 -m "Add branch"
```

Read the new file in `attestra/store/migrations/versions` before using it. A test fails if a table changed and the migration is missing.

**Only add.** If a release fails, the previous version goes back to work on the same database, so a migration must not remove or rename anything the previous version uses. A new column needs a default (`server_default`) or must allow empty values.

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

Open http://127.0.0.1:8000. The first visit sets up the administrator account. Tick the test accounts box to try every role, or add them later under **People**.

### Try the whole flow

1. Sign in as `compliance1`, open **Policy rules**, fill in the clauses, limits and SME rules (or load a rules file), and save.
2. Sign in as `compliance2` and approve that version.
3. Sign in as `maker` and choose **Create sample appraisal**. Verify the FY2026 profit, then add and verify the proposed application amount.
4. Submit it under **Review**.
5. Sign in as `checker`, confirm each item and approve. Download the files.

### Use your own output layout

1. Sign in as a compliance officer, open **Templates** and download a starter file.
2. Restyle it in Word or Excel. Keep the references you need and delete the rest. `LATEST`, `PRIOR` and `EARLIEST` are the three years, `LOWER` and `UPPER` the price band.
3. Upload it. The other compliance officer previews it with an appraisal and approves it.

In Excel, money is filled in ₹ crore as a real number, so your own formulas can use it. Attestra does not check your formulas or fixed numbers; it lists them for the approver. Shapes and text boxes in Excel templates are not kept.

### AI suggestions

Optional. The app can use the Claude API or the OpenAI API, with your own account.

Claude (the default):

```
ant auth login     # or set ANTHROPIC_API_KEY
```

The default model is `claude-opus-5-5`. If the model declines a request, the API may retry it on a fallback model.

OpenAI: set `OPENAI_API_KEY` and `ATTESTRA_AI_PROVIDER=openai`. The default model is `gpt-6.2-sol`.

Then start the app. Set `ATTESTRA_AI_MODEL` to use another model. Either way the AI only points at numbers on the page and drafts text; it never supplies a number, and only documents marked public are sent.

Data goes to a local SQLite file. For PostgreSQL, set `DATABASE_URL=postgresql+psycopg://user:password@host/dbname`.

On Windows, use a short folder path such as `C:\dev\attestra`. Deeply nested folders can break the install.

## Test

```
cd backend
pytest
```

The answer key in `tests/test_golden.py` is worked out separately from the engine. The Excel formulas are recalculated by an independent library and compared. CI runs the tests on SQLite and PostgreSQL.

The full design is in [docs/blueprint.md](docs/blueprint.md).
