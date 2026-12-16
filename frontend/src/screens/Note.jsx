import { useRef, useState } from "react";
import { spoken, words } from "../components/ui.jsx";

export function Note({ data, post, editable, busy }) {
  return <section className="note">
    <p className="legend"><i className="E" />Extracted fact <i className="C" />System calculation <i className="AI" />AI-drafted text</p>
    {data.note.map((n, i) => <div key={n.id}>{n.annexure && !data.note[i - 1]?.annexure && <h2 className="annexure">Annexure 1</h2>}<NoteSection key={`${n.id} ${n.version_no}`} n={n} data={data} post={post} editable={editable} busy={busy} /></div>)}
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
        : n.tables[0]?.kind === "facts" && !n.body ? null : <p className="muted">{n.id === "RECOMMENDATION" ? "To be completed by the authorised officer." : "No text yet."}</p>}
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
    {n.tables.map((t, i) => <table key={i} className={t.kind}><thead><tr><th>{t.title}</th>{t.heads.map((h) => <th className={t.kind ? "" : "num"} key={h}>{h}</th>)}</tr></thead>
      <tbody>{t.rows.map((r, j0) => <tr key={`${r.label} ${j0}`}><td>{r.label}</td>{r.cells.map((c, j) => <td className={t.kind ? "" : "num"} key={j}>
        {c.parts ? c.parts.map(part) : <span className={c.missing ? "muted" : c.mark}>{c.text}</span>}{c.cite && <small>{c.cite}</small>}</td>)}</tr>)}</tbody></table>)}
    {n.checks && <><p className="muted">The Word file also shows the policy guideline table.</p><p><b>Deviation:</b> {n.deviation}</p></>}
  </article>;
}
