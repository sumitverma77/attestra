import { useState } from "react";
import { Pill, spoken, words } from "../components/ui.jsx";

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
