import { useState } from "react";
import { api } from "../api.js";
import { Icon, Pill, when } from "../components/ui.jsx";

const FILES = [["IC_Note.docx", "IC Note (Word)"], ["IPO_Working.xlsx", "IPO Working (Excel)"], ["Exception_Report.xlsx", "Exception and audit report (Excel)"]];

export function Review({ base, data, user, post, busy }) {
  const { review, state } = data;
  const [text, setText] = useState("");
  const [remarks, setRemarks] = useState({});
  const maker = user.role === "MAKER", checker = user.role === "CHECKER";
  const conflicted = review.editors.includes(user.name);
  const blockers = data.exceptions.filter((e) => e.blocks);
  const waiting = review.to_sign.filter((i) => !i.signed_by).length;
  const send = async (path, extra) => { if (await post(path, { text, ...extra })) setText(""); };
  const older = data.files.filter((f) => f.version_no !== data.version_no || state !== "APPROVED");
  return <div className="split">
    <section className="card">
      <p className="big">Version {data.version_no} <Pill s={state} /></p>
      {state === "DRAFT" && (blockers.length ? <p className="error">{blockers.length} items must be settled before submission. See Open items.</p>
        : <p className="ok">Nothing is stopping submission.</p>)}
      {review.changed && <p className="error" role="alert">The policy or content changed after submission. Return this version so it can be re-checked.</p>}
      {state === "SUBMITTED" && <>
        <h2>For the checker to confirm ({waiting} left)</h2>
        {review.to_sign.map((i) => <div className="item" key={i.subject}><div>{i.text}
          {i.signed_by && <small className="ok">Confirmed by {i.signed_by}{i.remark && `: ${i.remark}`}</small>}</div>
          {!i.signed_by && checker && !conflicted && <div className="row">
            <input aria-label={i.needs_remark ? "Conclusion" : "Remark"} placeholder={i.needs_remark ? "Your conclusion (required)" : "Remark (optional)"} value={remarks[i.subject] ?? ""}
              onChange={(e) => setRemarks({ ...remarks, [i.subject]: e.target.value })} />
            <button disabled={busy || (i.needs_remark && (remarks[i.subject] ?? "").trim().length < 10)}
              onClick={() => post("/confirm", { subject: i.subject, text: remarks[i.subject] ?? "" })}>Confirm</button></div>}
        </div>)}</>}
      <h2>Files</h2>
      <div className="files">{FILES.map(([name, label]) => <a className="button" key={name} href={`/api${base}/files/${name}`}><Icon n="download" />{label}</a>)}</div>
      <p className="muted">{state === "APPROVED" ? "These are the approved files, stored at approval." : "Marked as draft until a checker approves this version."}{state !== "APPROVED" && data.templates.NOTE && ` The note uses the bank's template ${data.templates.NOTE}.`}{state !== "APPROVED" && data.templates.WORKING && ` The working uses the bank's template ${data.templates.WORKING}.`}</p>
      {older.length > 0 && <details><summary>Earlier approved files</summary><div className="row">{older.map((f) =>
        <a className="button" key={`${f.version_no}${f.name}`} href={`/api${base}/files/${f.name}?version=${f.version_no}`}>v{f.version_no} {f.name}</a>)}</div></details>}
      <Compare base={base} />
      <h2>History</h2>
      {review.decisions.length === 0 && <p className="muted">Not submitted yet.</p>}
      <table><tbody>{review.decisions.toReversed().map((d, i) => <tr key={i}><td><Pill s={d.action} /></td><td>Version {d.version_no}<small>{d.comment}</small></td>
        <td>{d.actor}</td><td>{when(d.created_at)}</td></tr>)}</tbody></table>
      <h2>Comments</h2>
      {review.comments.length === 0 && <p className="muted">None.</p>}
      {review.comments.map((c) => <div className="item" key={c.id}><div>{c.body}<small>{c.actor}, version {c.version_no}, {when(c.created_at)}.{" "}
        {c.resolved_by ? `Settled by ${c.resolved_by}` : "Open"}</small></div>
        {!c.resolved_by && maker && state === "DRAFT" && <button disabled={busy} onClick={() => post(`/comments/${c.id}/settle`, {})}>Mark settled</button>}</div>)}
    </section>
    <aside>
      {maker && state === "DRAFT" && <><h2>Submit for review</h2>
        <label>Message to the checker<textarea rows="3" value={text} onChange={(e) => setText(e.target.value)} /></label>
        <button className="primary" disabled={busy || blockers.length > 0} onClick={() => send("/submit")}>Submit version {data.version_no}</button></>}
      {checker && <><h2>Checker</h2>
        {conflicted && <p className="error">You edited this appraisal, so someone else must approve it.</p>}
        <label>Comment<textarea rows="3" value={text} onChange={(e) => setText(e.target.value)} /></label>
        <div className="stack">
          {state === "SUBMITTED" && <>
            <button className="primary" disabled={busy || waiting > 0 || conflicted || review.changed} onClick={() => send("/approve", { content_hash: review.content_hash })}>Approve version {data.version_no}</button>
            <button disabled={busy || text.trim().length < 10} onClick={() => send("/return")}>Return for changes</button></>}
          {state === "APPROVED" && <button disabled={busy || text.trim().length < 10} onClick={() => send("/reopen")}>Reopen as a new version</button>}
          <button disabled={busy || !text.trim()} onClick={() => send("/comments")}>Add comment</button>
        </div>
        {state !== "DRAFT" && <p className="muted">Returning or reopening needs a comment of at least 10 characters.</p>}</>}
      {!(maker && state === "DRAFT") && !checker && <p className="muted">{state === "SUBMITTED" ? "Waiting for the checker."
        : state === "APPROVED" ? "Approved. A checker can reopen it." : "The maker submits this when it is ready."}</p>}
    </aside>
  </div>;
}

const STATUS = { MATCH: ["ok", "Matches"], DIFFERS: ["error", "Differs"], ONE_SIDE: ["muted", "Only on one side"] };

/** Attestra's figures next to a working the bank has already validated. The file is read and not kept. */
function Compare({ base }) {
  const [out, setOut] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pick = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true); setError("");
    try { setOut(await api(`${base}/compare?filename=${encodeURIComponent(file.name)}`, file)); }
    catch (x) { setError(x.message); } finally { setBusy(false); }
  };
  return <>
    <h2>Compare with a validated working</h2>
    <p className="muted">Upload the bank's own validated Excel working. Each figure is shown next to Attestra's for you to review. Nothing is changed, and the file is not kept.</p>
    <label className="button"><Icon n="upload" /> {busy ? "Reading" : "Choose a working (.xlsx)"}<input type="file" accept=".xlsx" hidden disabled={busy} onChange={pick} /></label>
    {error && <p className="error" role="alert">{error}</p>}
    {out && <>
      <p>{out.filename}: {out.summary.MATCH} match, {out.summary.DIFFERS} differ, {out.summary.ONE_SIDE} only on one side.</p>
      <table><thead><tr><th>Item</th><th className="num">Bank's working</th><th className="num">Attestra</th><th className="num">Difference</th><th>Result</th></tr></thead>
        <tbody>{out.rows.map((r) => <tr key={r.item}><td>{r.item}{r.where && <small>{r.label}, {r.where}</small>}</td>
          <td className="num">{r.bank}</td><td className="num">{r.attestra}</td><td className="num">{r.difference}</td>
          <td className={STATUS[r.status][0]}>{STATUS[r.status][1]}</td></tr>)}</tbody></table></>}
  </>;
}
