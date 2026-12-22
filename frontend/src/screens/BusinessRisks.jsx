import { useState } from "react";
import { Pill } from "../components/ui.jsx";

const GROUPS = [["BUSINESS", "Business"], ["STRENGTH", "Competitive strengths"], ["STRATEGY", "Business strategies"], ["RISK", "Risks"]];
const clip = (t, n) => (t.length > n ? `${t.slice(0, n)}...` : t);

/** Exact text from the offer document. The analyst picks what matters, may shorten it, and verifies it for the note. */
export function BusinessRisks({ data, item, open, viewer, picking, pick, openAt, post, editable, busy }) {
  const [q, setQ] = useState("");
  const [all, setAll] = useState(false);
  const picked = data.passages.filter((p) => p.status);
  const files = [...new Set(data.passages.map((p) => p.document_id))];
  const documents = data.documents.filter((d) => !d.internal);
  const row = (p) => <li key={p.id}><button className={`passage ${p.status ?? ""}`} aria-pressed={p.id === item?.id} onClick={() => open(p.id)}>
    <span><b>{p.number ? `${p.number}. ` : ""}{clip(p.text, 230)}</b>
      <small>{files.length > 1 && `${p.source}, `}Page {p.page}{p.summary && `. In the note: ${clip(p.summary, 160)}`}</small></span>
    {p.status && <Pill s={p.status} />}</button></li>;
  const matches = (p) => `${p.number ?? ""} ${p.text}`.toLowerCase().includes(q.trim().toLowerCase());
  return <div className={viewer ? "split reading" : "split"}>
    {viewer || <section>
      <div className="chips"><button aria-pressed={!all} onClick={() => setAll(false)}>In the note {picked.length}</button>
        <button aria-pressed={all} onClick={() => setAll(true)}>Found in the documents {data.passages.length}</button>
        {editable && documents.length > 0 && <button className="primary" onClick={() => { open(null); openAt({ document_id: (documents.findLast((d) => d.kind === "RHP") ?? documents[0]).id, page: 1 }, true); }}>Add text from a page</button>}</div>
      {all && <input className="find" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a word, such as customer or litigation" aria-label="Find in the list" />}
      {GROUPS.map(([kind, title]) => {
        const mine = data.passages.filter((p) => p.kind === kind), list = (all ? mine.filter(matches) : mine.filter((p) => p.status));
        return <div className="card" key={kind}><h2>{title} {all && <small>{list.length} of {mine.length}</small>}</h2>
          {list.length ? <ul className="list">{list.map(row)}</ul>
            : <p className="muted">{all ? mine.length ? "None match." : "None found. Open Documents and use Find facts in tables on the RHP, or add text from a page."
              : mine.length ? <>None picked yet. <button onClick={() => setAll(true)}>Choose from {mine.length} found</button></> : "None yet."}</p>}</div>;
      })}</section>}
    <aside>{picking ? <Add pick={pick} post={async (...x) => (await post(...x)) && openAt(null, false)} busy={busy} />
      : item ? <Item key={`${item.id} ${item.version_no}`} p={item} post={post} openAt={openAt} editable={editable} busy={busy} />
        : <p className="muted">Select an item to read it in full, check it on its page, and use it in the IC Note. The app makes a first choice; add or take out items as you see fit.</p>}</aside>
  </div>;
}

function Item({ p, post, openAt, editable, busy }) {
  const [text, setText] = useState(p.summary);
  const send = (status) => post(`/passages/${p.id}`, { status, summary: text, base_version: p.version_no });
  const changed = text.trim() !== p.summary;
  return <>
    <h2>{p.label}{p.number ? ` ${p.number}` : ""} {p.status && <Pill s={p.status} />}</h2>
    <h3>Exact text</h3>
    <blockquote>{p.text}</blockquote>
    <p className="muted">{p.source}, page {p.page}.{p.scanned && " Read from a scan, so check each word."}</p>
    <div className="row"><button onClick={() => openAt({ document_id: p.document_id, page: p.page }, false)}>Show on page</button>
      {editable && !p.status && <button className="primary" disabled={busy} onClick={() => send("PROPOSED")}>Use in the note</button>}</div>
    {p.status && (editable ? <div className="decide">
      <label>Short version for the note (optional)<textarea rows="4" maxLength="1500" value={text} onChange={(e) => setText(e.target.value)} placeholder="Leave empty to use the exact text" /></label>
      {p.origin === "AI" && !changed && <p className="muted">Drafted by AI. Compare it with the exact text before you verify it.</p>}
      <div className="row">
        {(p.status !== "VERIFIED" || changed) && <button className="primary" disabled={busy} onClick={() => send("VERIFIED")}>Verify</button>}
        {changed && <button disabled={busy} onClick={() => send("PROPOSED")}>Save without verifying</button>}
        <button disabled={busy} onClick={() => post(`/passages/${p.id}/draft`, { base_version: p.version_no })}>Draft with AI</button>
        <button disabled={busy} onClick={() => send("REMOVED")}>Take out of the note</button></div>
    </div> : <><h3>In the note</h3><p>{p.summary || "The exact text is used."}</p></>)}
    {p.origin === "RULE" && <p className="muted">Chosen by the app, in the exact words. Take it out or shorten it if you want.</p>}
    {p.actor && <p className="muted">Last changed by {p.actor}.</p>}
  </>;
}

function Add({ pick, post, busy }) {
  const [kind, setKind] = useState("RISK");
  return <form onSubmit={(e) => { e.preventDefault(); post("/passages", { kind, document_id: pick.document_id, page: pick.page, start: pick.start, end: pick.end }); }}>
    <h2>Add text from a page</h2>
    <label>What it is<select value={kind} onChange={(e) => setKind(e.target.value)}>{GROUPS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
    {pick?.text ? <blockquote>{pick.text}</blockquote> : <p className="muted">Open the page, click the first word, then Shift-click the last word.</p>}
    <button className="primary" disabled={busy || !pick?.text}>Use in the note</button>
  </form>;
}
