# Demo: from the documents to the final note

How to run any Indian IPO through Attestra by hand. You need a maker account and a checker account. An investment policy must already be approved (see step 0).

**What the app does by itself:** reads the documents, approves the values it can prove, calculates the ratios, tests the policy, and fills the Word note and Excel working.
**What a person does:** uploads the files, checks the values left in amber, enters the bank's own figures, writes the judgement, submits, and approves.

## 0. Once, before the first demo

| Who | What |
|---|---|
| Admin | **People**: create the users, or **Add test accounts** (maker, checker, compliance1, compliance2, viewer) |
| compliance1 | **Policy rules**: enter the bank's rules and choose **Save for approval** |
| compliance2 | **Policy rules**: choose **Approve** |

## 1. Download the documents

| Document | Where to get it | Type to choose in the app | Needed? |
|---|---|---|---|
| Red Herring Prospectus (RHP), PDF | SEBI website under Filings, Public Issues. Also on the NSE, BSE and lead manager websites | **RHP** | Yes |
| Price band advertisement, PDF | Newspaper advertisement, or the company or lead manager website | **Price band advertisement** | Yes, for the price and lot size |
| Anchor allocation letter, PDF | NSE or BSE, usually the evening before the issue opens | **Anchor letter** | For the anchor section |
| Subscription page, saved as PDF | NSE website, the page of the issue | **NSE data** | For the subscription figure |
| Rating rationale, PDF | Website of the rating agency (CRISIL, ICRA, CARE and others) | **Rating rationale** | If the company is rated |
| Exposure summary, PDF | The bank's own risk or treasury team | **Exposure summary** | Yes, for the limits |

To save a web page as a PDF, press Ctrl+P and choose **Save as PDF**.

## 2. Create the appraisal (maker)

1. Sign in as the maker.
2. Under **New appraisal**, type the company name exactly as on the cover of the prospectus.
3. Enter the **latest audited year**. For a year ending 31 March 2026, enter 2026. A wrong year leaves most financial figures empty.
4. Choose **Create**.

## 3. Upload and read (maker)

1. Open **Documents**. Pick the file, choose its **Type**, and choose **Upload**. Repeat for each file. NSE data and exposure summaries also ask when the data was taken.
2. Set **Confidentiality** to Confidential or Internal for anything that belongs to the bank. Such files are never sent to an AI service.
3. On the RHP, choose **Find facts in tables** and wait. It takes about half a minute, or longer for a very long prospectus. Then do the same for each of the other files.
4. Read the message: how many values were added, how many were approved automatically, and what was left out with the reason.

## 4. Check what is left (maker)

1. Open **Facts**. Green is settled, amber waits for you, grey is missing.
2. Choose **Check facts one by one**. Each value is shown beside its page. Choose **Verify**, or correct it and give a reason.
3. For a missing value, choose **Pick from a document**, click the number on the page, and save. If it does not apply, choose **Mark as not applicable** and say why.
4. Open **Business and risks** and look over the chosen strengths, strategies and risks.

These always need a person:

| Item | Where the answer comes from |
|---|---|
| Listed peers, when the app could not read the table | RHP, "Basis for Offer Price" |
| No defaults in the last years | The app suggests the RHP statement. Check the RBI defaulter list and the years too |
| No material legal cases | RHP, "Outstanding Litigation". The app names the page with the count of cases |
| Good track record | RHP, history and financial statements |
| Credit rating found only in the RHP | The rating agency's website |

## 5. Enter the bank's figures (maker)

In **Facts**, fill the sections Exposure and Proposal: net worth, capital, current equity investments, exposure to the company, its group and its industry, shares already held, the amount to apply for, and the subscription expected. These come from the bank's risk and treasury teams and are in no public document. Do not guess them.

## 6. Look at the result (maker)

1. **Financials**: three years of results and ratios.
2. **Policy checks**: each rule with pass, fail, conditional, needs a person or blocked.
3. **Scenario** (optional): try another price or amount. Nothing is saved.
4. **IC Note**: write the recommendation and the remaining text. Insert figures from the list instead of typing them.
5. **Open items**: work through it until nothing blocks submission.

## 7. Submit and approve

1. Maker: open **Review**, write a message, choose **Submit version**.
2. Sign out, and sign in as the checker. This must be a person who did not edit the appraisal.
3. Checker: open the appraisal, then **Review**. **Confirm** each judgement, with a remark where one is asked for.
4. Choose **Approve version**, or **Return for changes** with a comment.

## 8. Get the final files

In **Review**, under **Files**, download these one at a time:

- **IC Note (Word)**
- **IPO Working (Excel)**
- **Exception and audit report (Excel)**

Before approval they are marked as draft. After approval the stored copies no longer change.
When Word asks to update fields, choose Yes.

## If something goes wrong

| What you see | What to do |
|---|---|
| Most financial figures are empty | Check the latest audited year. Create a new appraisal with the right one |
| Most policy checks are blocked | A shared input is missing, often the listing segment or the price. Look in **Open items** |
| **Submit version** is grey | **Open items** lists what still blocks it |
| The checker cannot approve | Something is not confirmed yet, or this person edited the appraisal |
| A value looks wrong | Click it to see the page. Correct it with a reason. The app never overwrites your correction |
