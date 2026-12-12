# Attestra — Implementation Blueprint v3

*Reviews `Attestra_Product_Spec_v2.md` section by section. Where this document contradicts v2, **this document wins**.*

> **Contents.** §0–§1 stress test · §2 data model · §3 end-to-end workflow · §4 number firewall · §5 calculation engine · §6 policy engine · §7 Proposed Application Amount vs scenarios · §8 conflict intelligence · §9 maker-checker and audit · §10 REST API · §11 UI · §12 MVP scope · §13 build plan · §14 demo · §15 bank review · §16 open decisions.
>
> **Labels used throughout:** **[REQ]** requirement from the problem statement · **[DESIGN]** our proposed design · **[FALLBACK]** demo-only fallback, not a production capability · **[FUTURE]** out of MVP scope. Nothing in this document is implemented yet; a feature is done only when its §12 test cases pass.
>
> Tonbo values, page numbers and policy clause numbers are still placeholders (`⟨…⟩`). No source documents beyond the problem statement have been reviewed.

---

## 0. The five most serious problems found in v2

These are design faults, not polish items. Each one would be found by a careful bank reviewer.

1. **The spec contradicts itself on R5/R6 and the scenario.** v2 says scenarios "never change appraisal facts", but the policy checks R5 (bank holding < 1%), R6 (₹50 cr concentration) and the issuer/annual limits **need a proposed amount** to be evaluated at all. So the official policy result would depend on a hypothetical sandbox. → Fix: a separate, Maker-entered **Proposed Application Amount**, recorded as an appraisal input with its own audit trail (§1.9).
2. **"The number string appears on the cited page" proves almost nothing.** "100", "10", "2025" appear dozens of times on any RHP page. The validator would pass a value taken from the wrong row or wrong year. → Fix: **cell binding**: the value must sit where the row label and the column header intersect (§1.1).
3. **The `fact` table is described as both insert-only and stateful.** Verification and conflicts change a fact's status, which is an update. → Fix: split identity (`extracted_fact`) from immutable history (`fact_version`) (§2).
4. **In the v2 demo, the Checker edits a value and then approves.** That defeats maker-checker: the person approving has made the change. → Fix: anyone who edits a version can't approve it (§1.10).
5. **The Excel cross-check is not independent.** If the engine expression and the Excel formula are both generated from the same `calc_def`, a wrong formula is wrong in both places and they agree. → Fix: an independent test oracle plus property tests; the Excel check proves *rendering*, not *correctness* (§1.6).

---

## 1. Stress test

Format for each area: **Failure scenario → Impact → Design correction.** Severity: 🔴 would produce a wrong number or wrong policy outcome · 🟠 would weaken audit or trust · 🟡 usability or demo risk.

### 1.1 Evidence Ledger and page-level citations

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 L1 | The LLM returns PAT = "⟨x⟩" for FY⟨n⟩, citing page p. The string "⟨x⟩" does appear on page p, but in the FY⟨n−1⟩ column, or in the *standalone* statement on the same page. The validator passes. | A wrong year or wrong basis enters calculations as VERIFIED-ready. Growth, margins and R3 (profitability) are all affected. | **Cell binding.** For table facts, store `row_label_bbox`, `col_header_bbox` and `value_bbox`. Validation requires: the value bbox overlaps the row band of a label matching the field's synonyms, **and** the column band of a header matching the period. The statement title above the table must match the basis (consolidated/standalone). A string match alone gives `citation_strength = WEAK`, which can't reach VERIFIED without a human. |
| 🔴 L2 | Negative numbers printed as `(12.34)`; Indian grouping `1,23,456.78`; footnote markers `456.7⁽¹⁾`; a dash `–` meaning zero; values split across two lines. | Sign errors (a loss read as a profit flips R3), or valid values rejected as "not found". | A single deterministic `parse_indian_number()` with a test table covering every one of these forms. Store `value_raw` exactly as printed and `value_decimal` separately. Keep `sign_source` (`parentheses`/`minus`/`none`). A dash is stored as `NIL`, never as 0, unless a human confirms it. |
| 🔴 L3 | Scale is printed once at the top of a table that starts on page p and continues on p+1. The page p+1 value has no scale nearby. | Off by 10× or 100× (₹ million vs ₹ lakh vs ₹ crore). The most common manual error, now automated. | Scale is a property of the **table**, not the cell. The `table_region` keeps its scale, and continuation tables inherit it explicitly (`continued_from_table_id`). If no scale is found → REJECTED. Never assume a default. |
| 🟠 L4 | An RHP addendum or corrigendum is uploaded later and changes a figure. The old citation still points to the original RHP. | The note cites a superseded figure. | `document.supersedes_document_id`. When a superseding document is ingested, every fact citing the old one is marked `SOURCE_SUPERSEDED`, and calculations depending on them become BLOCKED until re-verified. |
| 🟠 L5 | OCR bboxes on a scanned ad don't line up with the rendered page image (different DPI or rotation). | The highlight lands in the wrong place. The analyst stops trusting the viewer. | Store bboxes in **PDF points, normalised to page size (0–1)**, with page rotation applied. Render from that single coordinate system. Show "approximate location" for fuzzy OCR matches. |
| 🟠 L6 | The LLM's self-reported "confidence: 0.95" is used to decide what needs review. | LLM confidence is uncalibrated. Wrong values with high confidence go unreviewed. | **Don't store LLM confidence as the confidence.** Compute it from deterministic signals: cell binding strong/weak, OCR word confidence, rule-based vs LLM extraction, agreement with other sources. Store the LLM's number only as a diagnostic. |
| 🟡 L7 | The same field is extracted twice from the same document (summary table on p.⟨a⟩ and full statement on p.⟨b⟩) with slightly different rounding. | False "conflict" within one document. | Allow several citations per fact version. Same-document duplicates are compared as **corroboration**, not as conflicts, unless they differ beyond tolerance. |

### 1.2 Source hierarchy and field-level source selection

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 H1 | Total issue size: the RHP says "up to ₹⟨a⟩ cr" (fresh) and the NSE post-anchor document shows the final figure after pricing. The static hierarchy picks the RHP because it ranks first. | Market cap and free float use a pre-pricing figure. R2/R4 are evaluated on the wrong number. | Hierarchy is **per field family and time-aware**. Each `field_def` has a `source_rule`: `PREFER_RANK`, `PREFER_LATEST_OFFICIAL`, or `MUST_AGREE`. Issue-size fields use `PREFER_LATEST_OFFICIAL`, with the earlier value kept and shown as "Superseded". |
| 🔴 H2 | The RHP says "up to ₹⟨a⟩ cr" (a cap), the ad says the actual figure. The system compares them as equal-or-not. | Every "up to" figure becomes a false conflict, or a cap is used as the actual value. | Record a `qualifier` on each fact: `EXACT`, `UP_TO`, `AT_LEAST`, `APPROX`, `RANGE`. An `UP_TO` value doesn't conflict with any smaller `EXACT` value; it's a consistency check (`exact ≤ cap`). |
| 🟠 H3 | A Chittorgarh snapshot (rank 5) has the correct lot size, but the NSE PDF (rank 2) was OCR'd badly. The system suggests the NSE value. | The suggestion is wrong because of OCR noise, not because the source is wrong. | A suggestion is only made from a candidate with `citation_strength = STRONG`. Weak OCR candidates can **raise** a conflict but can't **win** one automatically. The UI says so. |
| 🟠 H4 | An analyst accepts a value from a "previous note" (rank 6) to unblock a field quickly. | A previous company's number enters the note. This is the carry-over error v1 warned about. | Rank 6 sources are `evidence_eligible = false` in the schema. The API rejects a resolution that selects them. They can be shown for format reference only. |
| 🟡 H5 | Two documents of the same rank disagree (FE ad vs Jansatta ad). | The hierarchy can't choose. | A tie at the top rank is always a conflict that needs a human. Never fall back to "first uploaded". |

### 1.3 Equivalent / Immaterial / Material classification

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 M1 | Issue size differs by 0.04% (Immaterial under v2's ±0.05% rule), but that difference moves post-issue market cap from ₹1,999.9 cr to ₹2,000.1 cr. | R2 flips between FAIL and PASS based on a difference labelled "not important". | **Materiality is also impact-based.** After classification by tolerance, run the policy engine with each candidate value. If any rule or limit status differs between candidates → **Material**, regardless of tolerance. This is cheap (a few dozen rules) and is the single most defensible design choice in the conflict system. |
| 🔴 M2 | Relative tolerance on a near-zero value: PAT = ₹0.4 cr vs ₹0.6 cr is a 50% difference, but PAT = ₹0.004 cr vs ₹−0.004 cr crosses zero. | Sign flips are judged by percentage and may pass as small. | Tolerance = `max(abs_tol, rel_tol × |value|)`, **and** any sign difference is Material. Zero vs non-zero is Material. |
| 🟠 M3 | Equivalent values are "auto-linked, no exception". Normalisation has a bug (lakh treated as million). | Two different values look equivalent; nobody looks. | Equivalent links are recorded and shown (collapsed). The golden-set tests include deliberate scale traps. |
| 🟠 M4 | Tolerances are edited during an appraisal to make a conflict go away. | A material conflict is reclassified quietly. | Tolerances live in `field_def`, which is versioned. An appraisal locks the field-definition version, just as it locks the policy version. Changing it is an audited event and re-classifies every conflict. |

### 1.4 Number firewall

v2 says: "every number in AI text must match a value in the referenced fact set (after formatting)". This is fragile in both directions.

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 F1 | The LLM writes "PAT grew 25%". 25 happens to match an unrelated fact (e.g. 25 anchor investors). The firewall passes it. | A made-up growth figure is in the note, apparently checked. | **Don't match numbers; ban them.** The LLM is instructed to write placeholders only (`{{calc:CALC.PAT_GROWTH.FY25}}`). The firewall rejects **any** digit in the LLM's raw output, apart from a small allow-list (see F2). Only the renderer inserts numbers, from fact or calc IDs. The LLM can't produce a number that reaches the document. |
| 🟠 F2 | Legitimate digits: "FY2025", "Section 32", "three-year", "Schedule III", "COVID-19". | False blocks frustrate the analyst. | Allow-list by pattern: fiscal-year tokens, statute section references, and spelled-out counts. Every allow-listed token is also logged. Anything else must be a placeholder. |
| 🔴 F3 | The **analyst** edits the narrative and types "₹412.7 cr". | The firewall is bypassed by a human edit, and the number has no source. | Human edits go through the same check. A typed number must either be converted to a placeholder (the editor offers "link to fact…") or be marked `UNSOURCED_HUMAN_NUMBER`, which raises a Major exception and is shown in the exception report. It is never silently allowed. |
| 🟠 F4 | The LLM writes "strong double-digit growth" or "nearly doubled". | A quantitative claim with no number escapes the firewall. | A second check: a list of quantitative phrases (doubled, tripled, double-digit, highest, lowest, leading, largest) triggers a **claim check**. The sentence must reference a calc that supports it, or it's flagged for review. Accept that this is heuristic; label it so. |
| 🟠 F5 | A placeholder references a fact that is BLOCKED or CONFLICTED. | The renderer prints an unresolved value. | The renderer prints `⟦unresolved: FIN.PAT.FY25 – conflict C-07⟧` in red, and the document is watermarked DRAFT. Unresolved placeholders block "Submit". |

### 1.5 Deterministic calculation engine

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 C1 | P/E uses post-issue shares × price ÷ PAT, but PAT is for a 6-month stub period. | P/E is roughly half what it should be. | Every input has `period_type` (`FY`, `H1`, `Q`, `TTM`, `POINT_IN_TIME`). Each calc declares the period types it accepts. P/E accepts only `FY` or `TTM`. A stub input → flag `NON_COMPARABLE_PERIOD` and no result. Annualising a stub is never automatic; it's a separate, labelled calc that a human must choose. |
| 🔴 C2 | Market cap at the upper band uses post-issue shares that were themselves computed at the lower band (fresh issue ₹ ÷ price). | A mismatch between price and share count. | Share count is a **function of price**: `post_issue_shares(price) = pre_issue_shares + fresh_issue_amount / price` (rounded according to the RHP's own method). Every valuation calc takes `price_case` (LOWER/UPPER/FINAL) as a parameter and passes it through the whole calc tree. |
| 🟠 C3 | Rounding is applied at intermediate steps. | Small differences from the sample working. Judges check "100% formula accuracy". | Compute on unrounded `Decimal` with a fixed context (precision 34, ROUND_HALF_EVEN). Round only for display. Store `value_unrounded` and `display_value` separately. Document the rounding rule. |
| 🟠 C4 | A ratio has a negative denominator (negative equity → ROE; negative EBITDA → EV/EBITDA). | A meaningless number is shown as if valid. | Guards per calc: `NEG_DENOMINATOR → result = NULL, flag = NOT_MEANINGFUL`. The UI shows "n.m." with the reason, as analysts already write by hand. |
| 🟡 C5 | A new IPO needs a calc that isn't in the registry. | Analysts go back to Excel. | Allow calc definitions to be added, versioned and approved (like policy rules). For MVP, a fixed registry is fine; say so. |

### 1.6 Excel formula cross-check

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 X1 | The engine expression and the Excel formula are both generated from one `calc_def`. A wrong formula (e.g. EV without subtracting cash) gives the same wrong value in both. | The cross-check passes and creates false confidence. | Be honest about what it checks: **it proves the Excel matches the engine** (no rendering, cell-reference or rounding bug). Correctness comes from a separate source: a hand-written **oracle** (unit tests per calc with expected values computed independently by a team member from the RHP), plus a review of each formula by a finance-literate teammate. Present it as two separate checks. |
| 🟠 X2 | LibreOffice recalculates with IEEE floating point; the engine uses Decimal. Differences at the 15th significant digit. | False "mismatch" blocks the export. | Compare with `abs(a−b) ≤ max(1e-9, 1e-12 × |a|)`. Log the largest difference seen. |
| 🟠 X3 | Excel's functions behave differently from the engine (`ROUND` half-up vs half-even; integer division of lots). | Real mismatch on rounding-sensitive values (lots, shares). | Use only a small, tested subset of Excel functions in generated formulas. `ROUNDDOWN` for lots. Unit-test each function's equivalence. |
| 🟠 X4 | The analyst edits the downloaded Excel and circulates it. | A version outside the system looks official. | The Excel is an output only; it's never re-imported. Each file carries the version ID and a content hash on the Cover sheet and in document properties. Sheets are protected (not secure, but it signals intent). The audit log records each download. |
| 🟡 X5 | LibreOffice isn't available on the demo machine, or recalculation is slow. | Export fails during the demo. | Fallback: the Python `formulas` library evaluates the workbook. Pre-generate demo exports. |

### 1.7 Compliance-owned policy rules and versioning

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 P1 | The policy is revised in the middle of an appraisal (new version approved on day 2). The appraisal locked v2026.1 on day 1. | The note is approved under a superseded policy. | Lock at creation, **re-check at Submit and at Approve**: if a newer *effective* policy version exists, Submit is blocked until the Maker re-evaluates under the new version or the Checker records why the old one applies (e.g. effective date after IC date). |
| 🔴 P2 | v2 says: "if the policy extract's date or version doesn't match the pack's source, BLOCK every rule". How is that detected? | Not implementable as written. | The policy version records `source_document_sha256`. The appraisal's uploaded policy extract has its own hash. If the hashes differ → every rule is BLOCKED with reason `POLICY_SOURCE_MISMATCH`. This is a precise, checkable rule. |
| 🟠 P3 | One person in a "Compliance" role writes and approves a rule pack. | No four-eyes control on the rules that drive every decision. | `policy_version.authored_by ≠ approved_by` enforced in the database. |
| 🟠 P4 | A rule's threshold is typed as `2000` without a unit. A later version uses `20000000000` (in rupees). | A 10⁷ error in a policy threshold. | Thresholds are stored as `{value, unit, scale}` and normalised the same way as facts. The rule pack is validated against a JSON schema before approval. |
| 🟠 P5 | A clause is cited as "Clause 4.2" but the scanned extract is redacted and has no visible clause number. | The clause link opens nothing. | `clause_ref` has three parts: label, page in the policy extract, and a bbox. If there's no visible clause number, the label is "Policy extract p.⟨n⟩ para ⟨m⟩". Clause references are verified by the approver as part of approval. |
| 🟡 P6 | A rule's logic needs something the expression language can't express (e.g. outlook "Stable or Positive" but not "Rating Watch"). | Rule shoe-horned or silently wrong. | Rule type `MANUAL_ONLY` is allowed. Better to be explicit than to encode a judgement badly. |

### 1.8 BLOCKED status and reviewer correction

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 B1 | The Maker resolves their own conflict, which unblocks R2, which allows Submit. Nobody else looks at the resolution. | The BLOCKED gate is effectively self-cleared. | **Material resolutions and fact overrides are countersigned.** They take effect immediately (so work continues), but are flagged `PENDING_COUNTERSIGN`. The Checker's approval screen lists them first, and approval is impossible until each is countersigned or rejected. |
| 🔴 B2 | Status precedence is undefined: an input is stale (BLOCKED) while another input fails the test (FAIL). Which status is shown? | Inconsistent results between runs or between screens. | Fixed precedence: **BLOCKED > FAIL > CONDITIONAL > MANUAL_REVIEW > PASS > NOT_APPLICABLE**. If a rule can be evaluated as FAIL *regardless* of the uncertain input (e.g. 3-year profitability fails on a verified year, while another year is conflicted), show `FAIL` with a note `"also blocked by C-07"`. A certain FAIL shouldn't be hidden behind BLOCKED. |
| 🟠 B3 | "Low confidence" is listed as a cause of BLOCKED, but there's no threshold. | Arbitrary, unexplainable behaviour. | Define it: a fact is eligible for policy evaluation only if `status ∈ {VERIFIED, RESOLVED}`. Extracted-but-unverified facts **always** block policy rules. Confidence is used to sort the review queue, not to decide eligibility. Simple and defensible. |
| 🟠 B4 | A FAIL is "acknowledged with a reason" and that acknowledgment starts to look like a waiver. | A breach looks approved by the system. | The status stays `FAIL`. The acknowledgment is a separate record (`ack_by`, `reason`). The note shows: "Policy breach: R2 – acknowledged by ⟨role⟩ for IC consideration". The system never converts FAIL to anything else. |
| 🟡 B5 | Cascades: one fact change re-evaluates dozens of calcs and rules; the UI flickers and the analyst loses track. | Confusion; trust drops. | Every recalculation is one `evaluation_run`. The UI shows a summary: "Your change affected 4 calcs, 2 rules (R2 BLOCKED → PASS)". |

### 1.9 Scenario simulator and separation from the appraisal

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 S1 | R5/R6/issuer/annual limits need an amount (see §0, item 1). | Either the policy result uses the hypothetical amount, or those rules can't be evaluated. | Add **Proposed Application Amount** as a formal appraisal input: entered by the Maker, with a reason, versioned and audited like a fact (`source = MAKER_PROPOSAL`). The policy engine evaluates against this only. If missing → those rules are `BLOCKED: amount not proposed`. The scenario simulator is a sandbox that **reads** facts and **never writes** them. The UI states clearly that a scenario doesn't set the proposed amount. |
| 🟠 S2 | A scenario is saved, then facts change. The attached scenario now uses old numbers. | The appendix contradicts the main note. | Each scenario stores the exact fact and calc versions it used (`input_snapshot`). If any have changed, the scenario is marked `STALE` and can't be attached until re-run. |
| 🟠 S3 | The "binding constraint" output reads like advice ("max ₹⟨y⟩ cr"). | Regulators or the IC may see it as a recommendation. | Wording: "Limit reached at ₹⟨y⟩ cr under these assumptions (constraint: R5)". No "maximum", "optimal" or "suggested" anywhere. The phrase list is lint-checked in the UI copy. |
| 🟡 S4 | A scenario's assumed allotment ratio is entered as 2.5 meaning "2.5× subscribed", but the formula treats it as an allotment fraction. | A 2.5× error in shares allotted. | Ask for "assumed subscription (times)" and derive the allotment fraction as `min(1, 1/subscription)` in a visible formula. |

### 1.10 Audit trail and maker-checker approvals

| # | Failure scenario | Impact | Correction |
|---|---|---|---|
| 🔴 A1 | A database admin rewrites the audit table and recomputes the entire hash chain. | The chain "verifies" after tampering. A hash chain inside the same database proves very little on its own. | **Anchor the chain externally.** At each Submit and Approve, write the current chain head hash into the `approval` record **and** into the generated Word/Excel (footer and document properties). Any later rewrite no longer matches the hash already printed in distributed documents. Production: also write the heads to WORM storage. State this honestly in the deck. |
| 🔴 A2 | The Checker overrides a value (as in the v2 demo) and then approves the same version. | Maker-checker is defeated. | Rule: **a user who created any fact version, resolution or narrative edit in a version can't approve that version.** If the Checker edits, the appraisal returns to DRAFT as a new version and needs approval by someone who didn't edit it (or goes back to the original Maker to re-submit, and a Checker who didn't edit approves). Update the demo accordingly (§7 in Part 2): the Checker *returns with a comment*; the Maker corrects; the Checker approves. |
| 🟠 A3 | Concurrent writes in two tabs produce two audit events with the same `prev_hash`. | The chain forks; verification fails. | One chain **per appraisal**. Writes take `pg_advisory_xact_lock(appraisal_id)` before inserting the event, inside the same transaction as the business change. |
| 🟠 A4 | The approval refers to "version 4", but the content changed after the Checker opened it. | The Checker approves something they didn't see. | Approve requires the `content_hash` the Checker viewed. If it doesn't match the current one → 409 Conflict. |
| 🟠 A5 | One user has both Maker and Checker roles. | Self-approval through role switching. | Enforce at the level of user identity, not role: `approval.approver_id ≠ appraisal_version.submitted_by` and not in the version's set of editors. Database constraint plus service check. |
| 🟡 A6 | The audit log records "FACT_OVERRIDDEN" but not what the user saw (which page, which candidates). | Weak evidence when questioned later. | `audit_event.context` (JSONB): the screen, candidate values shown, and the citation viewed. Small cost, much better evidence. |

---

## 2. Data model (PostgreSQL 16)

### 2.1 Principles

1. **Identity rows are separate from history rows.** An "entity" row says *what* something is; immutable version rows say *what was believed when*.
2. **Immutable tables** (insert-only, enforced by trigger and by `REVOKE UPDATE, DELETE` from the application role): `document`, `document_page`, `fact_version`, `source_citation`, `conflict_resolution`, `calculation`, `calculation_input`, `policy_version`, `policy_check`, `scenario`, `approval`, `audit_event`.
3. **Mutable tables** (small, with every change audited): `appraisal` (status pointer), `conflict` (status), `reviewer_comment` (resolution flag only), `extracted_fact` (pointer to current version).
4. **Corrections never update a value.** They insert a new `fact_version` with `supersedes_version_id`, `actor`, `reason`. "Current" is a pointer or view.
5. **Money and counts are `NUMERIC`** (no float anywhere). Normalised values are stored in a base unit: INR (rupees) for money, units for share counts, a fraction for percentages. Display scale is a presentation choice.
6. **UUID v7** primary keys (time-ordered, good index locality). `timestamptz` everywhere.
7. **Polymorphic references**: comments use separate nullable foreign keys with an "exactly one" check, to keep referential integrity. The audit log uses `entity_type` + `entity_id` without a foreign key on purpose, because it has to outlive any row.

### 2.2 Enumerations

```sql
CREATE TYPE doc_type AS ENUM ('RHP','ADDENDUM','ANCHOR_LETTER','NSE_ISSUE_INFO','NSE_POST_ANCHOR',
  'PRICE_BAND_AD','RATING_RATIONALE','POLICY_EXTRACT','CME_SUMMARY','PUBLIC_SNAPSHOT',
  'PREVIOUS_NOTE','TEMPLATE','OTHER');
CREATE TYPE confidentiality AS ENUM ('PUBLIC','INTERNAL','RESTRICTED');
CREATE TYPE fact_status AS ENUM ('CANDIDATE','EXTRACTED','VERIFIED','REJECTED','CONFLICTED',
  'RESOLVED','OVERRIDDEN','MISSING','NOT_APPLICABLE','SOURCE_SUPERSEDED');
CREATE TYPE extractor_kind AS ENUM ('RULE','TABLE','LLM','OCR_RULE','OCR_LLM','MANUAL','MAKER_PROPOSAL');
CREATE TYPE qualifier AS ENUM ('EXACT','UP_TO','AT_LEAST','APPROX','RANGE');
CREATE TYPE period_type AS ENUM ('FY','H1','Q','TTM','POINT_IN_TIME','NONE');
CREATE TYPE citation_strength AS ENUM ('STRONG','WEAK','APPROX_OCR','MANUAL');
CREATE TYPE materiality AS ENUM ('EQUIVALENT','IMMATERIAL','MATERIAL');
CREATE TYPE conflict_status AS ENUM ('OPEN','RESOLVED','ESCALATED','AUTO_LINKED');
CREATE TYPE check_status AS ENUM ('BLOCKED','FAIL','CONDITIONAL','MANUAL_REVIEW','PASS',
  'PASS_MANUAL','FAIL_MANUAL','NOT_APPLICABLE');
CREATE TYPE appraisal_state AS ENUM ('DRAFT','SUBMITTED','APPROVED','RETURNED','WITHDRAWN');
CREATE TYPE approval_decision AS ENUM ('APPROVE','RETURN','REJECT','COUNTERSIGN','COUNTERSIGN_REJECT');
```

### 2.3 Supporting tables (needed by the 14 entities)

```sql
CREATE TABLE app_user (
  id uuid PRIMARY KEY, display_name text NOT NULL, email text UNIQUE NOT NULL,
  roles text[] NOT NULL CHECK (roles <@ ARRAY['MAKER','CHECKER','COMPLIANCE','VIEWER','ADMIN']),
  max_confidentiality confidentiality NOT NULL DEFAULT 'PUBLIC', active boolean NOT NULL DEFAULT true);

CREATE TABLE appraisal (
  id uuid PRIMARY KEY, ref text UNIQUE NOT NULL,              -- APR-2026-014
  issuer_name text NOT NULL, segment text NOT NULL CHECK (segment IN ('MAINBOARD','SME')),
  issue_type text NOT NULL CHECK (issue_type IN ('FRESH','OFS','FRESH_AND_OFS')),
  policy_version_id uuid NOT NULL,                            -- FK added below
  field_def_version int NOT NULL,                             -- locks tolerances & source rules (M4)
  state appraisal_state NOT NULL DEFAULT 'DRAFT',
  current_version_no int NOT NULL DEFAULT 1,
  bid_close_at timestamptz, ic_date date,
  created_by uuid NOT NULL REFERENCES app_user, created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE field_def (                                       -- versioned registry
  code text NOT NULL, def_version int NOT NULL,
  label text NOT NULL, section text NOT NULL, value_kind text NOT NULL
    CHECK (value_kind IN ('MONEY','COUNT','PERCENT','RATIO','DATE','TEXT','RATING','PRICE')),
  base_unit text NOT NULL, mandatory boolean NOT NULL, criticality text NOT NULL CHECK (criticality IN ('CRITICAL','NON_CRITICAL')),
  reconciled boolean NOT NULL DEFAULT false,
  source_rule text NOT NULL CHECK (source_rule IN ('PREFER_RANK','PREFER_LATEST_OFFICIAL','MUST_AGREE')),
  abs_tolerance numeric, rel_tolerance numeric,                -- NULL = zero tolerance
  segments text[] NOT NULL DEFAULT ARRAY['MAINBOARD','SME'],
  PRIMARY KEY (code, def_version));

CREATE TABLE appraisal_version (
  id uuid PRIMARY KEY, appraisal_id uuid NOT NULL REFERENCES appraisal,
  version_no int NOT NULL, state appraisal_state NOT NULL,
  content_hash text,                                           -- set when frozen (Submit)
  audit_head_hash text,                                        -- chain anchor (A1)
  submitted_by uuid REFERENCES app_user, submitted_at timestamptz,
  editors uuid[] NOT NULL DEFAULT '{}',                        -- everyone who changed content (A2)
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (appraisal_id, version_no));
```

### 2.4 The 14 requested entities

#### (1) Document
Immutable. A replacement is a new row with `supersedes_document_id`.

```sql
CREATE TABLE document (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  doc_type doc_type NOT NULL,
  file_name text NOT NULL,
  sha256 char(64) NOT NULL,
  storage_uri text NOT NULL,
  mime_type text NOT NULL,
  page_count int CHECK (page_count > 0),
  version_label text,                       -- e.g. "RHP dated ⟨date⟩"
  version_date date,
  source_owner text NOT NULL,               -- issuer / NSE / AU Treasury / Compliance
  source_rank smallint NOT NULL CHECK (source_rank BETWEEN 1 AND 6),
  evidence_eligible boolean NOT NULL,       -- false for PREVIOUS_NOTE, TEMPLATE (H4)
  confidentiality confidentiality NOT NULL,
  retrieved_at timestamptz,                 -- mandatory for snapshots/market data
  retrieval_url text,
  supersedes_document_id uuid REFERENCES document,
  is_scanned boolean NOT NULL DEFAULT false,
  uploaded_by uuid NOT NULL REFERENCES app_user,
  ingested_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (appraisal_id, sha256),
  CHECK (doc_type <> 'PUBLIC_SNAPSHOT' OR retrieved_at IS NOT NULL),
  CHECK (doc_type NOT IN ('PREVIOUS_NOTE','TEMPLATE') OR evidence_eligible = false)
);
CREATE INDEX ON document (appraisal_id, doc_type);

CREATE TABLE document_page (                -- immutable; parsed artefacts
  document_id uuid NOT NULL REFERENCES document, page_no int NOT NULL,
  width_pt numeric NOT NULL, height_pt numeric NOT NULL, rotation smallint NOT NULL DEFAULT 0,
  image_uri text NOT NULL, text_layer_uri text, ocr_used boolean NOT NULL, ocr_mean_conf numeric,
  section_hint text,                        -- 'RESTATED_CONSOL_PL', 'CAPITAL_STRUCTURE', ...
  PRIMARY KEY (document_id, page_no));
CREATE INDEX ON document_page (document_id, section_hint);
```

#### (2) ExtractedFact (identity)
One row per **(appraisal, field, period, basis, source document)**. In other words, one per candidate from each source. It doesn't hold a value; it points to the current version.

```sql
CREATE TABLE extracted_fact (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  field_code text NOT NULL,
  period_label text NOT NULL DEFAULT '-',   -- 'FY2025', 'H1FY2027', '-'
  period_type period_type NOT NULL,
  period_end date,
  basis text NOT NULL DEFAULT '-' CHECK (basis IN ('CONSOLIDATED','STANDALONE','-')),
  document_id uuid REFERENCES document,     -- NULL only for MISSING / MAKER_PROPOSAL
  current_version_id uuid,                  -- FK added after fact_version; the only mutable column
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (appraisal_id, field_code, period_label, basis, document_id)
);
CREATE INDEX ON extracted_fact (appraisal_id, field_code, period_label);
```

#### (3) FactVersion (immutable history)
Each status change, correction or re-citation is a new row.

```sql
CREATE TABLE fact_version (
  id uuid PRIMARY KEY,
  fact_id uuid NOT NULL REFERENCES extracted_fact,
  version_no int NOT NULL,
  status fact_status NOT NULL,
  value_raw text,                           -- exactly as printed: "(1,234.56)"
  value_numeric numeric,                    -- normalised to base unit, unrounded
  value_text text,                          -- for dates/ratings/text fields
  qualifier qualifier NOT NULL DEFAULT 'EXACT',
  unit text,                                -- 'INR', 'SHARES', 'FRACTION'
  source_scale text,                        -- 'MILLION','LAKH','CRORE','UNITS' as printed
  sign_source text CHECK (sign_source IN ('PARENTHESES','MINUS','NONE')),
  extractor extractor_kind NOT NULL,
  model_id text, prompt_sha256 char(64),    -- required when extractor uses LLM
  derived_confidence numeric CHECK (derived_confidence BETWEEN 0 AND 1),  -- computed (L6)
  llm_reported_confidence numeric,          -- diagnostic only
  validation jsonb NOT NULL DEFAULT '{}',   -- {"cell_binding":"STRONG","scale_found":true,...}
  missing_reason text,
  supersedes_version_id uuid REFERENCES fact_version,
  actor_id uuid REFERENCES app_user,        -- NULL = system
  actor_system text,                        -- 'pipeline@1.4.2'
  reason text,
  countersign_required boolean NOT NULL DEFAULT false,   -- B1
  appraisal_version_no int NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (fact_id, version_no),
  CHECK (actor_id IS NOT NULL OR actor_system IS NOT NULL),
  CHECK (extractor NOT IN ('LLM','OCR_LLM') OR (model_id IS NOT NULL AND prompt_sha256 IS NOT NULL)),
  CHECK (status <> 'MISSING' OR (value_numeric IS NULL AND value_text IS NULL AND missing_reason IS NOT NULL)),
  CHECK (status NOT IN ('OVERRIDDEN','NOT_APPLICABLE') OR (actor_id IS NOT NULL AND length(reason) >= 15)),
  CHECK (status NOT IN ('EXTRACTED','VERIFIED') OR value_raw IS NOT NULL)
);
ALTER TABLE extracted_fact ADD FOREIGN KEY (current_version_id) REFERENCES fact_version;
CREATE INDEX ON fact_version (fact_id, version_no DESC);
CREATE INDEX ON fact_version (status) WHERE status IN ('EXTRACTED','CONFLICTED','MISSING');
CREATE INDEX ON fact_version (countersign_required) WHERE countersign_required;
```

Rule enforced in the service (and testable with a trigger): a `VERIFIED` version needs at least one `STRONG` or `MANUAL` citation, or a human actor who has explicitly accepted a `WEAK` one.

#### (4) SourceCitation
Many per fact version (L7). Immutable.

```sql
CREATE TABLE source_citation (
  id uuid PRIMARY KEY,
  fact_version_id uuid NOT NULL REFERENCES fact_version,
  document_id uuid NOT NULL REFERENCES document,
  page_no int NOT NULL,
  section_ref text,                         -- 'Restated Consolidated Statement of P&L'
  table_id uuid,                            -- parsed table region
  row_label text, col_header text,
  value_bbox numeric[4] NOT NULL,           -- x0,y0,x1,y1, normalised 0..1, rotation applied (L5)
  row_label_bbox numeric[4], col_header_bbox numeric[4],
  excerpt text NOT NULL CHECK (length(excerpt) <= 600),
  excerpt_sha256 char(64) NOT NULL,
  strength citation_strength NOT NULL,
  is_primary boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (document_id, page_no) REFERENCES document_page (document_id, page_no)
);
CREATE INDEX ON source_citation (fact_version_id);
CREATE INDEX ON source_citation (document_id, page_no);
CREATE UNIQUE INDEX one_primary_citation ON source_citation (fact_version_id) WHERE is_primary;
```

#### (5) Conflict
Mutable status only; the detail of each decision is in `conflict_resolution`.

```sql
CREATE TABLE conflict (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  ref text NOT NULL,                        -- 'C-07'
  field_code text NOT NULL, period_label text NOT NULL DEFAULT '-', basis text NOT NULL DEFAULT '-',
  candidate_version_ids uuid[] NOT NULL CHECK (cardinality(candidate_version_ids) >= 2),
  materiality materiality NOT NULL,
  materiality_reason text NOT NULL,         -- 'outside tolerance' | 'flips R2 PASS→FAIL' (M1) | 'sign differs'
  impact jsonb NOT NULL DEFAULT '{}',       -- {"calcs":[...],"checks":[...],"note_sections":[...]}
  suggested_version_id uuid REFERENCES fact_version,
  suggestion_rule text,                     -- 'PREFER_LATEST_OFFICIAL: NSE post-anchor dated ⟨d⟩'
  is_test_injected boolean NOT NULL DEFAULT false,   -- demo honesty flag; shown as a banner
  status conflict_status NOT NULL DEFAULT 'OPEN',
  detected_run_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (appraisal_id, ref),
  CHECK (materiality <> 'MATERIAL' OR status <> 'AUTO_LINKED')
);
CREATE INDEX ON conflict (appraisal_id, status, materiality);
CREATE INDEX ON conflict USING gin (candidate_version_ids);
```

#### (6) ConflictResolution
Immutable. Re-resolving inserts a new row that supersedes the previous one.

```sql
CREATE TABLE conflict_resolution (
  id uuid PRIMARY KEY,
  conflict_id uuid NOT NULL REFERENCES conflict,
  action text NOT NULL CHECK (action IN ('ACCEPT_SUGGESTION','CHOOSE_OTHER','MANUAL_VALUE','ESCALATE','REOPEN')),
  selected_version_id uuid REFERENCES fact_version,   -- for ACCEPT/CHOOSE; for MANUAL: the new manual version
  supporting_document_id uuid REFERENCES document,    -- required for MANUAL_VALUE
  rationale text NOT NULL CHECK (length(rationale) >= 20),
  resolved_by uuid NOT NULL REFERENCES app_user,
  countersign_status text NOT NULL DEFAULT 'PENDING'
     CHECK (countersign_status IN ('PENDING','COUNTERSIGNED','REJECTED','NOT_REQUIRED')),
  supersedes_resolution_id uuid REFERENCES conflict_resolution,
  appraisal_version_no int NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (action NOT IN ('ACCEPT_SUGGESTION','CHOOSE_OTHER','MANUAL_VALUE') OR selected_version_id IS NOT NULL),
  CHECK (action <> 'MANUAL_VALUE' OR supporting_document_id IS NOT NULL)
);
CREATE INDEX ON conflict_resolution (conflict_id, created_at DESC);
```
A trigger rejects a `selected_version_id` whose document has `evidence_eligible = false` (H4).

#### (7) Calculation
Split into a versioned registry and immutable results with an explicit input table. This makes lineage a simple join.

```sql
CREATE TABLE calculation_def (
  code text NOT NULL, def_version int NOT NULL,
  label text NOT NULL, expression text NOT NULL,      -- 'div(FIN.PAT, FIN.REVENUE)'
  excel_template text NOT NULL,                       -- '={FIN.PAT}/{FIN.REVENUE}'
  output_unit text NOT NULL, accepted_period_types period_type[] NOT NULL,
  guards jsonb NOT NULL,                              -- {"neg_denominator":"NOT_MEANINGFUL"}
  approved_by uuid REFERENCES app_user, approved_at timestamptz,
  PRIMARY KEY (code, def_version));

CREATE TABLE calculation (                            -- immutable result
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  evaluation_run_id uuid NOT NULL,
  calc_code text NOT NULL, calc_def_version int NOT NULL,
  period_label text NOT NULL DEFAULT '-',
  price_case text NOT NULL DEFAULT '-' CHECK (price_case IN ('LOWER','UPPER','FINAL','-')),  -- C2
  value_unrounded numeric,                            -- NULL when not computable
  display_value text,
  unit text NOT NULL,
  result_status text NOT NULL CHECK (result_status IN ('OK','NOT_MEANINGFUL','DIV_BY_ZERO',
      'NON_COMPARABLE_PERIOD','BLOCKED_INPUT','MISSING_INPUT')),
  flags text[] NOT NULL DEFAULT '{}',
  -- (excel_crosscheck / excel_abs_diff removed: the comparison is per artifact, see §5.11)
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (calc_code, calc_def_version) REFERENCES calculation_def,
  CHECK (result_status <> 'OK' OR value_unrounded IS NOT NULL)
);
CREATE INDEX ON calculation (appraisal_id, calc_code, period_label, price_case, created_at DESC);

CREATE TABLE calculation_input (                      -- lineage edges
  calculation_id uuid NOT NULL REFERENCES calculation,
  input_name text NOT NULL,                           -- 'numerator'
  fact_version_id uuid REFERENCES fact_version,
  input_calculation_id uuid REFERENCES calculation,
  parameter_value numeric,                            -- e.g. price for price_case
  PRIMARY KEY (calculation_id, input_name),
  CHECK (num_nonnulls(fact_version_id, input_calculation_id, parameter_value) = 1));
CREATE INDEX ON calculation_input (fact_version_id);  -- "what depends on this fact?" (impact analysis)
CREATE INDEX ON calculation_input (input_calculation_id);
```

#### (8) Policy and (9) PolicyVersion

```sql
CREATE TABLE policy (
  id uuid PRIMARY KEY, code text UNIQUE NOT NULL,     -- 'AU-EQ-IPO'
  name text NOT NULL, owner_role text NOT NULL DEFAULT 'COMPLIANCE',
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE policy_version (                         -- immutable once approved
  id uuid PRIMARY KEY,
  policy_id uuid NOT NULL REFERENCES policy,
  version_label text NOT NULL,                        -- '2026.1'
  effective_from date NOT NULL, effective_to date,
  source_document_sha256 char(64) NOT NULL,           -- P2: binds rules to the exact extract
  rules jsonb NOT NULL,                               -- validated against JSON schema (P4)
  rules_sha256 char(64) NOT NULL,
  status text NOT NULL CHECK (status IN ('DRAFT','APPROVED','RETIRED')),
  authored_by uuid NOT NULL REFERENCES app_user,
  approved_by uuid REFERENCES app_user,
  approved_at timestamptz,
  UNIQUE (policy_id, version_label),
  CHECK (status <> 'APPROVED' OR (approved_by IS NOT NULL AND approved_by <> authored_by)),   -- P3
  CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE INDEX ON policy_version (policy_id, effective_from DESC) WHERE status = 'APPROVED';
ALTER TABLE appraisal ADD FOREIGN KEY (policy_version_id) REFERENCES policy_version;
```
A trigger blocks every update to an `APPROVED` row except setting `status = 'RETIRED'` and `effective_to`.

Shape of one rule inside `rules`:
```json
{"id":"R2_MCAP","title":"Post-issue market capitalisation",
 "clause":{"label":"⟨clause⟩","policy_page":⟨n⟩,"bbox":[...]},
 "kind":"THRESHOLD","metric":"CALC.POST_ISSUE_MCAP","price_cases":["LOWER","UPPER"],
 "operator":">=","threshold":{"value":2000,"unit":"INR","scale":"CRORE"},
 "conditional_when":"price_cases_disagree","on_missing":"BLOCKED",
 "applies_to":["MAINBOARD","SME"]}
```

#### (10) PolicyCheck
Immutable result of one rule in one evaluation run.

```sql
CREATE TABLE policy_check (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  evaluation_run_id uuid NOT NULL,
  policy_version_id uuid NOT NULL REFERENCES policy_version,
  rule_id text NOT NULL,
  status check_status NOT NULL,
  threshold_normalised numeric, threshold_display text,
  actual_normalised numeric, actual_display text,
  headroom_normalised numeric, headroom_display text,
  per_case jsonb,                           -- {"LOWER":{"actual":..,"status":"FAIL"},"UPPER":{...}}
  blocking_reasons jsonb NOT NULL DEFAULT '[]',  -- [{"type":"CONFLICT","ref":"C-07"}, {"type":"POLICY_SOURCE_MISMATCH"}]
  input_fact_version_ids uuid[] NOT NULL DEFAULT '{}',
  input_calculation_ids uuid[] NOT NULL DEFAULT '{}',
  trace text NOT NULL,                      -- plain-language evaluation trace
  manual_conclusion check_status CHECK (manual_conclusion IN ('PASS_MANUAL','FAIL_MANUAL')),
  manual_by uuid REFERENCES app_user, manual_evidence_document_id uuid REFERENCES document,
  breach_ack_by uuid REFERENCES app_user, breach_ack_reason text,   -- B4: FAIL stays FAIL
  appraisal_version_no int NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (status <> 'BLOCKED' OR jsonb_array_length(blocking_reasons) > 0),
  CHECK (manual_conclusion IS NULL OR (status = 'MANUAL_REVIEW' AND manual_by IS NOT NULL)),
  CHECK (breach_ack_by IS NULL OR (status IN ('FAIL','FAIL_MANUAL') AND length(breach_ack_reason) >= 20))
);
CREATE INDEX ON policy_check (appraisal_id, evaluation_run_id);
CREATE INDEX ON policy_check (appraisal_id, rule_id, created_at DESC);
```
Manual conclusions and breach acknowledgments are recorded by inserting a new `policy_check` row in a new run that copies the evaluation and adds the human fields. Nothing is updated.

`evaluation_run(id, appraisal_id, trigger, triggered_by, policy_version_id, field_def_version, started_at, finished_at, summary jsonb)` groups calcs and checks so the UI can say "your change affected 4 calcs and 2 rules" (B5).

#### (11) Scenario
Immutable; a sandbox that reads appraisal data but is never read by it.

```sql
CREATE TABLE scenario (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  name text NOT NULL,
  inputs jsonb NOT NULL,                    -- {"amount_inr":..., "price_case":"UPPER", "assumed_subscription_x":..}
  input_snapshot jsonb NOT NULL,            -- {fact_version_ids:[..], calculation_ids:[..], cme_document_id:..} (S2)
  outputs jsonb NOT NULL,                   -- headroom per limit, binding constraint, formulas
  label text NOT NULL DEFAULT 'HYPOTHETICAL SCENARIO – NOT A RECOMMENDATION'
        CHECK (label = 'HYPOTHETICAL SCENARIO – NOT A RECOMMENDATION'),
  created_by uuid NOT NULL REFERENCES app_user,
  created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX ON scenario (appraisal_id, created_at DESC);

CREATE TABLE scenario_attachment (           -- attaching is a separate, audited act
  scenario_id uuid NOT NULL REFERENCES scenario, appraisal_version_no int NOT NULL,
  attached_by uuid NOT NULL REFERENCES app_user, attached_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (scenario_id, appraisal_version_no));
```
Separation is enforced in code: the policy and calc modules have no import path to `scenario` (checked with an import-linter rule in CI). The **Proposed Application Amount** (S1) is an `extracted_fact` with `extractor = MAKER_PROPOSAL`, `document_id = NULL` and field code `PROP.APPLICATION_AMOUNT`, so it goes through the same versioning and countersign process as any other fact.

#### (12) ReviewerComment

```sql
CREATE TABLE reviewer_comment (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  appraisal_version_no int NOT NULL,
  parent_comment_id uuid REFERENCES reviewer_comment,
  -- exactly one anchor:
  fact_id uuid REFERENCES extracted_fact,
  conflict_id uuid REFERENCES conflict,
  calculation_code text,
  policy_rule_id text,
  note_section_code text,
  body text NOT NULL CHECK (length(body) BETWEEN 1 AND 4000),
  kind text NOT NULL DEFAULT 'COMMENT' CHECK (kind IN ('COMMENT','REQUEST_CHANGE','QUERY')),
  author_id uuid NOT NULL REFERENCES app_user,
  created_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz, resolved_by uuid REFERENCES app_user,   -- only mutable columns
  CHECK (num_nonnulls(fact_id, conflict_id, calculation_code, policy_rule_id, note_section_code) = 1)
);
CREATE INDEX ON reviewer_comment (appraisal_id, appraisal_version_no) WHERE resolved_at IS NULL;
```
Submit is blocked while any `REQUEST_CHANGE` comment is unresolved. Editing a comment's body isn't allowed: post a correction as a reply.

#### (13) Approval

```sql
CREATE TABLE approval (
  id uuid PRIMARY KEY,
  appraisal_version_id uuid NOT NULL REFERENCES appraisal_version,
  decision approval_decision NOT NULL,
  -- countersign targets (B1):
  target_fact_version_id uuid REFERENCES fact_version,
  target_resolution_id uuid REFERENCES conflict_resolution,
  approver_id uuid NOT NULL REFERENCES app_user,
  viewed_content_hash text NOT NULL,         -- A4: what the approver saw
  audit_head_hash text NOT NULL,             -- A1: chain anchor
  comment text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (decision NOT IN ('RETURN','REJECT','COUNTERSIGN_REJECT') OR length(comment) >= 10),
  CHECK (decision NOT IN ('COUNTERSIGN','COUNTERSIGN_REJECT')
         OR num_nonnulls(target_fact_version_id, target_resolution_id) = 1)
);
CREATE INDEX ON approval (appraisal_version_id, created_at);
```
A trigger rejects `APPROVE`/`COUNTERSIGN` when `approver_id = submitted_by` or `approver_id = ANY(editors)` of that version, or when the version's `content_hash ≠ viewed_content_hash` (A2, A4, A5). `APPROVE` is also rejected while any countersign item is still `PENDING`.

#### (14) AuditEvent

```sql
CREATE TABLE audit_event (
  id uuid PRIMARY KEY,
  appraisal_id uuid REFERENCES appraisal,    -- NULL for global events (policy approval)
  chain_key text NOT NULL,                   -- appraisal id, or 'policy:<code>' (A3)
  seq bigint NOT NULL,
  ts timestamptz NOT NULL DEFAULT clock_timestamp(),
  actor_id uuid REFERENCES app_user, actor_system text,
  action text NOT NULL,                      -- FACT_EXTRACTED, FACT_OVERRIDDEN, CONFLICT_RESOLVED,
                                             -- CHECK_EVALUATED, VERSION_SUBMITTED, OUTPUT_GENERATED,
                                             -- OUTPUT_DOWNLOADED, SCENARIO_ATTACHED, POLICY_APPROVED, ...
  entity_type text NOT NULL, entity_id uuid NOT NULL,   -- no FK by design
  appraisal_version_no int,
  -- columns required by the brief's export:
  source_document_id uuid, source_file_name text, page_or_section text,
  before_value jsonb, after_value jsonb,
  reason text,
  context jsonb NOT NULL DEFAULT '{}',       -- A6: candidates shown, screen, citation viewed
  prev_hash char(64) NOT NULL,
  hash char(64) NOT NULL,
  UNIQUE (chain_key, seq),
  UNIQUE (hash),
  CHECK (actor_id IS NOT NULL OR actor_system IS NOT NULL)
);
CREATE INDEX ON audit_event (appraisal_id, ts);
CREATE INDEX ON audit_event (entity_type, entity_id);
CREATE INDEX ON audit_event (action, ts);
```
`hash = sha256(prev_hash || canonical_json(all columns except hash))`. Events are written in the **same transaction** as the business change, after `pg_advisory_xact_lock(hashtext(chain_key))`, so the change and its audit record can't exist without each other.

### 2.5 Immutability enforcement

```sql
CREATE FUNCTION forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$;

-- applied to every immutable table:
CREATE TRIGGER no_update BEFORE UPDATE OR DELETE ON fact_version
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
-- (repeat for document, document_page, source_citation, conflict_resolution, calculation,
--  calculation_input, policy_check, scenario, approval, audit_event)

REVOKE UPDATE, DELETE, TRUNCATE ON fact_version, source_citation, conflict_resolution, calculation,
  calculation_input, policy_check, scenario, approval, audit_event, document, document_page
  FROM attestra_app;
```
Two layers: a mistake in application code hits the trigger; a compromised app account lacks the privilege. A DBA can still bypass both. That's why the chain heads are anchored outside the database (A1).

### 2.6 How a correction is versioned (worked example)

The analyst corrects the post-issue share count after an addendum.

1. Insert `document` (ADDENDUM, `supersedes_document_id` → RHP is **not** set; an addendum adds to the RHP rather than replacing it). The pipeline extracts the new value as a new `extracted_fact` (different `document_id`) with `fact_version` v1 `EXTRACTED`.
2. Reconciliation finds two candidates for `ISSUE.POST_SHARES` → `conflict` C-09, materiality `MATERIAL` because R4 changes status between candidates.
3. Analyst resolves: `conflict_resolution` (`CHOOSE_OTHER`, selected = addendum version, rationale, `countersign_status = PENDING`). In the same transaction: new `fact_version` (status `RESOLVED`, `supersedes_version_id` = previous, `countersign_required = true`); `extracted_fact.current_version_id` moves; `conflict.status = RESOLVED`; `audit_event` × 3.
4. A new `evaluation_run` inserts new `calculation` and `policy_check` rows. Old rows remain, so the UI can show "R4: BLOCKED → PASS in run 41".
5. At approval, the Checker countersigns the resolution (`approval` with `decision = COUNTERSIGN`, `target_resolution_id`). Only then is `APPROVE` allowed.

Nothing is updated except three pointer and status columns, all audited.

### 2.7 Useful views

```sql
CREATE VIEW current_fact AS
SELECT ef.*, fv.status, fv.value_numeric, fv.value_text, fv.qualifier, fv.unit
FROM extracted_fact ef JOIN fact_version fv ON fv.id = ef.current_version_id;

-- the value each field actually uses (single source or resolved conflict)
CREATE VIEW selected_field_value AS ...;   -- defined in Part 2 with the reconciliation service

CREATE VIEW audit_export AS                -- exactly the brief's columns
SELECT source_file_name, page_or_section, before_value AS original_value, after_value AS revised_value,
       u.display_name AS reviewer, reason AS rationale, ts AS timestamp, appraisal_version_no AS version
FROM audit_event a LEFT JOIN app_user u ON u.id = a.actor_id;
```

---

### 2.8 Schema additions required by §3–§15

These tables and columns were referenced in Sections 1–2 but not defined, or are needed by the workflow below. Each is listed with the reason.

```sql
-- Why: §2.4 references evaluation_run_id; groups one recalculation (B5, §5.9).
CREATE TABLE evaluation_run (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  appraisal_version_no int NOT NULL,
  trigger text NOT NULL CHECK (trigger IN ('FACT_CHANGE','CONFLICT_RESOLVED','PROPOSAL_CHANGE',
     'POLICY_VERSION_CHANGE','MANUAL_RERUN','SUBMIT_CHECK','APPROVE_CHECK')),
  trigger_entity_id uuid,
  triggered_by uuid REFERENCES app_user, triggered_system text,
  policy_version_id uuid NOT NULL REFERENCES policy_version,
  field_def_version int NOT NULL,
  calc_registry_version int NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  summary jsonb NOT NULL DEFAULT '{}');          -- {"calcs_changed":4,"checks_changed":[{"rule":"R2","from":"BLOCKED","to":"PASS"}]}
CREATE INDEX ON evaluation_run (appraisal_id, started_at DESC);

-- Why: §10 "extraction job status"; pipeline progress per document.
CREATE TABLE extraction_job (
  id uuid PRIMARY KEY,
  document_id uuid NOT NULL REFERENCES document,
  stage text NOT NULL CHECK (stage IN ('QUEUED','PARSE','OCR','CLASSIFY','LOCATE','EXTRACT','VALIDATE','DONE','FAILED')),
  pages_total int, pages_done int NOT NULL DEFAULT 0, ocr_pages int NOT NULL DEFAULT 0,
  facts_proposed int NOT NULL DEFAULT 0, facts_rejected int NOT NULL DEFAULT 0,
  warnings jsonb NOT NULL DEFAULT '[]', error text,
  pipeline_version text NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz);   -- mutable progress row; transitions audited

-- Why: the brief's exception report; v2 listed it but v3 §2.4 did not define it.
CREATE TABLE exception (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  ref text NOT NULL,                              -- 'EX-031'
  type text NOT NULL CHECK (type IN ('MISSING_FIELD','CONFLICT','STALE_DATA','UNSUPPORTED_CALC',
     'LOW_CONFIDENCE','POLICY_BREACH','POLICY_BLOCKED','UNSOURCED_NUMBER','MISSING_DOCUMENT',
     'POLICY_VERSION','PENDING_COUNTERSIGN')),
  severity text NOT NULL CHECK (severity IN ('CRITICAL','MAJOR','MINOR')),
  entity_type text NOT NULL, entity_id uuid,
  message text NOT NULL,
  status text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','RESOLVED','WAIVED','SUPERSEDED')),
  waived_by uuid REFERENCES app_user, waiver_reason text,
  opened_run_id uuid REFERENCES evaluation_run, closed_run_id uuid REFERENCES evaluation_run,
  created_at timestamptz NOT NULL DEFAULT now(), closed_at timestamptz,
  UNIQUE (appraisal_id, ref),
  CHECK (status <> 'WAIVED' OR (waived_by IS NOT NULL AND length(waiver_reason) >= 20)));
CREATE INDEX ON exception (appraisal_id, status, severity);
-- Service rule: CRITICAL exceptions of type POLICY_BREACH, UNSOURCED_NUMBER or POLICY_VERSION cannot be WAIVED.

-- Why: §4 number firewall needs stored narrative with placeholders, per version (immutable).
CREATE TABLE note_section_version (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  appraisal_version_no int NOT NULL,
  section_code text NOT NULL,                     -- 'EXEC_SUMMARY','FIN_ANALYSIS',...
  version_no int NOT NULL,
  origin text NOT NULL CHECK (origin IN ('TEMPLATE','AI_DRAFT','HUMAN_EDIT')),
  body_template text NOT NULL,                    -- text with {{fact:..}} {{calc:..}} placeholders, never resolved numbers
  placeholder_refs jsonb NOT NULL DEFAULT '[]',   -- resolved IDs per placeholder at save time
  firewall_result text NOT NULL CHECK (firewall_result IN ('CLEAN','UNSOURCED_HUMAN_NUMBER','REJECTED_AI_NUMBER')),
  firewall_findings jsonb NOT NULL DEFAULT '[]',
  model_id text, prompt_sha256 char(64),
  author_id uuid REFERENCES app_user, author_system text,
  supersedes_id uuid REFERENCES note_section_version,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (appraisal_id, appraisal_version_no, section_code, version_no),
  CHECK (origin <> 'AI_DRAFT' OR firewall_result <> 'UNSOURCED_HUMAN_NUMBER'));

-- Why: §4.7 post-generation validation, §9 anchoring, download traceability.
CREATE TABLE output_artifact (
  id uuid PRIMARY KEY,
  appraisal_id uuid NOT NULL REFERENCES appraisal,
  appraisal_version_no int NOT NULL,
  kind text NOT NULL CHECK (kind IN ('IPO_WORKING_XLSX','IC_NOTE_DOCX','IC_NOTE_PDF','EXCEPTION_REPORT','AUDIT_EXPORT')),
  is_final boolean NOT NULL DEFAULT false,        -- true only for the approved version's anchored outputs
  watermark text,                                 -- 'DRAFT' | 'DRAFT – UNRESOLVED ITEMS' | NULL for final
  template_id text NOT NULL, template_sha256 char(64) NOT NULL,
  evaluation_run_id uuid NOT NULL REFERENCES evaluation_run,
  number_manifest jsonb NOT NULL,                 -- [{"location":"Inputs!C14","ref":"fact_version:…","rendered":"…"}]
  validation_result text NOT NULL CHECK (validation_result IN ('PASS','FAIL')),
  validation_findings jsonb NOT NULL DEFAULT '[]',
  audit_head_hash char(64) NOT NULL,
  file_sha256 char(64) NOT NULL, storage_uri text NOT NULL,
  generated_by uuid NOT NULL REFERENCES app_user,
  generated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (NOT is_final OR (validation_result = 'PASS' AND watermark IS NULL)));
CREATE INDEX ON output_artifact (appraisal_id, appraisal_version_no, kind);

-- Why: §9 two-level approval and policy re-check evidence on each approval.
ALTER TABLE appraisal ADD COLUMN required_approval_levels smallint NOT NULL DEFAULT 1
  CHECK (required_approval_levels IN (1,2));
ALTER TABLE approval ADD COLUMN level smallint NOT NULL DEFAULT 1 CHECK (level IN (1,2));
ALTER TABLE approval ADD COLUMN policy_version_checked uuid NOT NULL REFERENCES policy_version;
ALTER TABLE approval ADD COLUMN policy_current_at_decision boolean NOT NULL;
ALTER TABLE approval ADD CONSTRAINT approve_needs_current_policy
  CHECK (decision <> 'APPROVE' OR policy_current_at_decision);
ALTER TABLE appraisal_version ADD COLUMN policy_version_checked uuid REFERENCES policy_version;

-- Why: §5 calc registry is versioned as a set, so a run can name which registry it used.
ALTER TABLE calculation_def ADD COLUMN registry_version int NOT NULL DEFAULT 1;
ALTER TABLE calculation_def ADD COLUMN golden_case_ids text[] NOT NULL DEFAULT '{}';  -- §5.12 coverage link

-- Why: §8.4 conflicts must store the proposed vs reviewer-confirmed classification.
ALTER TABLE conflict ADD COLUMN materiality_suggested_by text NOT NULL DEFAULT 'SYSTEM_RULES'
  CHECK (materiality_suggested_by IN ('SYSTEM_RULES','AI_SUGGESTION'));
ALTER TABLE conflict_resolution ADD COLUMN confirmed_materiality materiality;
ALTER TABLE conflict_resolution ADD CONSTRAINT materiality_confirmed
  CHECK (action IN ('ESCALATE','REOPEN') OR confirmed_materiality IS NOT NULL);

-- Why: §7 staleness of CME/market data is checked against an as-of date.
ALTER TABLE document ADD COLUMN data_as_of date;   -- e.g. CME summary "as on 30-Sep-2026"
```

Immutability triggers from §2.5 also apply to `evaluation_run` (after `finished_at` is set), `note_section_version` and `output_artifact`. `exception` and `extraction_job` are mutable status rows whose every transition writes an `audit_event`.

**Fact status vocabulary used from here on.** The brief's words map onto `fact_status` as follows:

| Brief term | `fact_status` | Eligible for calcs and policy? |
|---|---|---|
| Extracted / unverified | `CANDIDATE` (before validation), `EXTRACTED` (passed validation, not yet reviewed) | **No** |
| Verified | `VERIFIED` (human accepted a strong citation) | Yes |
| Disputed | `CONFLICTED` | **No** |
| Resolved | `RESOLVED` (selected in a conflict resolution); `OVERRIDDEN` (human-entered correction with document and reason) | Yes, but countersign is required before approval |
| Rejected | `REJECTED` (failed validation or rejected by reviewer) | **No** |
| Missing | `MISSING` | No; raises an exception |
| Not applicable | `NOT_APPLICABLE` | No; rules that need it go to MANUAL_REVIEW or N/A per rule |
| Source superseded | `SOURCE_SUPERSEDED` | **No** until re-verified |

`ELIGIBLE = {VERIFIED, RESOLVED, OVERRIDDEN}`. This set is a constant in the code (`facts.ELIGIBLE_STATUSES`) and is used by both the calculation engine and the policy engine. §1.8 B3 is amended accordingly: `OVERRIDDEN` counts as human-resolved.

### 2.9 Changes to carry back into the spec and demo

| Area | v2 said | v3 requires |
|---|---|---|
| Citation validation | String present on page | Cell binding (row × column × statement title) |
| Materiality | Tolerance only | Tolerance **or** any change in a policy outcome **or** a sign change |
| Number firewall | Match digits against facts | LLM may output no digits; numbers only through placeholders; human-typed numbers flagged |
| Excel check | "Proves numerical accuracy" | Proves rendering; correctness proven separately by an oracle test set |
| Policy inputs | R5/R6 use the scenario | R5/R6/limits use the audited **Proposed Application Amount**; the scenario remains a sandbox |
| BLOCKED precedence | Undefined | BLOCKED > FAIL > CONDITIONAL > MANUAL > PASS, with certain FAILs never hidden |
| Eligibility | "Low confidence" blocks | Only VERIFIED or RESOLVED facts feed rules; confidence only sorts the queue |
| Maker-checker | Checker edits then approves | Editors can't approve; material resolutions need countersign |
| Audit chain | Hash chain in DB | Chain head also printed in outputs and stored in each approval |
| Demo step 8 | Checker overrides, sends back | Checker **returns with a comment**; Maker corrects; a different, non-editing Checker approves |

---

## 3. End-to-end system workflow

Legend for "Driver": **D** deterministic code · **AI** LLM-assisted (output is always a proposal) · **H** human decision. "Gate" says whether the workflow can continue when the step fails: **STOP** (nothing downstream can run for that item), **CONTINUE-FLAGGED** (continues, with an exception), **CONTINUE** (no impact).

Module names refer to the modular monolith in §10.1.

| # | Step | Input | Output | Component | Driver | Tables | Failure conditions | Gate |
|---|---|---|---|---|---|---|---|---|
| 1 | Upload + metadata | File, `doc_type`, owner, confidentiality, version date, `retrieved_at` (snapshots), `data_as_of` (CME) | `document` row (pipeline pending) | `documents` | H (metadata) + D (defaults) | `document`, `audit_event` | Missing mandatory metadata; snapshot without `retrieved_at`; user lacks clearance for the confidentiality level | **STOP** for that file (400/403) |
| 2 | Validate, hash, de-duplicate | Uploaded bytes | `sha256`, MIME check, page count; duplicate or not | `documents` | D | `document` | Disallowed type; encrypted PDF; zero pages; same `sha256` already in the appraisal | **STOP** (reject). A duplicate returns 409 with the existing `document_id` |
| 3 | Text extraction + OCR | Document | `document_page` rows: text layer, word bboxes (normalised 0–1), page PNG, `ocr_used`, `ocr_mean_conf` | `pipeline.parse`, `pipeline.ocr` | D | `document_page`, `extraction_job` | Corrupt page; OCR mean confidence below threshold (default 0.80) | **CONTINUE-FLAGGED**: page is viewable; facts from it get `citation_strength = APPROX_OCR` and can never be the automatic suggestion in a conflict |
| 4 | Classify + locate sections | Pages | Confirmed `doc_type`; `section_hint` per page (`RESTATED_CONSOL_PL`, `CAPITAL_STRUCTURE`, `BASIS_FOR_OFFER_PRICE`, `OBJECTS`, `THE_OFFER`, `RISK_FACTORS`…); table regions with scale | `pipeline.locate` | D first (heading regex, keyword lists); AI only as fallback for unmatched headings | `document_page`, `extraction_job` | Mandatory section not found; table without scale | **CONTINUE-FLAGGED**: `MISSING_FIELD` exceptions for that section's fields; tables without scale produce no candidates (L3) |
| 5 | Candidate extraction | Located pages/tables + `field_def` list | `extracted_fact` + `fact_version` (`CANDIDATE`) + `source_citation` | `pipeline.extract` | D (rules, table parser) for structured fields; **AI** for the rest, returning only `{field_code, value_raw, page, quote, row_label, col_header}` | `extracted_fact`, `fact_version`, `source_citation` | LLM timeout; malformed JSON; field not found | **CONTINUE-FLAGGED**: not found → `MISSING` version + exception; AI failure → one retry, then `MISSING`. **The AI never writes a normalised value.** |
| 6 | Validation + location check | `CANDIDATE` + page words/bboxes | New version: `EXTRACTED` (passed) or `REJECTED` (with reason) | `facts.validate` | D | `fact_version`, `source_citation` | `value_raw` not inside `quote`; `quote` not on page; cell binding fails (row × column × statement title, L1); no scale; period doesn't parse; basis mismatch | **CONTINUE-FLAGGED**: `REJECTED` kept for audit; field becomes `MISSING` if no candidate passed |
| 7 | Analyst verification | `EXTRACTED` fact + Evidence Viewer | `VERIFIED` / `REJECTED` / `OVERRIDDEN` version | `facts` + UI | **H** | `fact_version`, `source_citation`, `audit_event` | `WEAK` citation not confirmed by the analyst; override without reason (≥ 15 chars) or supporting document | **STOP** for that fact until a human acts; unverified facts stay ineligible |
| 8 | Conflict detection + resolution | All candidates per `(field_code, period, basis)` | `conflict` (`AUTO_LINKED` / `OPEN`); after review `conflict_resolution` + `RESOLVED` version | `reconcile` (D) + UI (H) | D detects and suggests; **H** resolves and confirms materiality | `conflict`, `conflict_resolution`, `fact_version`, `exception` | Tie at top rank; candidate from an ineligible source; no rationale | **STOP** for the field (`CONFLICTED`) until resolved; dependent calcs → `BLOCKED_INPUT` |
| 9 | Deterministic calculations | Eligible facts + `calculation_def` + parameters (price case) | `calculation` + `calculation_input` rows in one `evaluation_run` | `calc` | D | `calculation`, `calculation_input`, `evaluation_run` | Ineligible input; ÷0; negative denominator; non-comparable period or basis | **CONTINUE-FLAGGED**: row stored with non-`OK` `result_status` and no value; `UNSUPPORTED_CALC` exception for mandatory calcs |
| 10 | Policy evaluation | Eligible facts, calcs, Proposed Application Amount, `policy_version`, hash of uploaded policy extract | `policy_check` rows in the same run | `policy` | D (+ H for MANUAL_REVIEW conclusions) | `policy_check`, `policy_version`, `exception` | Policy source hash mismatch → all BLOCKED; ineligible inputs → BLOCKED; stale CME → BLOCKED | **CONTINUE-FLAGGED**: results always stored; Submit gated at step 16 |
| 11 | Proposed Application Amount | Maker-entered amount (₹), basis price case, reason | `extracted_fact` `PROP.APPLICATION_AMOUNT` + `fact_version` (`OVERRIDDEN`, `extractor = MAKER_PROPOSAL`, `countersign_required = true`) → new `evaluation_run` | `facts.proposal` | **H** + D validation | `extracted_fact`, `fact_version`, `evaluation_run`, `audit_event` | ≤ 0; fractional rupees; below minimum application (`MIN_APPLICATION`); no reason; user isn't the appraisal's Maker | **STOP** for that entry (422). If none exists, amount-dependent rules are BLOCKED (`PROPOSAL_MISSING`) |
| 12 | Scenario simulation | Eligible facts/calcs (read-only) + hypothetical inputs | `scenario` row; nothing else changes | `scenario` | D | `scenario`, `scenario_attachment`, `audit_event` | Ineligible input → that output shows "n/a – input not verified" | **CONTINUE** (no effect on the appraisal) |
| 13 | IPO Working (Excel) | One `evaluation_run`, eligible facts, calcs, checks, exceptions, template | `output_artifact` (`IPO_WORKING_XLSX`) | `outputs.xlsx` | D | `output_artifact`, `audit_event` | Template hash mismatch; Excel recalculation ≠ engine (§5.11); manifest validation fails (§4.7) | **STOP** for that export. A watermarked draft is allowed when the only issues are open exceptions (not validation failures) |
| 14 | IC Note (Word/PDF) | `note_section_version`s, same run, template | `output_artifact` (`IC_NOTE_DOCX`, optional PDF) | `outputs.docx`, `narrative` | D renders; **AI** drafts section text with placeholders only; **H** edits | `note_section_version`, `output_artifact` | Unresolved placeholder; AI output contains a number; PDF conversion fails | **STOP** if the firewall fails; PDF failure → Word still produced (**CONTINUE-FLAGGED**) |
| 15 | Number firewall + export validation | Section bodies, generated files | `firewall_result` per section; `validation_result` per artifact | `firewall` | D | `note_section_version`, `output_artifact`, `exception` | Any number without an ID (§4) | **STOP**: artifact `FAIL`; Submit disabled |
| 16 | Maker-checker | Frozen `appraisal_version` | `approval` rows (RETURN / COUNTERSIGN / APPROVE) | `workflow` | **H** + D gate checks | `appraisal_version`, `approval`, `reviewer_comment`, `exception` | Open CRITICAL exception; pending countersign; open `REQUEST_CHANGE`; policy not current; approver edited or submitted; viewed hash ≠ current | **STOP** (409 listing every reason) |
| 17 | Anchoring + final documents | Approved version, chain head | Final `output_artifact`s (`is_final = true`) with chain head printed; external anchor record (P1) | `audit`, `outputs` | D | `audit_event`, `approval`, `output_artifact` | Chain verification fails; final validation fails | **STOP**: version stays approved but no final documents are issued; incident event raised |

**The single read path [DESIGN].** Steps 9 and 10 read facts only through `facts.eligible_value(appraisal_id, field_code, period_label, basis)`. It returns the one selected eligible version, or a typed reason (`MISSING`, `CONFLICTED`, `UNVERIFIED`, `REJECTED`, `SOURCE_SUPERSEDED`). The calc and policy modules have no other way to read facts (enforced with an import-linter contract). This is where "only verified or human-resolved facts" is enforced, and it has its own test suite.

**Selection logic inside `eligible_value`:** if exactly one candidate exists for the key and it is eligible → that one. If several exist: they must be linked by an `AUTO_LINKED` (Equivalent) conflict, in which case the highest-rank strong-citation candidate is used, **or** a `RESOLVED` conflict, in which case the resolution's selected version is used. Anything else → `CONFLICTED`.

**Recalculation trigger [DESIGN].** Any new eligible fact version, conflict resolution, proposal change or policy-version change starts an `evaluation_run`. It recomputes only the affected calcs (reverse lookup on `calculation_input`) and then all policy checks. The run summary lists what changed.

---

## 4. Number firewall and document-generation controls

### 4.1 The rule [REQ + DESIGN]

Every number in a final IC Note or IPO Working must come from one of four **numeric sources**:

| Source | ID it carries | Example |
|---|---|---|
| Eligible fact version | `fact_version:<uuid>` | Restated consolidated PAT, FY⟨n⟩ |
| Calculation result | `calculation:<uuid>` | EBITDA margin FY⟨n⟩ |
| Approved policy or template value | `policy:<policy_version_id>#<rule_id>.<field>`, `template:<template_sha256>#<const>` | ₹2,000 cr threshold for R2 |
| System citation or metadata | `cite:<source_citation_id>`, `meta:<key>` | "RHP p.⟨p⟩", version number, audit hash |

Anything else is an **unsourced number**. The AI may never produce one. A human may type one, but it is flagged and blocks Submit and final export until it is linked or removed.

### 4.2 How the AI drafts text

1. The `narrative` module builds a **fact sheet** for the section. Short keys map to IDs, with labels, periods and already-formatted values for the model to read:
   ```
   F1 = Revenue from operations | FY⟨n⟩   | consolidated | ₹⟨x⟩ cr
   F2 = Revenue from operations | FY⟨n−1⟩ | consolidated | ₹⟨y⟩ cr
   C1 = Revenue growth          | FY⟨n⟩ vs FY⟨n−1⟩        | ⟨g⟩%
   ```
2. The prompt requires values to be written only as `{{F1}}`, `{{C1}}`: no digits, no number words. Output is JSON: `{"paragraphs":[{"text":"…","keys":["F1","C1"]}]}`.
3. The firewall (§4.3) runs on the raw output **before** anything is stored. Short keys are then replaced by full placeholders (`{{fact:<uuid>}}`) from a mapping built by code, and saved in `note_section_version.body_template`. The model never sees UUIDs, so it can't invent a valid reference. A key not in the fact sheet is rejected.
4. If the output contains a number, it is rejected (`REJECTED_AI_NUMBER`), logged, and regenerated once with the violation quoted back. A second failure leaves the section as template text only, with an exception. The rest of the note still generates.

### 4.3 Numeric-token detection

Runs on (a) raw AI output, (b) every saved human edit, (c) every text run in the generated DOCX, (d) every cell in the generated XLSX.

| Detector | Pattern (simplified) | Catches | Action in AI text | Action in human text |
|---|---|---|---|---|
| Digits | `[0-9०-९]` (ASCII and Devanagari) | 12 · 1,23,456 · ४५ | Reject | Flag (§4.8) |
| Number words | Case-insensitive list: zero…twenty, thirty…ninety, hundred, thousand, lakh, lac, crore, million, billion, half, quarter, double(d), twice, triple(d), thrice, dozen, percent, -fold | "two-fold", "half of revenue" | Reject | Flag |
| Roman numerals | Roman-numeral regex, only after Schedule / Part / Section / Annexure / Chapter | "Schedule III" | Reject | Flag |
| Quantitative claims (heuristic, F4) | highest, lowest, largest, leading, majority, fastest, double-digit | "the leading player" | Flag (MINOR exception) | Flag (MINOR) |

### 4.4 Placeholder grammar

```
{{fact:<fact_version_uuid> | fmt=<format>}}
{{calc:<calculation_uuid> | fmt=<format>}}
{{policy:<policy_version_uuid>#<rule_id>.<threshold|clause> | fmt=<format>}}
{{period:<fact_version_uuid | calculation_uuid>}}       → "FY⟨n⟩"
{{cite:<source_citation_uuid>}}                          → "[RHP p.⟨p⟩]"
{{meta:appraisal_version | generated_at | audit_head_hash | evaluation_run}}
formats: inr_cr_2 | inr_cr_0 | inr_mn_1 | pct_1 | x_1 | int | shares | date_dmy | text
```

Template **slots** declare what they accept, so the renderer can reject wrong bindings (§4.9):

```yaml
slot: FIN_TABLE.PAT.LATEST
expects: {field_code: FIN.PAT, basis: CONSOLIDATED, period_type: FY, period: LATEST_FY, unit: INR}
```

### 4.5 Rendering and linking

1. The renderer resolves placeholders against **one pinned `evaluation_run_id`**, never "latest".
2. It re-checks eligibility. An ineligible reference renders `⟦unresolved: <field> – <reason>⟧` in red and the artifact gets the watermark `DRAFT – UNRESOLVED ITEMS` (F5).
3. Each rendered number is wrapped:
   - **DOCX:** inside a content control (`w:sdt`) whose tag is the source ID, with the citation as a superscript.
   - **XLSX:** numeric constants exist only on the `Inputs` sheet (columns: field, value, unit, period, basis, `source_id`, document, page, excerpt) and the `Policy` sheet (rows carry `policy:` IDs). Every other sheet uses formulas referencing those sheets.
4. Every rendered number goes into `output_artifact.number_manifest` with location, source ID and rendered string.

### 4.6 Legitimate numeric constants

This replaces the allow-list in §1.4 F2 with a stricter rule: **constants also come from sources.**

| Constant | Source | Allowed in |
|---|---|---|
| Fiscal-year labels | `{{period:…}}` from the fact or calc | Anywhere |
| Dates (issue open/close, anchor date, rating date) | They are facts → `{{fact:…|fmt=date_dmy}}` | Anywhere |
| Page numbers | `{{cite:…}}` | Anywhere |
| Policy clause references | `{{policy:…#R2.clause}}` | Anywhere |
| Statutory references ("SEBI ICDR Regulations, 2018") | Static text in the **approved template** (template SHA-256 recorded on the artifact) | Template text only; never in AI or human text without the flag |
| Note section numbering | Word numbering in the template, not typed text | Template only |
| Version, generation time, audit hash | `{{meta:…}}` | Cover and footer |
| Formula constants (365, 100) | `calculation_def.expression` and Excel formulas only | Never printed as free text |

The post-generation check can therefore be strict: **a numeric token in the final DOCX that is not inside a tagged content control and not in an approved static template paragraph is a failure.**

### 4.7 Post-generation validation

**DOCX**
1. Unzip and walk `document.xml`, headers, footers, footnotes, comments and text boxes.
2. Every text run containing a numeric token must be inside a `w:sdt` with a known tag, or inside a paragraph whose hash matches an approved static template paragraph.
3. Every tagged content control's ID must be in the manifest, and its text must equal the manifest's rendered string.
4. The footer's audit hash must equal `output_artifact.audit_head_hash`.

**XLSX**
1. Open with `openpyxl` reading formulas, not cached values.
2. Every numeric **constant** cell must be on `Inputs` or `Policy`, in a row with a `source_id` present in the manifest.
3. Every cell on the calculation sheets must be a formula, text or blank.
4. Recalculate and compare with the engine (§5.11).
5. Cover sheet and document properties must show version, `evaluation_run_id` and audit head hash.

Any failure → `validation_result = FAIL`, findings stored, a `CRITICAL` exception (`UNSOURCED_NUMBER`, or `UNSUPPORTED_CALC` for a recalculation mismatch). Only a watermarked diagnostic copy can be downloaded, and Submit is disabled.

### 4.8 Analyst-entered numbers

1. In the IC Note editor, each save runs the detector. A typed number is highlighted amber with three choices: **Link to fact/calculation…** · **Remove** · **Keep as unsourced** (reason required).
2. "Link" replaces the typed text with a placeholder. If the typed and linked values differ after formatting, both are shown and the **linked** value is used.
3. "Keep as unsourced" saves the section with `firewall_result = UNSOURCED_HUMAN_NUMBER` and opens a `CRITICAL` `UNSOURCED_NUMBER` exception. This type can't be waived (§2.8), so Submit and final export are blocked; a watermarked draft can still be exported.
4. There is no way to type a number into the Excel output inside Attestra. A manual value must enter as an `OVERRIDDEN` fact with a document and a reason, so it goes through the ledger.

### 4.9 Preventing wrong-context binding

| Risk | Control (all deterministic) |
|---|---|
| Wrong year | `period_label` comes from the **column header** found by cell binding (L1), not from the LLM. Slots declare `period: LATEST_FY` etc.; the renderer resolves the label from the appraisal's period set and rejects a fact with a different period. |
| Wrong statement or basis | `basis` comes from the **statement title** above the table. Slots and calcs declare the basis; mixed inputs → `NON_COMPARABLE_BASIS`. |
| Wrong unit or scale | `value_numeric` is always in base units; scale is a table property (L3); formatting converts only at render. A slot expecting `INR` rejects `SHARES` or `FRACTION`. |
| Wrong period type | Calcs declare `accepted_period_types`; a stub input to an FY-only calc → `NON_COMPARABLE_PERIOD`. |
| Wrong field | Placeholders carry version IDs; the slot's `expects.field_code` must equal the fact's. AI short keys are mapped back from a code-built table. |

### 4.10 Examples

| # | Content | Where | Verdict | Reason |
|---|---|---|---|---|
| 1 | `Revenue from operations grew {{C1}} in {{period:C1}}.` | AI draft | ✅ Valid | No numbers; both keys map to IDs |
| 2 | `Revenue grew 24.6% in FY⟨n⟩.` | AI draft | ❌ Rejected | Digits in AI output, even if the value happens to be right |
| 3 | `Revenue nearly doubled over the period.` | AI draft | ❌ Rejected | "doubled" is a number word; rewrite as `grew {{C2}} over {{period:C2}}` |
| 4 | `The offer is made under the SEBI ICDR Regulations, 2018.` | Approved template text | ✅ Valid | Paragraph hash matches the approved template |
| 5 | The same sentence typed by the analyst | Human edit | ⚠ Flagged | Not template text; link, remove, or keep as unsourced (blocks final export) |
| 6 | `{{fact:…|fmt=inr_cr_2}}` where the fact is `CONFLICTED` | Render | ❌ `⟦unresolved…⟧` + watermark | Ineligible fact |
| 7 | `Valuation!C8` contains the constant `⟨y⟩` | Generated XLSX | ❌ Validation FAIL | Constants only on `Inputs`/`Policy` with a `source_id` |
| 8 | `Valuation!C8 = Inputs!C12*Inputs!C9` | Generated XLSX | ✅ Valid | Formula over sourced inputs; recalculation matches |
| 9 | Footer `Audit head {{meta:audit_head_hash}}` | Template | ✅ Valid | System metadata |
| 10 | `as required by Clause 4.2 of the policy` | AI draft | ❌ Rejected | Clause references must be `{{policy:…#R?.clause}}` |

### 4.11 Regeneration and traceability

- Each generation creates a **new** `output_artifact` with its own run, manifest, file hash and audit head. Earlier artifacts remain in history.
- The version diff (§9) compares manifests: "Inputs!C14: ⟨a⟩ (fact_version v2) → ⟨b⟩ (fact_version v3, reason: …)".
- Regenerating one section creates a new `note_section_version` (`supersedes_id` → previous). Human edits in other sections are untouched. Regenerating a human-edited section asks for confirmation and keeps the edited version in history.

---

## 5. Calculation engine and independent numerical verification

### 5.1 Normalisation [DESIGN]

| Aspect | Rule |
|---|---|
| Numeric type | `decimal.Decimal`, context `prec=34`, `ROUND_HALF_EVEN`. No `float` in `calc` (lint rule plus a test that scans the module's AST). |
| Money | Stored in INR (rupees). Source scale recorded. Constants: lakh = 10⁵, million = 10⁶, crore = 10⁷. |
| Currency | INR only in MVP. A non-INR value → `REJECTED` (`UNSUPPORTED_CURRENCY`). **[FUTURE]** dated FX facts. |
| Shares | Whole numbers; face value is a separate fact. |
| Percentages | Stored as fractions. Printed percentages are divided by 100 at normalisation; `unit = FRACTION`. |
| Periods | `period_type`, `period_label`, `period_end`. FY ends 31 March. Stubs are never annualised automatically. `LATEST_FY` = latest FY with restated figures in the RHP. |
| Basis | `CONSOLIDATED` for all financial calcs where the RHP presents consolidated statements. Standalone is extracted only if a field definition asks for it. Mixed bases → `NON_COMPARABLE_BASIS`. |

### 5.2 Share count and post-issue capital

```
fresh_shares(price)      = floor(ISSUE.FRESH_AMOUNT / price)   if the RHP states a rupee amount
                         = ISSUE.FRESH_SHARES                   if the RHP states a share count
post_issue_shares(price) = CAP.PRE_ISSUE_SHARES + fresh_shares(price)
                           [+ pre-IPO placement shares, only if disclosed and completed]
OFS shares do not change the share count.
```

- `price_case ∈ {LOWER, UPPER, FINAL}`. `FINAL` only exists after a verified final-price fact.
- `floor` is an assumption; the RHP's own rounding method must be confirmed (§16).
- If the RHP or NSE states a post-issue share count, it is extracted as `ISSUE.POST_SHARES_DISCLOSED` and **compared** with the computed value. A difference is a conflict (§8.6), never a silent replacement.
- Dilution from ESOPs/convertibles: basic count by default; `FULLY_DILUTED` is a separate calc only if the RHP discloses outstanding options as a fact.

### 5.3 Precision and rounding

- All intermediate values unrounded, stored in `calculation.value_unrounded`.
- Display rounding happens only in the renderer, `ROUND_HALF_UP` (what readers expect), using the §4.4 formats.
- Lot quantities: round **down** to whole lots, in both engine and Excel (`ROUNDDOWN`).
- Excel comparison tolerance: `|engine − excel| ≤ max(1e-9, 1e-12 × |engine|)`.

### 5.4 Guards

| Condition | `result_status` | Value | Display |
|---|---|---|---|
| Denominator = 0 | `DIV_BY_ZERO` | NULL | "n.m. (÷0)" |
| Negative denominator where meaningless (P/E with a loss, EV/EBITDA with negative EBITDA, ROE with negative equity) | `NOT_MEANINGFUL` | NULL | "n.m. (negative ⟨input⟩)" |
| Growth from a negative or zero base | `NOT_MEANINGFUL` | NULL | "n.m. (negative base)" |
| Ineligible input | `BLOCKED_INPUT` | NULL | "— (not verified: ⟨field⟩)" |
| Missing input | `MISSING_INPUT` | NULL | "— (not available)" |
| Incompatible period or basis | `NON_COMPARABLE_PERIOD` | NULL | "n.m. (period/basis mismatch)" |

### 5.5 Formula versioning

- `calculation_def (code, def_version)` plus `registry_version` for the set (§2.8).
- A formula change needs a new `def_version`, updated golden cases (§5.12) and a second reviewer. CI fails if `calculation_def` changes without a change under `tests/golden/`.
- Each `evaluation_run` records `calc_registry_version`, so any historical result can be reproduced.

### 5.6 Input lineage

`calculation_input` records each input as exactly one of a `fact_version_id`, an upstream `calculation_id`, or a `parameter_value`. The lineage endpoint (§10) walks this graph down to `source_citation`, so every result displays as a tree ending in highlighted pages.

### 5.7 Recalculation on upstream change

1. A new eligible `fact_version` replaces version V for field X.
2. Dependents: `SELECT calculation_id FROM calculation_input WHERE fact_version_id = V`, then recursively through `input_calculation_id`.
3. In a new `evaluation_run`, dependents are recomputed in topological order. Unaffected results are referenced, not recomputed.
4. All policy checks re-run.
5. Outputs generated from earlier runs are labelled "superseded by run ⟨n⟩".

### 5.8 Calculation catalogue (MVP registry)

`[F]` eligible fact · `[C]` calculation · `[P]` parameter. Field codes are illustrative. Money in INR; ratios as fractions. **Lineage** for every row = `calculation_input` → `fact_version` → `source_citation`.

**Financial performance** (per FY; consolidated)

| Code | Inputs | Formula | Unit | Validation |
|---|---|---|---|---|
| `REV_GROWTH` | [F] `FIN.REV_OPS` t, t−1 | `REV_t / REV_{t−1} − 1` | fraction | Both FY; base > 0 |
| `REV_CAGR_2Y` | [F] `FIN.REV_OPS` t, t−2 | `(REV_t / REV_{t−2})^(1/2) − 1` | fraction | Base > 0; Decimal `sqrt` |
| `PAT_GROWTH` | [F] `FIN.PAT` t, t−1 | `PAT_t / PAT_{t−1} − 1` | fraction | Base > 0 |
| `EBITDA_COMPUTED` | [F] `FIN.PBT`, `FIN.FIN_COST`, `FIN.DA`, `FIN.OTHER_INCOME` | `PBT + FIN_COST + DA − OTHER_INCOME` | INR | Same period. If the RHP reports EBITDA (`FIN.EBITDA_REPORTED`), compare; a difference raises a `MAJOR` exception because definitions vary |
| `EBITDA_MARGIN` | EBITDA (reported if verified, else computed; choice recorded), [F] `FIN.REV_OPS` | `EBITDA / REV_OPS` | fraction | `REV_OPS` > 0 |
| `PAT_MARGIN` | [F] `FIN.PAT`, `FIN.REV_OPS` | `PAT / REV_OPS` | fraction | Denominator choice is a config decision (§16) |
| `DEBT_EQUITY` | [F] `FIN.BORROW_NC`, `FIN.BORROW_C`, `FIN.TOTAL_EQUITY` | `(BORROW_NC + BORROW_C) / EQUITY` | x | Equity > 0; lease liabilities only if configured |
| `ROE` | [F] `FIN.PAT` t, `FIN.TOTAL_EQUITY` t (t−1 for average) | `PAT_t / avg(EQ_t, EQ_{t−1})` or `/ EQ_t` | fraction | Average vs closing is a config decision; equity > 0 |
| `ROCE` | [F] `FIN.PBT`, `FIN.FIN_COST`, equity, borrowings, optional `FIN.CASH` | `(PBT + FIN_COST) / (EQUITY + BORROWINGS [− CASH])` | fraction | Definition is config; compare with RHP-reported ROCE if disclosed |
| `RECEIVABLE_DAYS` | [F] `FIN.TRADE_REC`, `FIN.REV_OPS`, [P] days in period | `TRADE_REC / REV_OPS × days` | days | days = 365/366 or stub length |
| `INVENTORY_DAYS` | [F] `FIN.INVENTORY`, `FIN.COGS` | `INVENTORY / COGS × days` | days | COGS definition is config |
| `PAYABLE_DAYS` | [F] `FIN.TRADE_PAY`, `FIN.COGS` | `TRADE_PAY / COGS × days` | days | |
| `CASH_CONVERSION_DAYS` | [C] the three above | `REC + INV − PAY` | days | Any input blocked → blocked |
| `NET_WORKING_CAPITAL` | [F] current assets, current liabilities, cash, current borrowings | `(CA − CASH) − (CL − BORROW_C)` | INR | |

**Issue and valuation** (per `price_case`)

| Code | Inputs | Formula | Unit | Validation |
|---|---|---|---|---|
| `FRESH_SHARES` | [F] `ISSUE.FRESH_AMOUNT` or `ISSUE.FRESH_SHARES`, [P] price | §5.2 | shares | `UP_TO` qualifier → result labelled "maximum" |
| `POST_ISSUE_SHARES` | [F] `CAP.PRE_ISSUE_SHARES`, [C] `FRESH_SHARES` | `PRE + FRESH` | shares | Compared with `ISSUE.POST_SHARES_DISCLOSED` |
| `POST_ISSUE_MCAP` | [C] `POST_ISSUE_SHARES`, [P] price | `POST_SHARES × price` | INR | Feeds R2 |
| `ISSUE_SIZE` | [F] `ISSUE.FRESH_AMOUNT`, `ISSUE.OFS_SHARES`, [P] price | `FRESH + OFS_SHARES × price` | INR | Compared with NSE/ad figure (§8) |
| `DILUTION` | [C] `FRESH_SHARES`, `POST_ISSUE_SHARES` | `FRESH / POST` | fraction | |
| `PE_POST` | [C] `POST_ISSUE_MCAP`, [F] `FIN.PAT` latest FY | `MCAP / PAT` | x | PAT ≤ 0 → n.m.; FY only |
| `PE_EPS` | [P] price, [F] `FIN.EPS_DILUTED` latest FY | `price / EPS` | x | As in "Basis for Offer Price"; both P/E variants shown and labelled |
| `EV` | [C] MCAP, borrowings, [F] `FIN.CASH`, optional fresh proceeds | `MCAP + BORROWINGS − CASH [− net fresh proceeds]` | INR | Treatment of fresh proceeds is a config decision; label shows the choice |
| `EV_EBITDA` | [C] `EV`, EBITDA latest FY | `EV / EBITDA` | x | EBITDA ≤ 0 → n.m. |
| `P_S` | [C] MCAP, [F] `FIN.REV_OPS` latest FY | `MCAP / REV_OPS` | x | |
| `P_B_POST` | [C] MCAP, [F] `FIN.TOTAL_EQUITY` latest, [F] fresh amount | `MCAP / (EQUITY + FRESH_AMOUNT)` | x | Approximation, labelled; or `price / NAV_PER_SHARE` if the RHP discloses NAV |
| `PROMOTER_POST_PCT` | [F] `CAP.PROMOTER_GROUP_POST_SHARES`, [C] `POST_ISSUE_SHARES` | `PROMOTER_POST / POST` | fraction | Promoter **and** promoter group |
| `FREE_FLOAT` | [C] above | `1 − PROMOTER_POST_PCT` (MVP) | fraction | Feeds R4; policy definition may exclude other holders (§16) |
| `MIN_APPLICATION` | [F] `ISSUE.LOT_SIZE`, [P] price | `LOT × price` | INR | |

**Anchor** (anchor letter / NSE post-anchor)

| Code | Inputs | Formula | Unit | Validation |
|---|---|---|---|---|
| `ANCHOR_AMOUNT` | [F] `ANCHOR.SHARES_TOTAL`, `ANCHOR.PRICE` | `SHARES × PRICE` | INR | Compared with stated `ANCHOR.AMOUNT` |
| `ANCHOR_SUM_CHECK` | [F] per-investor allocations | `Σ allocations − ANCHOR.SHARES_TOTAL` | shares | Must equal 0, else `MAJOR` exception |
| `ANCHOR_PCT_OF_QIB` | [C] anchor shares, [F] `ISSUE.QIB_SHARES` | `ANCHOR / QIB` | fraction | Above the regulatory 60% maximum → data-error flag |
| `ANCHOR_TOP5_SHARE` | [F] allocations grouped by fund house | `Σ top 5 / total` | fraction | Fund-house grouping is a human-verified mapping |
| `ANCHOR_HHI` | [F] allocations | `Σ share_i²` | 0–1 | |
| `ANCHOR_BY_CATEGORY` | [F] allocation + category per investor | `Σ by category / total` | fraction | Category is AI-suggested, **human-verified** |
| `ANCHOR_MF_SHARE` | [C] above | MF share | fraction | Context: one-third of the anchor portion is reserved for domestic MFs |
| `ANCHOR_INVESTOR_COUNT` | [F] investors | count | int | Compared with stated count |

**Policy-support calcs** (§6): `PROPOSED_SHARES`, `BANK_HOLDING_PCT`, `INDUSTRY_EXPOSURE_POST`, `GROUP_EXPOSURE_POST`, `ISSUER_EXPOSURE_POST`, `ANNUAL_UTILISATION_POST`, `CME_UTILISATION_POST`, `STOP_LOSS_TRIGGER`.

### 5.9 Two separate numerical controls

| Control | Question it answers | What it can't catch |
|---|---|---|
| **1. Excel ↔ engine** (§5.11) | Did we render the engine's calculation into Excel correctly (cell references, functions, rounding)? | A wrong formula, because both come from one definition |
| **2. Engine ↔ golden answer key** (§5.12) | Does the engine compute what a competent analyst computes by hand from the source pages? | Errors in the golden key itself (reduced by a second reviewer) |

Both must pass. The deck must say which control proves what.

### 5.10 Synthetic edge-case tests

Each calc has hand-written synthetic tests (no Tonbo data) for: zero denominator, negative denominator, negative base, stub input to an FY-only calc, mixed bases, lakh vs million traps, Indian grouping and parenthesised negatives (through the parser), `UP_TO` qualifiers, and lot rounding.

### 5.11 Control 1: Excel agreement

1. `outputs.xlsx` writes formulas from `calculation_def.excel_template`, with references resolved to `Inputs`.
2. Recalculate with LibreOffice headless (fallback: the `formulas` Python package).
3. Compare every calculation cell with `calculation.value_unrounded` using the §5.3 tolerance.
4. Results are stored in `output_artifact.validation_findings`. **Correction to §2.4:** `calculation.excel_crosscheck` and `excel_abs_diff` are dropped, because `calculation` is immutable and the comparison belongs to a specific artifact.
5. Any mismatch → artifact `FAIL`.

### 5.12 Control 2: Golden answer key

**How cases are made:**
1. A **preparer** who did **not** write the `calc` module reads the inputs from the source pages and computes each expected result separately (spreadsheet or calculator), writing the formula in words.
2. A **reviewer** (second person, ideally with finance background) re-checks every input against the page and every result. Both names and the date are recorded in the case.
3. Cases live in the repository as YAML, one folder per company, and change only through reviewed pull requests:

```yaml
# tests/golden/tonbo/valuation.yaml
- id: GOLD-TONBO-PE-UPPER
  calc: PE_POST
  price_case: UPPER
  inputs:
    CAP.PRE_ISSUE_SHARES: {value: "⟨n⟩", source: "RHP p.⟨p⟩, Capital Structure"}
    ISSUE.FRESH_AMOUNT:   {value: "⟨a⟩", unit: INR, source: "RHP p.⟨p⟩"}
    PRICE.UPPER:          {value: "⟨u⟩", source: "Price band ad (FE), ⟨date⟩"}
    FIN.PAT.FY⟨n⟩:        {value: "⟨x⟩", unit: INR, source: "RHP p.⟨p⟩, Restated Consolidated P&L"}
  expected: "⟨e⟩"            # by hand, ≥ 6 significant digits
  expected_display: "⟨e1⟩x"
  tolerance_rel: "1e-6"
  prepared_by: ⟨name⟩
  reviewed_by: ⟨name⟩
  prepared_on: ⟨date⟩
```

4. **Synthetic golden cases** use round numbers so expected values are obvious; they cover every guard.
5. **Extraction golden key** (`tests/golden/tonbo/facts.yaml`): for each mandatory field, the expected value, unit, period, basis, document and page. Used to measure extraction accuracy.

**Rerun rules:** golden tests run in CI on every commit. Any change to `calculation_def`, `calc/` or the number parser runs the full set. A failing case blocks merging. Changing an expected value requires a commit stating why, approved by the reviewer.

**Acceptance criteria:**
- 100% of golden calc cases within tolerance (relative 1e-6 against hand values, and identical after display rounding).
- 100% of Excel calculation cells match the engine.
- 100% of synthetic edge cases return the specified `result_status`.
- Extraction accuracy is reported **as measured** on the golden fact key: a field is correct only if value, unit, period, basis and page all match. The brief's target is ≥ 95%; we report the real number.

---

## 6. Policy engine

### 6.1 Evaluation contract [DESIGN]

```
evaluate(appraisal, policy_version, run) -> list[policy_check]
  0. If sha256(uploaded POLICY_EXTRACT) ≠ policy_version.source_document_sha256
       → every rule BLOCKED, reason POLICY_SOURCE_MISMATCH. Stop.
  1. If policy_version is not APPROVED, or not effective on the appraisal's IC date
       → every rule BLOCKED, reason POLICY_VERSION_NOT_EFFECTIVE. Stop.
  2. For each rule applicable to the segment:
       inputs = facts.eligible_value(...) / calc results / proposal
       per input: OK | MISSING | CONFLICTED | UNVERIFIED | STALE | PROPOSAL_MISSING
       status = rule.evaluate(inputs)   -- pure function, unit-tested
  3. Store one policy_check per rule, with trace text and blocking_reasons.
```

Rules are pure functions of their inputs, so the same inputs always produce the same result. No rule reads anything except through `eligible_value`, calc results and the proposal.

### 6.2 Per-rule status logic

For each rule:

1. If any input is uncertain, check whether the outcome is **already certain**. Evaluate the test for every possible value of the uncertain inputs that can be enumerated (e.g. each candidate value in a conflict, each price case). If every possibility gives FAIL → **FAIL** with the note "also has unresolved inputs: …". Otherwise → **BLOCKED**.
2. If all inputs are certain but the outcome depends on a bounded unknown (price within the band) and the cases disagree → **CONDITIONAL**, with both cases shown.
3. If the rule needs judgement the engine can't make → **MANUAL_REVIEW** until a human records `PASS_MANUAL` or `FAIL_MANUAL` with evidence.
4. Otherwise PASS or FAIL.

This is how "a certain FAIL is never hidden by BLOCKED" is implemented: the FAIL is computed, not assumed.

### 6.3 The seven mandatory checks

Thresholds are the ones named in the problem statement. **Clause references are placeholders (`⟨clause⟩`) until the policy extract is read.** Where the brief's wording leaves room for interpretation, the interpretation used is stated and listed in §16.

#### R1 — Credit rating ≥ BBB− with Stable outlook

| Item | Definition |
|---|---|
| Inputs | `RATING.GRADE`, `RATING.OUTLOOK`, `RATING.AGENCY`, `RATING.INSTRUMENT`, `RATING.DATE` (rating rationale) |
| Logic | Map grades to an ordinal scale (AAA = 1 … D = lowest; `+`/`−` notches). PASS if `ordinal(grade) ≤ ordinal(BBB−)` **and** `outlook ∈ allowed set` (policy wording says "stable"; whether "Positive" also qualifies is §16). Several agencies → use the **lowest** rating unless the policy says otherwise. |
| Unit / period | Ordinal; rating as of `RATING.DATE` |
| Clause | `⟨clause⟩` |
| PASS / FAIL | As above. "Rating Watch with Negative Implications" or "Negative" outlook → FAIL |
| Missing / uncertain | Rating missing → **MANUAL_REVIEW** (an unrated issuer is common for IPOs; how the policy treats it is §16). Rating older than the policy's freshness window → **BLOCKED** (`STALE`). Rated instrument is a bank facility while the policy requires an issuer rating → **MANUAL_REVIEW** |
| Needs Proposed Amount? | No |
| Type | Appraisal check |

#### R2 — Post-issue market capitalisation ≥ ₹2,000 crore

| Item | Definition |
|---|---|
| Inputs | `CALC.POST_ISSUE_MCAP` for LOWER and UPPER (and FINAL when available) |
| Logic | `MCAP ≥ 2000 × 10⁷` INR |
| Unit / period | INR; point in time at the issue price |
| Clause | `⟨clause⟩` |
| PASS / FAIL | PASS if every available price case passes; FAIL if every case fails; **CONDITIONAL** if lower fails and upper passes. Once FINAL exists, only FINAL counts |
| Missing / uncertain | Any input to `POST_ISSUE_SHARES` or the price ineligible → BLOCKED (unless every candidate value fails → FAIL) |
| Needs Proposed Amount? | No |
| Type | Appraisal check |

#### R3 — Profitable in each of the preceding three years

| Item | Definition |
|---|---|
| Inputs | `FIN.PAT` (restated consolidated) for the three latest **full** FYs in the RHP |
| Logic | PASS if `PAT > 0` in all three |
| Unit / period | INR; FY only. Stub periods are excluded. Which PAT line ("profit for the year" vs "before exceptional items") is §16 |
| Clause | `⟨clause⟩` |
| PASS / FAIL | FAIL if any **eligible** year has `PAT ≤ 0` — shown as FAIL even if another year is still blocked |
| Missing / uncertain | Fewer than three FYs disclosed (e.g. a young company) → MANUAL_REVIEW. Any year ineligible and no eligible year fails → BLOCKED |
| Needs Proposed Amount? | No |
| Type | Appraisal check |

#### R4 — Post-issue free float ≥ 10%

| Item | Definition |
|---|---|
| Inputs | `CALC.FREE_FLOAT` per price case (from promoter-group post-issue shares and post-issue shares) |
| Logic | `FREE_FLOAT ≥ 0.10` |
| Unit / period | Fraction; post-issue |
| Clause | `⟨clause⟩` |
| PASS / FAIL | Same case logic as R2 |
| Missing / uncertain | Promoter-group post-issue holding not verified → BLOCKED. If the policy defines "free float" differently from "1 − promoter group" (§16) → MANUAL_REVIEW until the definition is encoded |
| Needs Proposed Amount? | No |
| Type | Appraisal check |

#### R5 — Bank holding below 1% of post-issue capital

| Item | Definition |
|---|---|
| Inputs | `PROP.APPLICATION_AMOUNT`, price per case, `ISSUE.LOT_SIZE`, `BANK.EXISTING_SHARES_IN_ISSUER` (from CME / internal holdings; default 0 only if a human records "no existing holding"), `CALC.POST_ISSUE_SHARES` |
| Logic | `PROPOSED_SHARES = floor(amount / (price × lot)) × lot`; `BANK_HOLDING_PCT = (EXISTING + PROPOSED_SHARES) / POST_ISSUE_SHARES`; PASS if `< 0.01` |
| Unit / period | Fraction; post-issue, assuming **full allotment** of the proposed amount (the conservative case) |
| Clause | `⟨clause⟩` |
| PASS / FAIL | Cases evaluated at LOWER and UPPER price (a lower price means more shares); disagreement → CONDITIONAL |
| Missing / uncertain | No proposal → BLOCKED (`PROPOSAL_MISSING`). Existing holding unknown → BLOCKED |
| Needs Proposed Amount? | **Yes** |
| Type | Appraisal check (also re-checked after allotment, P2) |

#### R6 — Industry/group allotment concentration ≤ ₹50 crore

| Item | Definition |
|---|---|
| Inputs | `PROP.APPLICATION_AMOUNT`; `ISSUER.INDUSTRY_CODE` and `ISSUER.GROUP` (**human-verified** mapping to the bank's classification); existing exposure for that industry/group from the CME summary (`CME.INDUSTRY_EXPOSURE`, `CME.GROUP_EXPOSURE`, with `data_as_of`) |
| Logic | Interpretation A (MVP default): `existing + proposed ≤ 50 × 10⁷` for both industry and group. Interpretation B: the ₹50 cr applies to this one allotment only (`proposed ≤ 50 cr`). **Which is correct is §16**; the rule pack encodes one, and the trace states which |
| Unit / period | INR; as of CME date |
| Clause | `⟨clause⟩` |
| PASS / FAIL | As above; headroom = limit − (existing + proposed) |
| Missing / uncertain | Industry/group mapping not confirmed → MANUAL_REVIEW. CME older than the freshness window → BLOCKED (`STALE`) |
| Needs Proposed Amount? | **Yes** |
| Type | Appraisal check |

#### R7 — Stop-loss at 5% below acquisition price

| Item | Definition |
|---|---|
| Inputs | Acquisition price (at appraisal: the proposed price case; after allotment: the actual allotment price) |
| Logic | `STOP_LOSS_TRIGGER = acquisition_price × (1 − 0.05)` |
| Unit / period | INR per share |
| Clause | `⟨clause⟩` |
| PASS / FAIL | Not evaluated at appraisal. Status **NOT_APPLICABLE** with the trigger price shown per price case and the text "Monitoring rule – applies after allotment" |
| Missing / uncertain | Price not verified → trigger shown as "—" |
| Needs Proposed Amount? | No |
| Type | **Post-allotment monitoring rule** ([FUTURE] daily check against market price) |

#### Limits: issuer, annual and overall exposure

| Rule | Inputs | Logic | Missing / uncertain | Needs amount? |
|---|---|---|---|---|
| `L1_ISSUER` | Issuer limit `⟨from policy⟩`, existing issuer exposure (CME), proposal | `existing + proposed ≤ limit`; headroom | CME stale → BLOCKED | Yes |
| `L2_ANNUAL` | Annual IPO/equity investment limit `⟨from policy⟩`, YTD utilisation (CME), proposal | `YTD + proposed ≤ limit` | YTD not in CME → MANUAL_REVIEW | Yes |
| `L3_CME` | Overall capital-market exposure limit `⟨from policy⟩` (may be regulatory and/or internal), current CME, proposal | `CME + proposed ≤ limit` | CME stale → BLOCKED | Yes |

All three are appraisal checks. Utilisation, headroom (₹ and %) and the CME as-of date are shown.

### 6.4 Overall policy state

The fixed priority is **BLOCKED > FAIL > CONDITIONAL > MANUAL_REVIEW > PASS** (NOT_APPLICABLE is excluded).

- **Overall headline** = the highest-priority status among all rules.
- But the header always lists **every** FAIL separately, so a certain FAIL is visible even when the headline is BLOCKED:

```
Policy conclusion withheld — BLOCKED (2): R5 [proposal missing], L1 [CME stale]
Certain failures (1): R3 [PAT ≤ 0 in FY⟨n−2⟩]
Conditional (1): R2 [passes at upper band only]
Manual review (1): R6 [industry mapping not confirmed]
Pass (3): R1, R4, L2     Not applicable: R7 (monitoring)
```

- A rule status can't be set to PASS by any user action. Humans can only fix inputs, record a MANUAL conclusion (MANUAL_REVIEW rules only, labelled "(manual)"), or acknowledge a FAIL (the FAIL remains).

### 6.5 Controls preserved from Sections 1–2

| Control | Enforced by |
|---|---|
| Only verified or human-resolved facts feed checks | `eligible_value` is the only read path; `ELIGIBLE_STATUSES` constant; import-linter contract |
| AI confidence only orders the review queue | `derived_confidence` is not an input to `eligible_value` (test asserts it's never read in `policy/`) |
| No manual PASS | No API endpoint accepts a status; `policy_check.manual_conclusion` only allows `PASS_MANUAL`/`FAIL_MANUAL` on `MANUAL_REVIEW` rows (DB check) |
| Corrections version and recalculate | New `fact_version` → new `evaluation_run` (§5.7) |
| Author ≠ approver for rules | `policy_version` CHECK constraint (§2.4) |
| Re-check at Submit and Approve | `workflow` runs `policy.current_version_for(appraisal)`; stores the result in `appraisal_version.policy_version_checked` and `approval.policy_current_at_decision` |
| Mismatch prevents approval | `approve_needs_current_policy` CHECK (§2.8) plus service check |

---

## 7. Proposed Application Amount vs Scenario Simulator

### 7.1 Two different things

| | Proposed Application Amount (PAA) | Scenario Simulator |
|---|---|---|
| What it is | The amount the analyst proposes to put to the IC | A sandbox to explore "what if" |
| Part of the appraisal? | **Yes** | **No** |
| Feeds policy checks? | Yes: R5, R6, L1–L3 | Never |
| Stored as | `extracted_fact` `PROP.APPLICATION_AMOUNT` + `fact_version` (`extractor = MAKER_PROPOSAL`, status `OVERRIDDEN`) | `scenario` row |
| Who can change it | The appraisal's Maker only | Any Maker or Checker on the appraisal |
| Versioned / audited | Yes, like any fact, with reason and countersign | Yes (each run is a new immutable row) |
| Shown in outputs | Yes: issue details, policy section, Working | Only if explicitly attached, as an appendix watermarked HYPOTHETICAL |
| Requires Checker review | Yes (`countersign_required = true`) | No; an attachment is listed for the Checker to see |

### 7.2 PAA rules [DESIGN]

- **Entry:** amount in ₹ (whole rupees), a reason (≥ 15 chars), and optionally an intended investor category (`QIB` for MVP).
- **Validation:** `> 0`; `≥ MIN_APPLICATION` at the upper price; the lot rounding is shown ("⟨n⟩ lots = ⟨shares⟩ shares at upper band"). The system doesn't validate whether the amount is *advisable*; that's the IC's decision.
- **Change:** a new `fact_version` with `supersedes_version_id`, actor, timestamp, reason. This starts an `evaluation_run` (`trigger = PROPOSAL_CHANGE`). The run summary shows what changed ("R5 PASS → CONDITIONAL").
- **Checker view:** the approval screen shows the PAA history (all versions), the policy consequences at each version, and requires a countersign.
- **No PAA** → amount-dependent rules are BLOCKED (`PROPOSAL_MISSING`). The rest of the appraisal is unaffected.
- **Wording:** shown as "Proposed application amount (for IC consideration)". Never "recommended" or "approved investment".

### 7.3 Scenario rules [DESIGN]

- **Reads:** eligible facts, calc results and CME values via a **read-only** service interface `scenario.inputs_snapshot(appraisal_id)`, which copies the values and their version IDs into `scenario.input_snapshot`.
- **Hypothetical inputs:** amount, price (within band), assumed subscription (times) → allotment fraction = `min(1, 1 / subscription)`, optional assumed listing price.
- **Computes:** the same pure functions as the policy rules (`policy.rules.*` are importable pure functions), but on the scenario's copied inputs. Results are written **only** to `scenario.outputs`.
- **Never writes** to `fact_version`, `extracted_fact`, `calculation`, `policy_check`, `approval`, or the appraisal state. Enforced three ways:
  1. The `scenario` module depends only on `policy.rules` (pure functions) and the read-only snapshot interface (import-linter contract).
  2. The scenario code path runs in a transaction marked `SET TRANSACTION READ ONLY`, except the single final `INSERT INTO scenario` done by a separate function with no other write access.
  3. A test runs 100 random scenarios and asserts that row counts in all appraisal tables are unchanged.
- **Label:** `HYPOTHETICAL SCENARIO – NOT A RECOMMENDATION` on every screen, export and chart (DB CHECK on `scenario.label`, §2.4).
- **Language:** "limit reached at ₹⟨y⟩ cr under these assumptions". Never "maximum", "optimal", "suggested", "recommended" (a copy-lint test over UI strings).
- **Staleness:** if any snapshot version is no longer current, the scenario is shown as `STALE` and can't be attached until re-run.
- **Prohibited functionality:** no order placement, bid file, application form, or "use this amount as proposal" button. If the analyst wants to propose an amount they saw in a scenario, they type it in the PAA panel and give a reason, which is a deliberate act.

### 7.4 Data flow

```
                ┌──────────────── appraisal (authoritative) ────────────────┐
 documents ──▶ facts ──▶ eligible_value ──▶ calc ──▶ policy ──▶ outputs ──▶ approval
                 ▲                                    ▲
                 │ Maker enters PAA (fact_version)    │
                 └────────────────────────────────────┘
                                │ read-only snapshot (copies values + version IDs)
                                ▼
                    ┌─────── scenario (sandbox) ───────┐
                    │ hypothetical inputs + pure rules │──▶ scenario.outputs (HYPOTHETICAL)
                    └──────────────────────────────────┘
                     no arrow back into the appraisal
```

---

## 8. Conflict intelligence and source hierarchy

### 8.1 Field-specific source rules [DESIGN]

Stored in `field_def.source_rule` (versioned, §2.3). The default ranks follow the brief: RHP (1) → exchange / issuer / lead-manager filings (2) → anchor filing (3) → Investment Policy (4) → approved public snapshots (5) → previous notes (6, never evidence).

| Field family | Rule | Preferred source | Notes |
|---|---|---|---|
| Restated financials, capital structure, objects, risk factors | `PREFER_RANK` | RHP | Other sources rarely restate these; any difference is a conflict |
| Price band, lot size, bid dates | `PREFER_LATEST_OFFICIAL` | NSE issue information / price band ad | RHP is usually silent (field `NOT_APPLICABLE` there) |
| Issue size, shares offered (final), anchor totals | `PREFER_LATEST_OFFICIAL` | NSE post-anchor / anchor letter | Earlier RHP `UP_TO` values are consistency-checked (`exact ≤ cap`), not conflicts |
| Anchor investor list and allocations | `MUST_AGREE` | Anchor letter vs NSE post-anchor | Any mismatch is Material |
| Rating, outlook, rating date | `PREFER_LATEST_OFFICIAL` | Rating rationale (the dated document) | A snapshot showing a different rating → Material conflict |
| Subscription and market data | `PREFER_LATEST_OFFICIAL` | Approved snapshot with the latest `retrieved_at` | Staleness window applies |
| Policy thresholds | Not reconciled | `policy_version` only | Extract hash must match (§6.1) |
| Existing exposure | Not reconciled | CME summary | Staleness window applies |

"Latest official" uses the document's `version_date` (or `retrieved_at` for snapshots) among sources of rank ≤ 3. Rank 5 snapshots can't override rank 1–3 documents; they can only raise a conflict.

### 8.2 Comparison pipeline

For each key `(field_code, period_label, basis)` with ≥ 2 candidates in status `EXTRACTED`, `VERIFIED` or `OVERRIDDEN`:

1. **Normalise** each to base units (§5.1). Values whose scale couldn't be determined were already rejected (L3).
2. **Check dimensions**: units must match; periods must match; basis must match. A mismatch here means the candidates are **not the same fact** → they're split into separate keys and an exception records "possible mis-labelling" (they are not compared as a conflict).
3. **Qualifiers**: `UP_TO` vs `EXACT` → consistency test only (`exact ≤ cap`). A failure is Material.
4. **Difference**: `|a − b| ≤ max(abs_tol, rel_tol × max(|a|,|b|))`. Any sign difference, or zero vs non-zero, is never within tolerance (M2).
5. **Impact test** (M1): run the policy rules with each candidate substituted. If any rule's status differs → **Material**, whatever the tolerance says.
6. Classify (next section). Store `conflict` with `materiality_reason`, `impact`, `suggested_version_id`, `suggestion_rule`.

### 8.3 Classification and who decides

| Class | System condition | What happens | Human role |
|---|---|---|---|
| **Equivalent** | Identical after normalisation (e.g. ₹1,000 million = ₹100 crore) | `AUTO_LINKED`; no exception; shown collapsed in the conflict log | None required; visible in the log and the Working's Sources tab |
| **Immaterial (suggested)** | Within tolerance **and** no policy impact **and** no sign difference | `OPEN`, severity MINOR; **does not block** calcs (the suggested candidate is used provisionally and the calc is marked "provisional – conflict open") | **Reviewer must confirm** the classification and the selection before Submit. AI and rules can only *suggest* Immaterial |
| **Material** | Outside tolerance, or sign difference, or policy impact, or `MUST_AGREE` mismatch, or top-rank tie | `OPEN`, severity CRITICAL; field `CONFLICTED`; dependent calcs and checks BLOCKED | Reviewer resolves with rationale; countersign required |

**Change from v2:** Immaterial conflicts no longer resolve themselves. They don't block work, but they appear in the conflict queue and Submit stays disabled until a human confirms each one. The `conflict_resolution.confirmed_materiality` column records the human's classification (§2.8). The AI may propose a classification (`materiality_suggested_by = 'AI_SUGGESTION'`), but it is never applied without a human.

**Correction to §3 step 9:** for an *Immaterial (suggested)* conflict, `eligible_value` returns the suggested candidate flagged `PROVISIONAL`. Calcs using it are stored with flag `PROVISIONAL_INPUT`; policy checks using it show their status with a "provisional" marker. Submit requires no provisional inputs.

### 8.4 Resolution

1. The reviewer sees each candidate with page image, rank, raw and normalised value, the difference and tolerance, the system's suggestion and its reason, and the impact list.
2. Actions: **Accept suggestion** · **Choose other** · **Manual value + supporting document** · **Escalate to Checker**.
3. Required: rationale (≥ 20 chars) and confirmed materiality.
4. Effects (one transaction): `conflict_resolution` insert; new `fact_version` (`RESOLVED`, `countersign_required = true` for Material); `conflict.status = RESOLVED`; `audit_event`s; then an `evaluation_run`.
5. The losing candidates stay as they were (not deleted, not rejected) and appear in the Working's Sources tab with "not selected – C-⟨n⟩".

### 8.5 Handling specific cases (generic examples, no Tonbo values)

| Case | Example | Handling |
|---|---|---|
| Equivalent values | RHP "₹⟨a⟩ million"; ad "₹⟨a/10⟩ crore" | Equivalent; auto-linked |
| Immaterial difference | RHP total issue ₹⟨x⟩ cr; snapshot rounds to one decimal; no rule changes | Immaterial (suggested); provisional; reviewer confirms |
| Material difference | NSE post-anchor anchor shares ≠ anchor letter total | Material (`MUST_AGREE`); BLOCKED until resolved |
| Within tolerance but policy-relevant | Two market-cap inputs differ by a rounding unit, and the result sits right at ₹2,000 cr | Material by impact test (R2 flips) |
| Conflicting dates | Ad shows bid close ⟨d1⟩; NSE shows ⟨d2⟩ | Dates have zero tolerance → Material. Suggestion: later-dated official document; reviewer confirms (a corrigendum may explain it) |
| Consolidated vs standalone | Extracted PAT from a standalone table while the slot needs consolidated | Not a conflict: different keys (basis). The consolidated key is MISSING if no consolidated candidate exists; exception says "only standalone found" |
| Different share-count bases | RHP post-issue shares at upper band vs NSE figure after final price | Different `price_case` → different keys. `FINAL` replaces band cases for policy once verified |
| Stale market/exposure data | Snapshot `retrieved_at` older than window; CME `data_as_of` older than window | `STALE_DATA` exception; affected rules BLOCKED (`STALE`); refresh by uploading a newer snapshot |
| Missing or ambiguous policy inputs | Policy extract doesn't define "group" | Rule → MANUAL_REVIEW with the ambiguity in the trace; listed in §16 for Compliance |

### 8.6 Computed vs disclosed

When the engine computes a value that a document also states (post-issue shares, issue size, anchor amount), the two are compared like any conflict. The computed value is a candidate with `extractor = 'RULE'` and a citation set pointing to its inputs. A difference is usually a sign of a wrong input or a different basis, which is exactly what an analyst needs to see.

---

## 9. Maker-checker, approvals and audit integrity

### 9.1 Roles and identity rules

| Role | Can | Cannot |
|---|---|---|
| Maker | Upload, verify, override, resolve, enter PAA, edit narrative, generate drafts, submit | Approve or countersign anything |
| Checker | Comment, return, countersign, approve (level 1) | Approve a version they edited; approve with unresolved items |
| Approver (level 2, optional) | Approve (level 2) | Same restrictions as Checker; must be a different person from the level-1 approver |
| Compliance | Author or approve policy versions (not both for the same version) | Edit appraisals |
| Viewer | Read (subject to confidentiality) | Anything else |

Identity rules are about **users**, not roles: a user with both Maker and Checker roles still can't approve a version they edited (`approver_id ∉ appraisal_version.editors ∪ {submitted_by}`).

### 9.2 Lifecycle

```
DRAFT(v1) ──Maker submits──▶ SUBMITTED(v1)
SUBMITTED(v1) ──Checker returns (comment)──▶ RETURNED(v1, frozen) ; system creates DRAFT(v2)
DRAFT(v2) ──Maker corrects, submits──▶ SUBMITTED(v2)
SUBMITTED(v2) ──Checker countersigns items, approves (L1)──▶ [if levels = 2] awaits L2
              ──Approver approves (L2)──▶ APPROVED(v2) ──▶ final documents + anchor
APPROVED(vN) ──Checker reopens (reason)──▶ DRAFT(vN+1) (approved version remains)
```

**Submit gate** (all must hold; failures returned as a list):
- No open CRITICAL exception; no `PROVISIONAL` input; no open conflict.
- No unresolved `REQUEST_CHANGE` comment.
- Latest IC Note and Working artifacts for this version have `validation_result = PASS`.
- Policy re-check: the locked version is still the current effective version, or a newer one has been applied and the appraisal re-evaluated.
- Submit freezes the version: computes `content_hash` over (fact version IDs, resolution IDs, calc IDs, check IDs, note section version IDs, artifact hashes), stores `audit_head_hash` and `policy_version_checked`.

**Approve gate:**
- Approver ∉ editors ∪ {submitter}; for L2, also ≠ L1 approver.
- `viewed_content_hash` = the version's `content_hash` (the approver saw what they're approving).
- Every `countersign_required` item in the version has a `COUNTERSIGN` approval.
- Policy re-check passes again (`policy_current_at_decision = true`).
- Chain verification of the appraisal's audit chain passes.

**Return:** comment required (≥ 10 chars). The returned version stays frozen. A new DRAFT version is created by copying pointers (no data is copied or changed). The Maker's corrections create new fact versions under the new appraisal version.

### 9.3 Audit event and hash chain

Fields: §2.4 (14). Key points:

- **Canonical form:** JSON with sorted keys, UTF-8, no whitespace, decimals as strings, timestamps in UTC ISO-8601 with microseconds. Excludes `hash`.
- **Hash:** `hash = SHA-256(prev_hash ‖ canonical_json)`. The first event of a chain uses `prev_hash = SHA-256("attestra:" ‖ chain_key)`.
- **Ordering:** `pg_advisory_xact_lock(hashtext(chain_key))`, then `seq = max(seq) + 1`, in the same transaction as the business change.
- **What is audited:** every insert into the immutable tables, every status change of mutable rows (`conflict`, `exception`, `extraction_job`, `appraisal`), downloads, logins to an appraisal with RESTRICTED data, and failed gate checks (with reasons).

**Verification process** (`GET /appraisals/{id}/audit/verify`):
1. Read the chain ordered by `seq`. Check `seq` has no gaps.
2. Recompute each hash from the canonical form and `prev_hash`; compare.
3. Compare the head at each `approval.audit_head_hash` and each `output_artifact.audit_head_hash` with the recomputed hash at that point.
4. **[P1]** Compare with the external anchor log (§9.4).
5. Return `{ok, events_checked, first_break_seq, anchors_matched, anchors_mismatched}`.

### 9.4 External anchoring

**Why:** a DBA could rewrite events and recompute every hash, and the chain would still verify internally. Anchoring means copies of the head hash exist **outside** the database at known points in time.

| Anchor | Where | When | MVP? |
|---|---|---|---|
| Approval record | `approval.audit_head_hash` | Every approval decision | P0 (but it's inside the DB, so on its own it's not external) |
| Generated documents | Word footer + document properties; Excel Cover sheet + properties | Every generation | **P0** — files are distributed outside the system (email, IC pack), so a rewritten chain no longer matches copies people already hold |
| Anchor log | Append-only file on a separate volume or object storage with object lock (e.g. S3 Object Lock in compliance mode), one JSON line per anchor: `{chain_key, seq, hash, ts}` | Every submit/approve and hourly | **P1** |
| Third-party timestamp | RFC 3161 timestamp authority or email to a compliance mailbox | At approval | **[FUTURE]** |

**What this achieves:** to hide a change, an attacker would have to rewrite the database **and** every distributed document **and** the write-once log. What it doesn't achieve: it doesn't stop a change, it makes the change detectable. Say this plainly in the deck.

### 9.5 Complete lifecycle example

Users: **Asha** (Maker), **Rohan** (Checker), **Meera** (second Checker / Approver). `required_approval_levels = 1`.

| # | Actor | Action | Versions / rows created | Appraisal state |
|---|---|---|---|---|
| 1 | Asha | Creates appraisal; locks `policy_version` ⟨v⟩ | `appraisal`, `appraisal_version` v1 (DRAFT) | v1 DRAFT |
| 2 | system | Ingests documents; extracts PAT FY⟨n⟩ | `fact_version` fv1 (CANDIDATE) → fv2 (EXTRACTED) | |
| 3 | Asha | Verifies PAT after checking row, column and statement title | fv3 (VERIFIED), editors = {Asha} | |
| 4 | system | Detects bid-close date conflict ad vs NSE | `conflict` C-03 (Material) | |
| 5 | Asha | Resolves C-03 choosing NSE, rationale | `conflict_resolution` r1 (countersign PENDING); fv (RESOLVED) | |
| 6 | Asha | Enters PAA ₹⟨a⟩ cr, reason | PAA fv p1 (countersign required); `evaluation_run` 12 | |
| 7 | Asha | Generates Working and Note; firewall clean | `output_artifact` x1, d1 (PASS, watermark DRAFT) | |
| 8 | Asha | Submits | v1: `content_hash` H1, `audit_head_hash` A1, policy checked ✓ | v1 SUBMITTED |
| 9 | Rohan | Comments on PAT: "use the figure after the restatement note ⟨n⟩"; returns | `reviewer_comment` (REQUEST_CHANGE); `approval` (RETURN) | v1 RETURNED; v2 DRAFT created |
| 10 | Asha | Overrides PAT with document + reason; replies to comment; resolves it | fv4 (OVERRIDDEN, countersign required), editors(v2) = {Asha}; `evaluation_run` 13 | |
| 11 | Asha | Regenerates outputs; submits | x2, d2; v2 `content_hash` H2, head A2 | v2 SUBMITTED |
| 12 | Rohan | Countersigns r1, p1, fv4 | 3 × `approval` (COUNTERSIGN) | |
| 13 | Rohan | Approves v2 (he didn't edit v2) | `approval` (APPROVE, L1, viewed H2, head A3, policy current ✓) | v2 APPROVED |
| 14 | system | Final outputs with head A3 printed; anchor log line (P1) | x3, d3 (`is_final = true`) | |

If Rohan had edited a value in step 9 instead of commenting, he would be in `editors(v2)` and **Meera** would have to approve v2. This is the corrected version of the v2 demo.

Every row above has an `audit_event`; the audit export (§2.7 view) shows each with file, page, original value, revised value, reviewer, rationale, timestamp and version.

---

## 10. REST API and service boundaries

### 10.1 Architecture: modular monolith

One FastAPI process, one worker process (same codebase), one PostgreSQL database, one file store. No microservices: the workload is a few appraisals at a time, and transactional consistency between facts, runs and audit events matters more than independent scaling.

```
attestra/
  api/            FastAPI routers, auth, request/response schemas (pydantic)
  documents/      upload, hashing, register, page rendering
  pipeline/       parse, ocr, locate, extract (LLM adapter), validate      ← runs in worker
  facts/          ledger, eligible_value(), proposal (PAA)
  reconcile/      field_def, comparison, conflicts, resolutions
  calc/           registry, Decimal engine, lineage
  policy/         rule packs, rules/ (pure functions), evaluator
  scenario/       sandbox (read-only snapshot + pure rules)
  narrative/      fact sheets, LLM drafting
  firewall/       token detection, artifact validation
  outputs/        xlsx, docx, pdf
  workflow/       versions, gates, approvals, comments, exceptions
  audit/          events, chain, verify, anchor
```

**Boundaries enforced with `import-linter` contracts:** `calc` and `policy` may import `facts.eligible_value` but not `facts` internals; `scenario` may import `policy.rules` and `facts.snapshot` only; nothing imports `scenario`; only `audit` writes `audit_event`; LLM calls only from `pipeline` and `narrative`.

**Worker:** RQ (Redis) or a Postgres-backed queue (`procrastinate`) for pipeline jobs and document generation. In the demo, a thread pool is acceptable.

### 10.2 Conventions

- Base path `/api/v1`. JSON. UUIDs as strings. Money as **strings** of base-unit integers or decimals (never JSON floats).
- **Auth:** bearer token (JWT) issued by a local login for MVP; claims `sub`, `roles`, `max_confidentiality`. **[FUTURE]** bank SSO (SAML/OIDC).
- **Authorisation:** role check per endpoint + appraisal membership + confidentiality filter on documents and values (§15 S-items).
- **Concurrency:** state-changing requests on an appraisal take `If-Match: <appraisal_version content or etag>`; mismatch → 409.
- **Idempotency:** `Idempotency-Key` header on POSTs that create artifacts or approvals.
- **Errors:** `{"error": {"code": "GATE_FAILED", "message": "...", "details": [...]}}`. Codes used below: `VALIDATION_ERROR` 422, `FORBIDDEN` 403, `NOT_FOUND` 404, `DUPLICATE` 409, `VERSION_CONFLICT` 409, `GATE_FAILED` 409, `INELIGIBLE_SOURCE` 422, `POLICY_NOT_CURRENT` 409.

### 10.3 Endpoints

#### Documents

**`POST /appraisals/{aid}/documents`** — upload a document. Role: Maker. Multipart: `file` + `metadata` JSON.
```json
// metadata
{"doc_type":"PRICE_BAND_AD","source_owner":"Issuer (newspaper ad)","confidentiality":"PUBLIC",
 "version_date":"⟨date⟩","retrieved_at":null,"data_as_of":null,"source_rank":2}
// 201
{"document_id":"…","sha256":"…","page_count":1,"is_scanned":true,
 "evidence_eligible":true,"extraction_job_id":"…","status":"QUEUED"}
```
Errors: 422 missing metadata / snapshot without `retrieved_at` / disallowed type; 409 `DUPLICATE` with existing `document_id`; 403 confidentiality above user clearance.

**`GET /appraisals/{aid}/documents`** — register. Role: any member (RESTRICTED rows hidden below clearance).
```json
{"items":[{"document_id":"…","doc_type":"RHP","file_name":"⟨file⟩","sha256":"…","version_date":"⟨date⟩",
  "source_owner":"Issuer","source_rank":1,"confidentiality":"PUBLIC","retrieved_at":null,
  "ingested_at":"…","pipeline_stage":"DONE","ocr_pages":0}],
 "missing_mandatory":["CME_SUMMARY"]}
```

**`GET /documents/{did}/pages/{n}`** — page image URL, words with bboxes, `ocr_used`, `ocr_mean_conf`, `section_hint`. Role: member with clearance.

#### Extraction job

**`GET /extraction-jobs/{jid}`** — Role: member.
```json
{"job_id":"…","document_id":"…","stage":"EXTRACT","pages_total":⟨n⟩,"pages_done":⟨m⟩,"ocr_pages":0,
 "facts_proposed":⟨k⟩,"facts_rejected":⟨r⟩,"warnings":[{"page":⟨p⟩,"code":"TABLE_NO_SCALE"}],"error":null}
```
`POST /documents/{did}/reprocess` (Maker) re-runs the pipeline with the current pipeline version; old facts remain.

#### Facts

**`GET /appraisals/{aid}/facts?section=FIN&status=EXTRACTED&needs_attention=true`** — list. Role: member.
```json
{"items":[{"fact_id":"…","field_code":"FIN.PAT","label":"Profit after tax","period_label":"FY⟨n⟩",
  "basis":"CONSOLIDATED","current":{"version_id":"…","version_no":2,"status":"EXTRACTED",
  "value_raw":"⟨x⟩","value_numeric":"⟨X⟩","unit":"INR","source_scale":"MILLION","qualifier":"EXACT",
  "derived_confidence":"0.93","citation":{"document":"RHP","page":⟨p⟩,"strength":"STRONG"}},
  "eligible":false,"open_conflict":null}]}
```

**`GET /facts/{fid}`** — detail: all versions, all citations (with bboxes and excerpts), conflicts, dependents (calcs and checks using it), comments.

**`POST /facts/{fid}/verify`** — Role: Maker.
```json
{"version_id":"…","confirm_weak_citation":false}
// 200
{"new_version_id":"…","status":"VERIFIED","evaluation_run_id":"…","impact":{"calcs":3,"checks_changed":[]}}
```
Errors: 409 `VERSION_CONFLICT` (stale `version_id`); 422 weak citation without `confirm_weak_citation: true`; 422 status not `EXTRACTED`.

**`POST /facts/{fid}/correct`** — override, re-cite, reject or mark N/A. Role: Maker.
```json
{"version_id":"…","action":"OVERRIDE","value_raw":"⟨y⟩","source_scale":"MILLION",
 "citation":{"document_id":"…","page_no":⟨p⟩,"value_bbox":[0.61,0.42,0.68,0.44]},
 "supporting_document_id":"…","reason":"Restatement note ⟨n⟩ revises FY⟨n⟩ PAT"}
// 200
{"new_version_id":"…","status":"OVERRIDDEN","countersign_required":true,"evaluation_run_id":"…"}
```
`action ∈ OVERRIDE | RECITE | REJECT | NOT_APPLICABLE`. Errors: 422 reason < 15 chars; 422 OVERRIDE without document; 422 `INELIGIBLE_SOURCE` (previous note).

#### Conflicts

**`GET /appraisals/{aid}/conflicts?status=OPEN`**
```json
{"items":[{"conflict_id":"…","ref":"C-03","field_code":"ISSUE.CLOSE_DATE","materiality":"MATERIAL",
  "materiality_reason":"Dates have zero tolerance","is_test_injected":false,
  "candidates":[{"version_id":"…","document":"PRICE_BAND_AD","rank":2,"value_text":"⟨d1⟩","page":1},
                {"version_id":"…","document":"NSE_ISSUE_INFO","rank":2,"value_text":"⟨d2⟩","page":⟨p⟩}],
  "suggested_version_id":"…","suggestion_rule":"PREFER_LATEST_OFFICIAL",
  "impact":{"calcs":[],"checks":[],"note_sections":["ISSUE_DETAILS"]}}]}
```

**`POST /conflicts/{cid}/resolve`** — Role: Maker (Checker may resolve escalated conflicts; they then become an editor of the version).
```json
{"action":"CHOOSE_OTHER","selected_version_id":"…","confirmed_materiality":"MATERIAL",
 "rationale":"NSE issue information dated after the ad; matches exchange schedule"}
// 200
{"resolution_id":"…","resolved_version_id":"…","countersign_status":"PENDING","evaluation_run_id":"…",
 "impact":{"checks_changed":[]}}
```
Errors: 422 rationale < 20; 422 missing `confirmed_materiality`; 422 `INELIGIBLE_SOURCE`; 422 MANUAL_VALUE without document.

#### Calculations

**`POST /appraisals/{aid}/evaluation-runs`** — manual re-run. Role: Maker. Body `{"reason":"…"}` → `{"evaluation_run_id":"…","summary":{…}}`. Normally runs are triggered automatically.

**`GET /appraisals/{aid}/calculations?run=latest`**
```json
{"evaluation_run_id":"…","items":[{"calculation_id":"…","calc_code":"POST_ISSUE_MCAP","price_case":"UPPER",
  "value_unrounded":"⟨m⟩","display_value":"₹⟨m1⟩ cr","unit":"INR","result_status":"OK","flags":[],
  "formula":"POST_ISSUE_SHARES × price"}]}
```

**`GET /calculations/{cid}/lineage`** — tree down to citations:
```json
{"calc_code":"POST_ISSUE_MCAP","value":"⟨m⟩","inputs":[
  {"name":"post_issue_shares","calculation":{"calc_code":"POST_ISSUE_SHARES","inputs":[
    {"name":"pre","fact_version":{"field_code":"CAP.PRE_ISSUE_SHARES","value":"⟨n⟩","status":"VERIFIED",
      "citation":{"document":"RHP","page":⟨p⟩,"excerpt":"…"}}}, …]}},
  {"name":"price","parameter":"⟨u⟩","fact_version":{"field_code":"PRICE.UPPER", …}}]}
```

#### Policy

**`POST /appraisals/{aid}/policy/evaluate`** — Role: Maker/Checker. Runs within a new evaluation run.

**`GET /appraisals/{aid}/policy?run=latest`**
```json
{"policy_version":{"id":"…","label":"⟨v⟩","rules_sha256":"…","approved_by":"…","current":true,
   "source_hash_match":true},
 "overall":{"headline":"BLOCKED","blocked":["R5","L1"],"fail":["R3"],"conditional":["R2"],
   "manual":["R6"],"pass":["R1","R4","L2"],"not_applicable":["R7"]},
 "checks":[{"rule_id":"R2_MCAP","clause":"⟨clause⟩","status":"CONDITIONAL",
   "threshold_display":"₹2,000 cr","per_case":{"LOWER":{"actual":"₹⟨l⟩ cr","status":"FAIL"},
   "UPPER":{"actual":"₹⟨u⟩ cr","status":"PASS"}},"headroom_display":"…",
   "blocking_reasons":[],"trace":"POST_ISSUE_MCAP(LOWER)=… < 2000 cr; (UPPER)=… ≥ 2000 cr → CONDITIONAL"}]}
```

**`POST /policy-checks/{pcid}/manual-conclusion`** — Role: Maker (recorded) and must be countersigned. Body `{"conclusion":"PASS_MANUAL","evidence_document_id":"…","reason":"…"}`. 422 if the check isn't `MANUAL_REVIEW`.

**`POST /policy-checks/{pcid}/acknowledge-breach`** — Role: Checker. Body `{"reason":"…"}`. FAIL remains FAIL.

**Policy administration** (Compliance): `POST /policies/{pid}/versions` (draft, validated against JSON schema), `POST /policy-versions/{vid}/approve` (403 if approver = author).

#### Proposed Application Amount

**`PUT /appraisals/{aid}/proposed-amount`** — create or change. Role: the appraisal's Maker.
```json
{"amount_inr":"⟨a⟩","investor_category":"QIB","reason":"Proposed size for IC consideration based on ⟨…⟩"}
// 200
{"fact_id":"…","version_id":"…","version_no":2,"lots_at_upper":⟨k⟩,"shares_at_upper":⟨s⟩,
 "countersign_required":true,"evaluation_run_id":"…",
 "impact":{"checks_changed":[{"rule":"R5","from":"BLOCKED","to":"PASS"}]}}
```
Errors: 422 ≤ 0, fractional, below minimum application, reason < 15; 403 not the Maker; 409 version submitted/frozen.

**`GET /appraisals/{aid}/proposed-amount/history`** — every version with actor, time, reason and the policy outcome of the run it triggered.

#### Scenarios

**`POST /appraisals/{aid}/scenarios`** — create and run. Role: Maker/Checker.
```json
{"name":"Upper band, ⟨x⟩× QIB subscription","inputs":{"amount_inr":"⟨a⟩","price_case":"UPPER",
 "assumed_subscription_x":"⟨x⟩","assumed_listing_price":null}}
// 201
{"scenario_id":"…","label":"HYPOTHETICAL SCENARIO – NOT A RECOMMENDATION","stale":false,
 "outputs":{"allotted_shares":"…","limits":[{"rule":"R5","headroom_display":"…","status":"PASS"},
 {"rule":"L1","headroom_display":"…","status":"BLOCKED","reason":"CME stale"}],
 "limit_reached_at":{"amount_display":"₹⟨y⟩ cr","constraint":"R5"}}}
```
`POST /scenarios/{sid}/attach` (Maker; 409 if stale). There is **no** endpoint that copies a scenario value into the PAA.

#### Outputs

**`POST /appraisals/{aid}/outputs`** — Role: Maker.
```json
{"kind":"IPO_WORKING_XLSX","evaluation_run_id":"…"}       // or IC_NOTE_DOCX, IC_NOTE_PDF, EXCEPTION_REPORT
// 202 → poll GET /outputs/{oid}
{"output_id":"…","validation_result":"PASS","watermark":"DRAFT","file_sha256":"…",
 "audit_head_hash":"…","download_url":"…","findings":[]}
```
Failure: `validation_result: "FAIL"` with findings (`{"location":"Valuation!C8","code":"CONSTANT_OUTSIDE_INPUTS"}`); download gives the diagnostic copy only.

**`POST /appraisals/{aid}/note-sections/{code}/draft`** — AI draft of one section (Maker). Returns the section with placeholders and the firewall result.

**`PUT /appraisals/{aid}/note-sections/{code}`** — human edit (Maker). Response includes `firewall_findings`; unsourced numbers produce an exception.

#### Workflow

**`POST /appraisals/{aid}/submit`** — Role: Maker.
```json
{"comment":"Ready for review"}
// 200
{"version_no":2,"state":"SUBMITTED","content_hash":"…","audit_head_hash":"…","policy_version_checked":"…"}
// 409
{"error":{"code":"GATE_FAILED","details":[{"code":"OPEN_CRITICAL_EXCEPTION","ref":"EX-031"},
 {"code":"PROVISIONAL_INPUT","ref":"C-05"},{"code":"POLICY_NOT_CURRENT","newer":"⟨v'⟩"}]}}
```

**`POST /appraisal-versions/{vid}/decision`** — Role: Checker / Approver.
```json
{"decision":"RETURN","comment":"Please use the restated figure per note ⟨n⟩","viewed_content_hash":"…"}
{"decision":"COUNTERSIGN","target_resolution_id":"…","viewed_content_hash":"…"}
{"decision":"APPROVE","level":1,"viewed_content_hash":"…","comment":"…"}
// 200 (APPROVE)
{"approval_id":"…","state":"APPROVED","audit_head_hash":"…","policy_current_at_decision":true,
 "final_outputs":["…","…"]}
```
Errors: 403 approver is an editor or the submitter; 409 hash mismatch; 409 pending countersigns; 409 `POLICY_NOT_CURRENT`.

**Comments:** `POST /appraisals/{aid}/comments` (anchor: exactly one of fact/conflict/calc/rule/section), `POST /comments/{id}/reply`, `POST /comments/{id}/resolve`.

#### Audit

**`GET /appraisals/{aid}/audit?entity_type=fact_version&action=FACT_OVERRIDDEN&format=json|csv|xlsx`** — Role: Checker, Compliance (Maker sees own appraisal). CSV columns = the brief's columns (§2.7 view).

**`GET /appraisals/{aid}/audit/verify`**
```json
{"ok":true,"events_checked":⟨n⟩,"first_break_seq":null,
 "anchors":{"approvals":{"checked":2,"matched":2},"artifacts":{"checked":6,"matched":6},
            "external_log":{"checked":0,"matched":0,"enabled":false}}}
```

**`GET /appraisals/{aid}/versions/{a}/diff/{b}`** — facts changed (with before/after and reasons), resolutions, PAA changes, check status changes, note section changes, manifest differences.

---

## 11. UI screens

Priority column: **P0** must be in the demo · **P1** if time allows · **P2** later. Stack: React (Next.js) + TanStack Table + PDF.js with an SVG overlay for bboxes.

| # | Screen | Pri. | Purpose | Shows | Main actions | Data | Warnings / indicators | Prohibited |
|---|---|---|---|---|---|---|---|---|
| 1 | Executive Dashboard | P1 (P0: a simple list) | See all appraisals and what needs attention | Appraisals with segment, bid close countdown, state, exception counts (C/M/m), policy headline | Open appraisal; filter | `appraisal`, `exception`, latest `policy_check` | Bid close < 48 h; CRITICAL exceptions; pending my approval | Editing anything from the list |
| 2 | IPO Workspace | **P0** | Home for one appraisal | Stage tracker with open counts; readiness (mandatory fields verified %, conflicts open, rules blocked); key facts; activity feed; version badge `v2 · DRAFT` | "Next blocking item"; open any stage | readiness endpoint | Policy not current; documents missing; DRAFT watermark state | — |
| 3 | Document Evidence Viewer | **P0** | Show exactly where a value came from | Page image with highlighted value bbox, row-label bbox and column-header bbox (three colours); statement title; OCR confidence; excerpt | Zoom; jump between citations; drag a new bbox (re-cite) | `document_page`, `source_citation` | `WEAK` / `APPROX_OCR` citation banner; "OCR page" chip | Editing the document; hiding the excerpt |
| 4 | Fact Review & Verification | **P0** | Turn extracted values into verified ones | Grid by section: field, value (raw and normalised), unit, period, basis, citation chip, derived confidence (sort only), status | V verify · E correct · R reject · N/A; filter "needs attention"; keyboard navigation | facts endpoints | Unverified count; `SOURCE_SUPERSEDED`; scale and period shown prominently | Verifying a `WEAK` citation without confirming; correcting without reason/document; selecting a previous-note source |
| 5 | Conflict Resolution Centre | **P0** (one flow) / P1 (full) | Human decision on disagreements | Queue by materiality; candidates side by side with page thumbnails, rank, raw and normalised values, difference vs tolerance, suggestion + reason, impact | Accept / Choose / Manual + document / Escalate; confirm materiality; rationale | conflicts endpoints | `TEST CONFLICT – injected for demonstration` banner when `is_test_injected`; "provisional" markers | Resolving without rationale; accepting an AI materiality without confirming; picking an ineligible source |
| 6 | Financial Analysis Dashboard | P0 (table) / P1 (charts) | Review the numbers | Period columns × metric rows; lower/upper price toggle; "n.m." with reason; provisional markers | Click a cell → lineage tree → page | calculations + lineage | `BLOCKED_INPUT`, `NOT_MEANINGFUL`, `NON_COMPARABLE_PERIOD` shown inline | Editing a calculated value |
| 7 | Policy Control Tower | **P0** | See compliance status and why | Header: policy version, approver, hash, current?, source match; overall headline + every FAIL listed; rows: rule, clause chip, threshold, actual per case, headroom bar, status pill, trace | Go to blocking input; record manual conclusion (MANUAL only); acknowledge breach (Checker) | policy endpoint | BLOCKED (grey hatched); FAIL (red) always visible; "Policy version not current" banner | Setting any status; editing thresholds |
| 8 | Proposed Application Amount panel | **P0** | Enter the amount for IC consideration | Current amount; lots and shares at each price case; history; policy consequences per version; countersign status | Enter / change amount with reason | proposed-amount endpoints | "Rules R5, R6, L1–L3 are BLOCKED until an amount is proposed"; pending countersign | Entry by non-Maker; "recommended" wording |
| 9 | Scenario Simulator | P1 | Explore hypotheticals | Permanent HYPOTHETICAL banner; inputs; headroom bars; "limit reached at"; formulas; stale badge | Run, save, attach (with confirmation) | scenarios endpoints | STALE; "this does not change the proposed amount" | Copy to PAA; any order/bid/apply control |
| 10 | IC Note & Working Generator | **P0** | Produce and check outputs | Section list with origin (Template/AI/Edited) and firewall status; rendered section with [E]/[C]/[AI] tags and citations; "numbers used" panel; artifact list with validation result | Draft section with AI; edit; link typed number to a fact; generate XLSX/DOCX | outputs + note sections | Amber typed numbers; `⟦unresolved⟧` markers; validation FAIL findings; DRAFT watermark | Exporting final while firewall fails; filling the recommendation box automatically |
| 11 | Maker-Checker Review | **P0** | Review and decide | Version summary: content hash, policy re-check result, open items (should be zero), countersign list (PAA, resolutions, overrides) with before/after, comments, diff vs previous version | Comment; countersign each item; return; approve | workflow + diff endpoints | "You edited this version – you cannot approve it"; hash changed since opened | Approving own edits; approving with pending countersigns or non-current policy |
| 12 | Audit & Version History | **P0** (table + verify) / P1 (diff UI) | Prove what happened | Version timeline; event table with filters; chain verify result; anchors matched | Filter; export CSV/XLSX; verify chain; open diff | audit endpoints | "Chain broken at seq ⟨n⟩"; anchor mismatches | Editing or deleting events |

**Visual conventions (from v2 §5):** status colours only for statuses; BLOCKED is grey-hatched (unknown), FAIL red; content tags [E] blue, [C] teal, [AI] purple italic; numbers right-aligned in tabular figures; every number clickable to its lineage.

---

## 12. MVP scope and acceptance criteria

### 12.1 Priorities

| P0 — must work in the hackathon | P1 — if time permits | P2 — future |
|---|---|---|
| Document ingestion | Full conflict centre (all ~20 reconciled fields) | Additional IPO types (FPO, REIT/InvIT) |
| Extraction of a selected set of mandatory facts | Complete ratio set (§5.8 full) | Exposure system integrations (live CME) |
| Page-level evidence traceability | Scenario simulator | Post-listing monitoring (R7 daily) |
| Fact verification | External anchor log (object lock) | NCD/bond appraisal reuse |
| ≥ 1 working conflict-resolution flow | Polished dashboards, charts | SSO, DMS, deployment options |
| Deterministic calculation engine | Broader Mainboard/SME templates | Third-party timestamping |
| Seven policy checks (to the extent inputs exist) + limits | Two-level approval UI | FX and multi-currency |
| Proposed Application Amount | Hindi OCR for Jansatta | Learning tolerances from data |
| Number firewall | Version diff UI | |
| Basic Excel and Word generation | | |
| Maker-checker approval | | |
| Audit history (with chain verify) | | |

### 12.2 P0 definitions of done

Status of every row today: **not implemented**. A P0 item counts as done only when its tests pass on the demo machine.

| P0 item | Definition of done | Test cases | Expected output | Failure behaviour |
|---|---|---|---|---|
| **Ingestion** | Upload stores file, hash, metadata; pages rendered; OCR on scanned pages; job status visible | T1 upload RHP; T2 upload same file again; T3 upload snapshot without `retrieved_at`; T4 upload scanned ad | T1 201 + pages; T2 409 with existing id; T3 422; T4 `is_scanned`, `ocr_used` pages with confidence | Rejects with a clear code; nothing partial stored |
| **Extraction (selected fields)** | A fixed list of ⟨20–30⟩ mandatory fields (issue terms, capital structure, 3-year restated P&L and balance sheet lines, anchor totals, rating) extracted to `EXTRACTED` or `MISSING` | T5 run on RHP; T6 compare with golden fact key; T7 field absent from documents | T5 every field has a version; T6 accuracy **measured** and reported; T7 `MISSING` + exception, no value | LLM failure → `MISSING`, never a guess |
| **Traceability** | Every eligible fact has a primary citation with page, bboxes and excerpt; viewer highlights it | T8 click 10 random facts; T9 a fact whose string appears in two columns | T8 correct page and highlight each time; T9 cell binding picks the right column or marks `WEAK` | Fact without citation can't be verified (422) |
| **Verification** | Maker can verify, correct (with reason/document), reject; each creates a new version | T10 verify; T11 override with short reason; T12 verify a WEAK citation without confirmation | T10 `VERIFIED` + audit event; T11 422; T12 422 | Old versions untouched (DB trigger test: UPDATE fails) |
| **Conflict flow (≥ 1)** | One field with two candidates is detected, classified, resolved with rationale, and recalculation follows | T13 two equal-after-scaling values; T14 two different values affecting R2; T15 resolve without rationale | T13 `AUTO_LINKED`; T14 Material (impact), R2 BLOCKED → status after resolution; T15 422 | Field stays `CONFLICTED`; dependent checks BLOCKED |
| **Calculation engine** | Registry of ⟨15⟩ P0 calcs with guards and lineage | T16 golden cases; T17 synthetic edge cases; T18 change a fact → only dependents recalc | T16 100% within tolerance; T17 statuses as specified; T18 run summary lists the dependents | Non-`OK` status with NULL value, never a wrong number |
| **Policy checks** | R1–R7 + L1–L3 evaluated with statuses, clauses (placeholders until extract read), traces | T19 all inputs verified; T20 one input conflicted; T21 PAT ≤ 0 in one verified year while another is blocked; T22 policy extract hash differs; T23 try to set PASS via API | T19 statuses; T20 BLOCKED with reason; T21 R3 **FAIL**; T22 all BLOCKED; T23 404/405 (no such endpoint) | Never PASS on uncertain input |
| **PAA** | Maker sets amount; versioned; triggers run; countersign required | T24 no amount; T25 set amount; T26 change amount; T27 non-Maker sets it | T24 R5/R6/L* BLOCKED; T25 run with new statuses; T26 new version, old kept; T27 403 | Rejects invalid amounts (422) |
| **Number firewall** | AI drafts contain no numbers; human numbers flagged; artifacts validated | T28 AI returns "24.6%"; T29 analyst types a number and keeps it; T30 inject a constant into a calc sheet | T28 rejected, regenerated; T29 CRITICAL exception, Submit blocked; T30 validation FAIL | Export blocked; watermarked diagnostic only |
| **Excel + Word** | Working with Inputs/Calcs/Policy/Exceptions/Sources/Audit tabs; Note with all template sections; N/A sections labelled | T31 generate both; T32 Excel recalculation vs engine; T33 a missing field | T31 files open in Excel/Word; T32 100% match; T33 "Not available – reason" | Artifact `FAIL`, not issued as final |
| **Maker-checker** | Submit gate; return; new version; countersign; approve; editor can't approve | T34 submit with open CRITICAL; T35 return → v2; T36 Checker who edited tries to approve; T37 approve with stale hash; T38 policy version changed before approve | T34 409 list; T35 v2 DRAFT; T36 403; T37 409; T38 409 `POLICY_NOT_CURRENT` | State unchanged on failure |
| **Audit** | Every action evented; export; chain verify; head hash in approvals and files | T39 export CSV columns; T40 verify chain; T41 tamper a row in DB (as superuser) then verify | T39 brief's columns; T40 ok; T41 `first_break_seq` reported | Verification failure blocks final document generation |

---

## 13. Hackathon implementation plan

**Assumption:** 4 people, 6 working days, plus a half-day buffer. Adjust the calendar if the real window differs; keep the order.

| Person | Workstream | Owns modules |
|---|---|---|
| **A** — backend lead | Ledger, workflow, audit | `facts`, `reconcile`, `workflow`, `audit`, DB schema |
| **B** — finance/calcs | Calc engine, policy rules, golden key, field dictionary | `calc`, `policy`, `tests/golden` (writes rules; **does not** prepare golden cases for own calcs — C does) |
| **C** — document/AI | Pipeline, OCR, extraction, narrative, firewall; **prepares the golden key for B's calcs** | `pipeline`, `narrative`, `firewall` |
| **D** — frontend + outputs | UI screens, Excel/Word templates | `web/`, `outputs` |

### 13.1 Build order: the "spine first" principle

The end-to-end demo must work **even if OCR and LLM extraction are unreliable**. So the first thing built is the path from a *verified fact* to an *approved document*, using a hand-prepared fact set. Extraction is then plugged into the front of a spine that already works.

```
Day 1–2: spine with fallback facts   [facts → calc → policy → outputs → approval → audit]
Day 3–4: real ingestion + extraction plugged in front; conflicts
Day 5:   firewall hardening, UI polish, golden runs
Day 6:   demo rehearsal, freeze
```

### 13.2 Day by day

| Day | A (backend) | B (finance) | C (docs/AI) | D (UI/outputs) | Integration point / checkpoint |
|---|---|---|---|---|---|
| **0 (half day)** | Repo, Docker Compose (Postgres, API, worker), migrations from §2 | Field dictionary for ⟨20–30⟩ P0 fields; read policy extract → rule pack draft; list §16 questions | Read all source documents; mark pages for each P0 field; start the **fallback fact file** | Wireframes for P0 screens; templates from the sample Working and IC Note | All docs available; every ⟨placeholder⟩ in §5/§6 has a target page |
| **1** | `document`, `extracted_fact`, `fact_version`, `source_citation`, immutability triggers, `eligible_value`, audit chain | Calc registry + Decimal engine + guards; synthetic tests | Fallback loader: YAML facts → `MANUAL` fact versions + citations (page, bbox drawn by hand). Start golden fact key | Workspace + Fact Review grid (read-only) + PDF viewer with bbox overlay | **CP1:** load fallback facts, see them in the grid, click → page highlight |
| **2** | `evaluation_run`, recalculation, PAA endpoint, exception table | Policy engine R1–R7 + L1–L3 with status logic (§6.2); golden calc cases from C | Golden calc cases for B's calcs (hand-computed); PyMuPDF parse + page render | Verify/correct actions; Policy Control Tower; PAA panel; basic Excel (Inputs + formulas) | **CP2 (spine):** fallback facts → calcs → policy → Excel with formulas. Golden calc tests green |
| **3** | Conflicts + resolutions + impact test; workflow (submit/return/approve, gates) | Excel cross-check (LibreOffice recalculation); remaining P0 calcs | Section locator; table extraction on restated statements with cell binding; validator | Conflict screen (one flow); Word template with content controls | **CP3:** real extraction for ≥ the restated P&L fields lands as `EXTRACTED`, verified in UI |
| **4** | Countersign, editors rule, content hash, policy re-check; audit export + verify | Anchor calcs; policy traces; review C's extraction vs golden key | LLM extraction for remaining fields (strict JSON); OCR for ads + policy extract; narrative drafting with fact sheet | Maker-Checker review screen; Audit screen; IC Note generator with tags | **CP4:** full flow on real data with one conflict, return, v2, approve |
| **5** | Hardening: error codes, idempotency, confidentiality filter | Run golden suite; fix; numerical acceptance report (measured) | Firewall on AI, human edits and artifacts (§4.7); measure extraction accuracy | Polish; evidence highlight colours; DRAFT watermarks; Dashboard list | **CP5:** all §12 P0 tests run; results recorded honestly (pass/fail list) |
| **6** | Freeze; seed demo database; backup dump | Prepare numbers slide (measured only) | Record backup video of demo | Rehearse demo ×5; screenshot set | **CP6:** two clean timed rehearsals under 3:00 |

### 13.3 Dependencies and parallel work

- **Critical path:** schema (A, day 1) → `eligible_value` (A, day 1) → calc + policy (B, day 2) → outputs (D, day 2–3) → workflow (A, day 3–4).
- **Fully parallel from day 1:** C's fallback fact file and golden keys; D's viewer; B's synthetic tests.
- **Interfaces agreed on day 0** (written as pydantic models): `FactCandidate`, `EligibleValue`, `CalcResult`, `CheckResult`, `OutputManifestEntry`. Everyone codes against these.

### 13.4 Demo fallback [FALLBACK]

- `fixtures/tonbo/verified_facts.yaml`: every P0 field with value as printed, scale, period, basis, document, page, bbox (drawn by hand in the viewer), excerpt, and the name of the person who checked it.
- Loaded with `extractor = MANUAL`, `actor_system = 'demo-fallback-loader'`.
- **Labelled in the UI:** a chip "Demo fallback – manually prepared" on every such fact, and a line on the Workspace: "⟨n⟩ facts loaded from prepared dataset; ⟨m⟩ extracted by pipeline".
- In the deck and the demo script, say plainly which facts were extracted live and which came from the fallback. This is a **demo fallback, not a production capability**.
- If OCR of the ads fails, the price band facts come from the fallback; the scanned page is still shown in the viewer.

### 13.5 Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Table extraction on restated statements is unreliable | High | Hand-tuned on the specific pages; fallback facts; cell-binding marks WEAK rather than wrong |
| LLM unavailable or slow at demo time | Medium | Pre-extracted cache keyed by `(doc hash, page, prompt hash)`; demo runs offline from cache |
| LibreOffice recalculation fails on demo laptop | Medium | `formulas` package fallback; pre-generated artifacts |
| Policy extract wording doesn't support our rule interpretations | Medium | Rules marked MANUAL_REVIEW with the question listed (§16) — this is acceptable and honest |
| No real conflict exists in the documents | Medium | Clearly labelled injected test conflict (`is_test_injected = true`, banner) |
| Scope creep (scenario, charts) | High | P1 only after CP4 passes |
| One person holds all domain knowledge | Medium | B writes the field dictionary and rule notes in the repo on day 0–1 |

### 13.6 Deliverables

Running app (Docker Compose); seeded Tonbo appraisal; generated Working (.xlsx) and IC Note (.docx/.pdf) for the approved version; exception report; audit export; golden test report (measured); §12 test results (pass/fail list); backup video; deck.

---

## 14. Three-minute demo

### 14.1 The journey

**One fact, end to end:** restated consolidated **PAT for FY⟨n⟩** (or another P0 fact chosen once the RHP is read). It's used in R3, P/E and margins, so it touches every layer.

The conflict shown is on a **different** field (an issue-term field where sources genuinely disagree, or an injected test conflict), because a real RHP-internal conflict on PAT is unlikely.

### 14.2 Pre-staged state (said out loud at the start)

"Documents were uploaded before the demo; extraction of the 554-page RHP takes ⟨measured⟩ minutes. I'll upload one small document live." The appraisal is at: facts extracted, not yet verified; one conflict open; no PAA.

### 14.3 Script

| Time | # | Screen | Action | Expected result | Evidence the judge sees |
|---|---|---|---|---|---|
| 0:00 | — | Workspace | Title line: "Every number, attested." | Readiness panel with open counts | Stage tracker: unverified ⟨n⟩, conflicts 1, rules blocked ⟨k⟩ |
| 0:10 | 1 | Documents | Drag the anchor letter (small) | Hash computed; pipeline bar to DONE | `sha256`, ingested time, page count; "duplicate" if dragged twice (optional) |
| 0:25 | 2 | Fact Review | Filter Financials; select PAT FY⟨n⟩ | Row shows `EXTRACTED`, value as printed, ₹ million → normalised, FY⟨n⟩, consolidated | Citation chip `RHP p.⟨p⟩ · STRONG` |
| 0:35 | 3 | Evidence Viewer | Click chip | Page opens; three highlights: value, row label "Profit for the year", column "FY⟨n⟩"; statement title visible | The page itself, not a screenshot |
| 0:50 | 4 | Fact Review | Press V | `VERIFIED`; run summary "3 calcs, R3 updated" | Toast with run summary |
| 1:00 | 5 | Conflict Centre | Open C-⟨n⟩ | Two candidates side by side, materiality reason, impact list | Page thumbnails of both sources; "TEST CONFLICT" banner **if** injected |
| 1:15 | 5 | Conflict Centre | Choose, type rationale, confirm materiality | Resolved; countersign pending | `PENDING` badge |
| 1:25 | 6 | Financial Analysis | Click P/E (upper) | Lineage tree: MCAP ÷ PAT → shares, price, PAT → pages | The tree ends at the PAT page from step 3 |
| 1:40 | 7 | Policy Control Tower | Show header | Headline BLOCKED (R5/R6/limits: "proposal missing"); R3 PASS/FAIL per data; R7 N/A (monitoring) | Every FAIL listed separately; clause chips |
| 1:50 | 8 | PAA panel | Enter amount + reason | New run; R5/R6/L* change from BLOCKED to their real statuses | Run summary "R5 BLOCKED → ⟨status⟩" |
| 2:05 | 9 | Generator | Generate Excel and Word | Both `PASS`, DRAFT watermark | Excel: click a P/E cell → it's a formula; Inputs row shows source page |
| 2:20 | 10 | Generator | In the note, type "24.6%" into a sentence | Amber highlight; choose "Keep as unsourced" → Submit disabled | CRITICAL exception appears; then "Link to fact" fixes it |
| 2:30 | 11 | Review (as Rohan) | Return with comment on one fact | v1 RETURNED, v2 DRAFT | Version badge changes |
| 2:38 | 12 | Fact Review (as Asha) | Correct value with document + reason; submit v2 | v2 SUBMITTED | New fact version; old kept |
| 2:46 | 13 | Review (as Meera, or Rohan if he didn't edit) | Countersign items; approve | APPROVED | "Policy current ✓", "content hash ✓" |
| 2:54 | 14 | Audit | Verify chain; open final Word footer | `ok: true`; same hash in approval record and footer | Hash shown twice, matching |

### 14.4 What to drop if time is tight (in this order)

Step 1 (live upload) → step 10 (firewall, show on a slide instead) → step 6 (lineage, mention only). Never drop steps 3, 5, 7, 13, 14: they carry traceability, conflict handling, policy and accountability.

### 14.5 Validation checklist (run before each rehearsal)

- [ ] Database restored from the demo seed; `audit/verify` returns ok.
- [ ] PAT FY⟨n⟩ is `EXTRACTED` (not verified) and its page renders.
- [ ] Conflict C-⟨n⟩ open; `is_test_injected` flag matches what will be said.
- [ ] PAA empty; R5/R6/L* BLOCKED.
- [ ] Policy version current; extract hash matches.
- [ ] Three users logged in in three browser profiles (Asha, Rohan, Meera).
- [ ] LibreOffice works, or pre-generated artifacts are ready.
- [ ] LLM cache warm; network not needed.
- [ ] Backup video on the desktop.
- [ ] Facts from the fallback file show their chip; the script says which ones.

---

## 15. Skeptical bank review

Severity: 🔴 high · 🟠 medium · 🟡 low.

### 15.1 Remaining contradictions

| # | Sev. | Issue | Consequence | Fix |
|---|---|---|---|---|
| X1 | 🟠 | §1.8 B3 said only VERIFIED/RESOLVED are eligible; §2.8 adds OVERRIDDEN | Readers may implement different sets | §2.8 wins; B3 amended there. Single constant `ELIGIBLE_STATUSES` |
| X2 | 🟠 | v2 spec still says Immaterial conflicts are "recorded, not blocking" and auto-resolved | Inconsistent with §8.3 (human must confirm) | Update v2 spec or mark it superseded by this blueprint |
| X3 | 🟡 | v2 §6.3 lists `excel_crosscheck` on calc results | Conflicts with immutability | Removed in §2.4; comparison lives on the artifact (§5.11) |
| X4 | 🟠 | R5 assumes full allotment; scenario uses assumed subscription | Two different holding figures may confuse the IC | Policy uses full allotment (conservative) and says so in the trace; scenario labels its assumption |

### 15.2 Controls described but not fully enforceable

| # | Sev. | Issue | Consequence | Fix |
|---|---|---|---|---|
| E1 | 🔴 | A DBA can disable triggers and rewrite history | Immutability is not absolute | Anchors outside DB (§9.4); P1 object-lock log; in production, separate DB roles and DBA access logging |
| E2 | 🟠 | "Maker uploads the right policy extract" is trusted | A wrong extract with a matching (wrong) rule pack | The policy extract is uploaded once by Compliance into a policy library, not per appraisal; appraisals reference it |
| E3 | 🟠 | Human could link a typed number to a *different* fact with a similar value | Firewall satisfied, meaning wrong | Editor shows the linked fact's label, period and basis next to the sentence; Checker sees "numbers used" list |
| E4 | 🟠 | Statutory template text is "approved" only by hash | Who approved the template? | Template versions get the same author ≠ approver rule as policy versions ([P1] table `template_version`) |
| E5 | 🟡 | Quantitative-claim detection is heuristic | Some qualitative claims slip through | Labelled heuristic; Checker review is the control |

### 15.3 Data-model gaps

| # | Sev. | Gap | Fix |
|---|---|---|---|
| G1 | 🟠 | No `table_region` table though citations reference `table_id` and scale is a table property | Add `table_region(id, document_id, page_from, page_to, title, basis, scale, continued_from_id, bbox)` — P0, needed for L3 |
| G2 | 🟠 | Investor-level anchor data (name, category, fund house, shares) has no home except as many facts | Add `anchor_allocation(id, appraisal_id, document_id, investor_name, fund_house, category, shares, amount, citation_id, status)` — P1; MVP stores totals only |
| G3 | 🟡 | `appraisal.policy_version_id` is mutable (to allow switching) | Make switching an audited event with re-evaluation; store history in `audit_event` |
| G4 | 🟡 | Policy extract library (E2) not modelled | `policy_version.source_document_sha256` already exists; add `policy_source_document` table when E2 is built |
| G5 | 🟡 | Template versions not modelled | `template_version` (P1, see E4) |

### 15.4 Security and confidentiality

| # | Sev. | Risk | Fix |
|---|---|---|---|
| S1 | 🔴 | Internal policy and CME data sent to an external LLM | `narrative` and `pipeline` refuse to send pages from `INTERNAL`/`RESTRICTED` documents to the LLM (check in the LLM adapter; test). Policy extract and CME are processed with OCR + rules only |
| S2 | 🟠 | Viewer role sees CME exposure figures in exports | Exports are rendered per user clearance; RESTRICTED values masked ("restricted") and the mask recorded in the manifest |
| S3 | 🟠 | Prompt injection via text in public documents ("ignore previous instructions") | LLM output is only a proposal validated against the page; it can't call tools or write; schema-constrained JSON |
| S4 | 🟡 | Download links leak | Short-lived signed URLs; each download is an audit event |
| S5 | 🟡 | Rating rationale licensing | Store and cite; don't reproduce text in the note; mark the document `INTERNAL` if licence requires |

### 15.5 Audit weaknesses

| # | Sev. | Weakness | Fix |
|---|---|---|---|
| U1 | 🟠 | Clock skew or manual timestamps | Use DB `clock_timestamp()` only; never client time |
| U2 | 🟠 | Events written but the business change rolled back (or vice versa) | Same transaction (§9.3); test that a failed insert leaves no event |
| U3 | 🟡 | Audit volume makes export unreadable | Filters and "material events only" view (overrides, resolutions, approvals, waivers) |

### 15.6 Calculation risks

| # | Sev. | Risk | Fix |
|---|---|---|---|
| K1 | 🔴 | Definitions (EBITDA, ROCE, free float, P/B) differ from what AU's sample Working uses | Match the sample Working's definitions first; list differences in §16; label each metric's definition in the output |
| K2 | 🟠 | Fresh-issue share rounding differs from RHP | Compare with disclosed post-issue shares; conflict shows the gap |
| K3 | 🟠 | Golden key prepared under time pressure contains errors | Two-person review; synthetic cases; prefer fewer, well-checked cases |
| K4 | 🟡 | Leap-year days in working-capital metrics | Days in period computed from dates, not fixed 365 (documented) |

### 15.7 Policy interpretation risks

| # | Sev. | Risk | Fix |
|---|---|---|---|
| P1 | 🔴 | R6 "₹50 cr industry/group allotment concentration" — aggregate vs per-allotment | Encode the interpretation explicitly; confirm with Compliance (§16); trace states it |
| P2 | 🟠 | R1 unrated issuer; which instrument rating counts; whether Positive outlook qualifies | MANUAL_REVIEW until confirmed |
| P3 | 🟠 | R3 "preceding three years" — which PAT line, which years if RHP has a stub | FY only, profit for the year, latest three full FYs — confirm |
| P4 | 🟠 | R4 free-float definition | Confirm; MANUAL_REVIEW if policy differs from "1 − promoter group" |
| P5 | 🟡 | R7 is monitoring, not entry — judges might expect a check | Show trigger price and explain the timing |

### 15.8 Demo credibility risks

| # | Sev. | Risk | Fix |
|---|---|---|---|
| D1 | 🔴 | Judges assume all facts were extracted live when many came from the fallback | Chips in the UI; say it in the script and the deck |
| D2 | 🟠 | Injected conflict looks staged | Banner + `is_test_injected` flag; explain why (none found / or show a real one) |
| D3 | 🟠 | Accuracy numbers on a slide without a method | Show the golden key size, who prepared and reviewed it, and the measured result only |
| D4 | 🟡 | 14 steps in 3 minutes is fragile | §14.4 drop order; two clean rehearsals required |

### 15.9 Too ambitious for the hackathon

External anchor log with object lock (P1); full conflict centre across ~20 fields (P1); investor-level anchor analysis with fund-house grouping (P1); two-level approval UI (P1 — schema supports it); Hindi OCR (P1); scenario simulator (P1); peer valuation refresh (P2). The design keeps their hooks in the schema so nothing has to be redesigned later.

---

## 16. Open decisions and assumptions requiring human confirmation

| # | Decision / assumption | Needed from | Default used until confirmed |
|---|---|---|---|
| 1 | Exact clause numbers and wording for R1–R7 and limits | Policy extract (Compliance) | `⟨clause⟩` placeholders; rules marked unconfirmed |
| 2 | R6: aggregate (existing + proposed ≤ ₹50 cr) vs per-allotment | Compliance | Aggregate (more conservative) |
| 3 | R1: unrated issuer treatment; instrument type; Positive outlook acceptable? | Compliance | MANUAL_REVIEW |
| 4 | R3: PAT line and treatment of stub periods | Compliance / DCM | Restated consolidated profit for the year; three latest full FYs |
| 5 | R4: free-float definition | Compliance | `1 − promoter & promoter group post-issue %` |
| 6 | Issuer, annual and overall CME limits: values and definitions | Policy extract + CME summary | `⟨from policy⟩` placeholders |
| 7 | Freshness windows for rating, CME and snapshots | Compliance / DCM | Rating: ⟨n⟩ months; CME: as-of within ⟨n⟩ days of IC date; snapshots: 24 h |
| 8 | Metric definitions (EBITDA, ROCE, ROE basis, PAT margin denominator, EV treatment of fresh proceeds, P/B) | Sample IPO Working | Match the sample Working once read |
| 9 | Fresh-issue share rounding method | RHP | `floor` |
| 10 | Whether two-level approval is required | DCM head | One level |
| 11 | Which LLM provider is permitted, and which documents may be sent | Read Me / bank IT | Public documents only |
| 12 | Whether live scraping is authorised | Read Me | No; timestamped snapshots only |
| 13 | Rating rationale licence terms | Read Me | Cite only; no reproduction |
| 14 | Team size and number of days | Team | 4 people, 6 days |
| 15 | Whether a real cross-source conflict exists in the Tonbo pack | Reading the documents | Injected, clearly labelled test conflict |
| 16 | The demo fact (PAT FY⟨n⟩ or another) | Reading the RHP | PAT, latest FY |
| 17 | Bank's existing holding in the issuer | Internal data | Human records "no existing holding" or the figure; otherwise R5 BLOCKED |

**Still not available:** the Tonbo RHP, anchor letter, NSE files, price band ads, rating rationale, Investment Policy extract, CME summary, sample Working, sample IC Note and Read Me. Every `⟨…⟩` in this document stays a placeholder until those are read.
