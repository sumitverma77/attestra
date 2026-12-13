import { useRef, useState } from "react";
import { api } from "./api.js";
import { Icon, Pill, spoken, when, words } from "./ui.jsx";

export function OpenItems({ data, post, openAt, show, editable, busy }) {
  const open = data.conflicts.filter((c) => c.open), settled = data.conflicts.filter((c) => !c.open);
  const items = data.exceptions.filter((e) => e.kind !== "CONFLICT");
  const group = (title, list) => list.length > 0 && <div className="card">
    <h2>{title} ({list.length})</h2>
    <table><thead><tr><th>Severity</th><th>Type</th><th>Detail</th></tr></thead>
      <tbody>{list.map((e, i) => {
        const [code, period] = e.subject.split(" ");
        const linked = data.facts.some((f) => f.code === code && f.period === period);
        return <tr key={i}><td><Pill s={e.severity} /></td><td className="cap">{words(e.kind)}</td>
          <td>{linked ? <button onClick={() => show(code, period)}>{e.detail}</button> : e.detail}</td></tr>;
      })}</tbody></table></div>;
  return <section>
    <h2>Sources that differ ({open.length})</h2>
    {open.length === 0 && <p className="card muted">None. To compare sources, open a fact and choose "Record another source".</p>}
    {open.map((c) => <Conflict key={`${c.id} ${c.fact_id}`} c={c} post={post} openAt={openAt} editable={editable} busy={busy} />)}
    {settled.length > 0 && <details><summary>Settled or equal ({settled.length})</summary>
      {settled.map((c) => <p key={c.id}><b>{c.label}{c.period !== "-" && `, ${spoken(c.period)}`}</b>: {c.resolution
        ? `using ${c.current.display}. Not used: ${c.resolution.not_used}. ${c.resolution.rationale} (${c.resolution.actor})`
        : `${c.other.source} gives the same value, ${c.other.display}.`}</p>)}</details>}
    {group("Must be settled before submission", items.filter((e) => e.blocks))}
    {group("For the reviewer to know", items.filter((e) => !e.blocks))}
  </section>;
}

function Conflict({ c, post, openAt, editable, busy }) {
  const [choice, setChoice] = useState(c.suggestion);
  const [rationale, setRationale] = useState("");
  const side = (key, title, v) => <label className={choice === key ? "option chosen" : "option"}>
    <span><input type="radio" name={c.id} checked={choice === key} disabled={!editable} onChange={() => setChoice(key)} /> {title}
      {c.suggestion === key && <b className="ok"> Suggested</b>}</span>
    <b className="big">{v.display}</b>
    <small>{v.source}, page {v.page}. {v.row_label}{v.column_header && `, ${v.column_header}`}</small>
    {v.document_id && <button type="button" onClick={() => openAt({ document_id: v.document_id, page: v.page })}>Show page</button>}
  </label>;
  return <form className="panel conflict" onSubmit={(e) => { e.preventDefault(); post(`/second-sources/${c.id}/resolve`, { choice, rationale, fact_id: c.fact_id }); }}>
    <h3>{c.label}{c.period !== "-" && `, ${spoken(c.period)}`} <Pill s={c.kind} /></h3>
    <p>{c.reason} {c.kind === "MATERIAL" ? "Everything that uses this fact is blocked until you decide." : "Work can continue, but a person must confirm it."}</p>
    {c.impact.length > 0 && <p className="error">{c.impact.map(words).join("; ")}</p>}
    <div className="sides">{side("KEEP_CURRENT", "Current value", c.current)}{side("USE_OTHER", "Other source", c.other)}</div>
    <p className="muted">{c.suggestion_reason}</p>
    {editable && <><label>Why this value is right<input value={rationale} onChange={(e) => setRationale(e.target.value)} required minLength="20" maxLength="2000" /></label>
      <button className="primary" disabled={busy || !choice}>Use the selected value</button></>}
  </form>;
}

export function Note({ data, post, editable, busy }) {
  return <section className="note">
    <p className="legend"><i className="E" />Extracted fact <i className="C" />System calculation <i className="AI" />AI-drafted text</p>
    {data.note.map((n) => <NoteSection key={`${n.id} ${n.version_no}`} n={n} data={data} post={post} editable={editable} busy={busy} />)}
  </section>;
}

function NoteSection({ n, data, post, editable, busy }) {
  const [body, setBody] = useState(null);
  const box = useRef(null);
  const refs = [{ ref: "{{COMPANY}}", label: "Company name" }, { ref: "{{PERIOD@LATEST}}", label: "Latest year" },
    ...data.facts.filter((f) => f.current?.status === "VERIFIED").map((f) => ({
      ref: `{{${f.code}${f.period === "-" ? "" : `@${f.period}`}}}`, label: `${f.label}${f.period === "-" ? "" : ` ${spoken(f.period)}`}: ${f.current.display}` })),
    ...data.results.filter((r) => r.status === "OK").map((r) => {
      const at = r.case !== "-" ? r.case : r.period;
      return { ref: `{{CALC.${r.code}${at === "-" ? "" : `@${at}`}}}`, label: `${r.label}${at === "-" ? "" : ` ${words(at).replace(/^fy/, "FY")}`}: ${r.display}` };
    })];
  const insert = (e) => {
    const { selectionStart: a, selectionEnd: b } = box.current;
    setBody(body.slice(0, a) + e.target.value + body.slice(b));
    e.target.value = "";
    box.current.focus();
  };
  const part = (p, i) => p.ref ? <span key={i} className={p.missing ? "error" : p.mark} title={p.cite || p.ref}>{p.text}</span> : p.text;
  return <article className="panel">
    <h2>{n.title}</h2>
    {n.typed_numbers.length > 0 && <p className="error" role="alert">These have no source: {n.typed_numbers.join(", ")}. Replace them with a fact or calculation. Until then this cannot be submitted.</p>}
    {body === null ? <>
      {n.body ? <p className={`text ${n.origin === "AI" ? "AI" : ""}`}>{n.parts.map(part)}</p>
        : <p className="muted">{n.id === "RECOMMENDATION" ? "To be completed by the authorised officer." : "No text yet."}</p>}
      {editable && <div className="row">
        <button onClick={() => setBody(n.body)}>{n.body ? "Edit text" : "Write text"}</button>
        {!n.human_only && <button disabled={busy} onClick={() => post(`/note/${n.id}/draft`, {})}>{busy ? "Working" : "Draft with AI"}</button>}
        {n.origin === "AI" && <span className="muted">AI draft. Check it before submitting.</span>}</div>}
    </> : <form onSubmit={(e) => { e.preventDefault(); post(`/note/${n.id}`, { body, base_version: n.version_no }); }}>
      <label>Text<textarea ref={box} rows="6" value={body} onChange={(e) => setBody(e.target.value)} maxLength="10000" /></label>
      <label>Insert a figure with its source<select defaultValue="" onChange={insert}>
        <option value="">Choose</option>{refs.map((r) => <option key={r.ref} value={r.ref}>{r.label}</option>)}</select></label>
      <div className="row"><button className="primary" disabled={busy}>Save</button><button type="button" onClick={() => setBody(null)}>Cancel</button></div>
    </form>}
    {n.tables.map((t, i) => <table key={i}><thead><tr><th />{t.heads.map((h) => <th className="num" key={h}>{h}</th>)}</tr></thead>
      <tbody>{t.rows.map((r) => <tr key={r.label}><td>{r.label}</td>{r.cells.map((c, j) => <td className="num" key={j}>
        <span className={c.missing ? "muted" : c.mark}>{c.text}</span>{c.cite && <small>{c.cite}</small>}</td>)}</tr>)}</tbody></table>)}
    {n.checks && <p className="muted">The Word file also shows the policy check table.</p>}
  </article>;
}

export function Scenario({ base, data, run, busy }) {
  const [r, setR] = useState(null);
  const upper = data.facts.find((f) => f.code === "PRICE.UPPER")?.current;
  const go = (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    run(async () => { setR(null); setR(await api(`${base}/scenario`, f)); });
  };
  return <div className="home">
    <section className="card">
      <p className="hypothetical">HYPOTHETICAL SCENARIO – NOT A RECOMMENDATION</p>
      {!r ? <p className="muted">Enter an amount, price and subscription to see how the checks would respond. This never changes the appraisal.</p> : <>
        <p className="big">Allotment {r.allotted}{r.shares && `, ${r.shares} shares`}</p>
        <table className="checks"><thead><tr><th>Rule</th><th>Requirement</th><th>Status</th><th>Result</th><th>Headroom</th></tr></thead>
          <tbody>{r.checks.map((c) => <tr key={c.rule_id}><td>{c.rule_id}</td><td>{c.title}</td><td><Pill s={c.status} /></td>
            <td>{c.actual}{["BLOCKED", "CONDITIONAL"].includes(c.status) && <small>{c.trace}</small>}</td><td>{c.headroom || "n/a"}</td></tr>)}</tbody></table>
        {r.limits.length > 0 && <><h3>Where limits are reached under these assumptions</h3>
          <ul>{r.limits.map((l) => <li key={l.rule_id}>{l.rule_id} {l.title}: {l.reached_at} {l.basis}</li>)}</ul></>}
        <h3>Assumptions</h3><ul>{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></>}
    </section>
    <form onSubmit={go} onChange={() => setR(null)}>
      <h2>What if</h2>
      <label>Application amount, ₹ crore<input name="amount_crore" inputMode="decimal" required /></label>
      <label>Price within the band, ₹<input name="price" inputMode="decimal" required defaultValue={upper?.raw ?? ""} /></label>
      <label>Subscription, times<input name="subscription" inputMode="decimal" required defaultValue="1" /></label>
      <button className="primary" disabled={busy}>Calculate</button>
    </form>
  </div>;
}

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
