# Attestra user guide

Attestra helps a bank's treasury team prepare an IPO investment proposal. It reads the offer documents, links every figure to the page it came from, calculates the ratios, tests the bank's investment policy, and produces two files:

- the **Investment Committee note** (Word), in the bank's layout
- the **IPO working** (Excel), with live formulas

To run an IPO yourself, follow the [demo steps](demo-steps.md).

People verify the figures, write the judgement, and approve. Attestra never makes the investment decision.

All screenshots use **Sample Optics Limited**, a fictional company with made-up numbers, and example policy rules that are not any bank's real rules.

## Who does what

A bank does not let one person prepare, check and approve an investment, so each step belongs to a role.

| Role | Who in the bank | What they do |
|---|---|---|
| **Maker** | Treasury analyst | Uploads documents, verifies figures, enters the bank's amounts, writes the note, submits |
| **Checker** | Head of the desk | Confirms each judgement, approves or returns the note. Cannot change figures, and cannot approve work they edited |
| **Compliance** | Compliance officers | Enter the investment policy rules and the bank's file layouts. A second officer must approve them |
| **Admin** | IT | Creates users and resets passwords |
| **Viewer** | Anyone who only reads | Opens approved notes, changes nothing |

## The flow

```
Compliance sets the rules  →  Maker uploads documents  →  Maker verifies figures  →  Attestra calculates and tests the policy
   →  Maker writes the note and submits  →  Checker confirms and approves  →  Final Word and Excel files are stored
```

---

## 1. Sign in

![Sign in](screens/01-sign-in.png)

Each person signs in with their own account. The first visit creates the administrator, who can add test accounts for a demo.

## 2. Appraisals (everyone)

![Appraisals](screens/02-appraisals.png)

The home page. Each card is one IPO, showing its state (draft, submitted, approved), how many figures are settled, and how many items are still open. Create a new appraisal on the right, or click **Create sample appraisal** for a ready-made demo.

## 3. Pages inside an appraisal (maker)

### Overview
![Overview](screens/03-maker-overview.png)

Progress at a glance and the next thing to do.

### Documents
![Documents](screens/04-maker-documents.png)

Upload the prospectus, anchor letter, NSE files and rating rationale. Each file is fingerprinted (SHA-256) so it cannot be swapped later. **Find facts in tables** reads the tables on this computer, without AI. With an AI key set, **Find facts with AI** can point to more figures; the value is always read from the page, never typed by the AI.

### Facts
![Facts](screens/05-maker-facts.png)

Every figure the note needs, by year. Green is verified, amber needs checking, grey is missing. Click a figure to see its page with the number highlighted, then **verify** it, or correct it with a reason. Every version is kept.

Attestra approves a figure by itself when it is matched to its place on a page and no other page or document shows a different value. The figure shows what confirmed it, such as another page, another document or figures that add up. **Automatic** lists all of them, and **Found once** lists those that nothing else confirms, which are the ones worth a look. You can still change any of them. A figure waits for you, with the reason shown, when it comes from a scan, was worked out by the app without confirmation, differs somewhere else, or is the bank's own data or judgement. If you change or reject a figure, Attestra never approves it for you. If a later document shows a different value, the automatic approval is withdrawn and the conflict goes to Open items.

### Business and risks
Find facts in tables also lists the business overview, the strengths, the strategies and every numbered risk it can read in the prospectus, each with its exact text and page. If nobody has chosen yet, Attestra makes a first choice by the same rules for every company: the first three risks, then the first risk on each common subject such as customers, suppliers, legal cases, cash flow and debt, up to eight. The maker can add, shorten or take out any item. The exact text cannot be edited, and a short version cannot contain a number that the exact text does not have. Text the reader missed can be added by clicking its first and last word on the page. Only verified items reach the IC Note, and the checker confirms the selection before approving.

### Financials
![Financials](screens/06-maker-financials.png)

Three years of results and the ratios Attestra calculates: EBITDA, margins, return on equity and capital, debt to equity, growth. The same formulas are written into the Excel working.

### Policy checks
![Policy checks](screens/07-maker-policy-checks.png)

Each rule of the investment policy with its result: pass, fail, conditional (depends on the final price or subscription), needs a person, or blocked (an input is missing). Each shows the clause, the threshold, the actual value and the room left. Nobody can set a result by hand.

### Open items
![Open items](screens/08-maker-open-items.png)

Everything that still stops submission: missing or unverified figures, conflicts between sources, unanswered questions, numbers typed into the note without a source.

### Scenario
![Scenario](screens/09-maker-scenario.png)

"What if": try another price, application amount or subscription and see the effect on the ratios and policy checks. Nothing saved is changed.

### IC Note
![IC Note](screens/10-maker-ic-note.png)

The Investment Committee note in the bank's layout: memo, executive summary, promoters and business, strengths, risks, anchor book, limits, proposal, policy guidelines with any deviation, regulatory limits, recommendation, sign-off, and an annexure with key financials and peers.

Blue numbers come from a document, green from a calculation, purple text is drafted by AI. Text can only contain figures inserted from the list, so every number keeps its source. A typed number stops submission.

### Review
![Review, maker](screens/11-maker-review.png)

Submit the version for review, download the files, and see the history and comments. **Compare with a validated working**: upload the bank's own checked Excel working to see each figure next to Attestra's (match, differs, or only on one side). The file is not kept.

### Audit trail
![Audit trail](screens/12-maker-audit-trail.png)

Every action with person, time, old and new value and reason. Each entry carries the fingerprint of the one before, so a hidden edit would break the chain.

## 4. Checker

![Review, checker](screens/13-checker-review.png)

The checker opens the submitted version, confirms each judgement the maker made (with a remark where needed), and then **approves** it or **returns** it with a comment. On approval the Word and Excel files are stored and do not change. Someone who edited the appraisal cannot approve it.

## 5. Compliance

### Policy rules
![Policy rules](screens/14-compliance-policy-rules.png)

The investment policy as rules: thresholds, clauses, and how each applies to SME issues. One compliance officer saves a new version and a second approves it. Each appraisal records which version it was tested against.

### Templates
![Templates](screens/15-compliance-templates.png)

Optional. Upload the bank's own Word and Excel layouts with references such as `{{FIN.PAT@LATEST}}`. A second officer previews and approves them. Without a template, Attestra uses its built-in layout, which follows the bank's sample.

## 6. Admin

![People](screens/16-admin-people.png)

Create users, give each a role, and reset passwords.

## The files at the end

| File | What is in it |
|---|---|
| **IC_Note.docx** | The note in the bank's layout. Every number carries a hidden tag naming its source, and the audit fingerprint is printed in the footer |
| **IPO_Working.xlsx** | IPO Summary and IPO working sheets as in the bank's sample, then inputs with page references, calculations as live formulas, policy checks, conflicts, documents and the audit trail |
| **Exception_Report.xlsx** | Everything still open or overridden, and the full audit trail |
