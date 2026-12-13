import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Icon, when, words } from "../components/ui.jsx";
import { fields } from "../components/form.js";

export function Templates({ user, list, run, busy }) {
  const [t, setT] = useState(null);
  const [kind, setKind] = useState("NOTE");
  const [sample, setSample] = useState(list[0]?.id ?? "");
  useEffect(() => { run(async () => setT(await api("/templates"))); }, []);
  if (!t) return null;
  const compliance = user.role === "COMPLIANCE", chosen = t.kinds.find((k) => k.kind === kind);
  const act = (v, what) => run(async () => setT(await api(`/templates/${v.id}/${what}`, {})));
  const send = (e) => {
    const f = fields(e), form = e.target;
    run(async () => {
      setT(await api(`/templates?${new URLSearchParams({ kind, filename: f.file.name, reason: f.reason })}`, f.file));
      form.reset();
    });
  };
  const some = (items, n) => items.slice(0, n).join(", ") + (items.length > n ? ` and ${items.length - n} more` : "");
  const old = (v) => t.versions.some((x) => x.kind === v.kind && x.approver && Number(x.version.slice(1)) > Number(v.version.slice(1)));
  const state = (v) => v.in_use ? `In use. Approved by ${v.approver}` : v.stopped_by ? `Stopped by ${v.stopped_by}`
    : v.approver || old(v) ? "Replaced by a newer version" : "Waiting for a second compliance officer";
  return <>
    <header className="top"><h1>Templates</h1><p>Use the bank's own Word and Excel layouts. Attestra fills them with verified figures and their sources.</p></header>
    <div className="home"><section>
      {t.kinds.map((k) => {
        const versions = t.versions.filter((v) => v.kind === k.kind), live = versions.find((v) => v.in_use);
        return <section className="card" key={k.kind}><h2>{k.name}</h2>
          <div className="row"><span>In use: <b>{live ? `${live.filename}, ${live.version}` : "Attestra's built-in layout"}</b></span>
            <a className="button" href={`/api/templates/starter/${k.kind}`}><Icon n="download" /> Starter file</a></div>
          {versions.map((v) => <div className="item" key={v.id}>
            <div><b>{v.version}</b> {v.filename}. {v.reason}
              <small>{state(v)}. Uploaded by {v.author}, {when(v.created_at)}</small>
              {!v.approver && !old(v) && <ul>
                <li>{v.report.references.length} {v.report.references.length === 1 ? "reference" : "references"} to fill</li>
                {v.report.missing.length > 0 && <li className="error">Sections left out: {v.report.missing.join(", ")}</li>}
                {v.report.fixed.length > 0 && <li>Fixed numbers Attestra does not check: {some(v.report.fixed, 12)}</li>}
                {v.report.formulas > 0 && <li>{v.report.formulas} of its own {v.report.formulas === 1 ? "formula" : "formulas"}, not checked by Attestra</li>}
              </ul>}</div>
            <div className="row"><a className="button" href={`/api/templates/${v.id}/file`}>Original</a>
              {sample && <a className="button" href={`/api/templates/${v.id}/preview?appraisal=${sample}`}>Preview</a>}
              {compliance && !v.approver && !old(v) && v.author !== user.name && <button className="primary" disabled={busy} onClick={() => act(v, "approve")}>Approve</button>}
              {compliance && v.in_use && <button disabled={busy} onClick={() => act(v, "stop")}>Stop using</button>}</div>
          </div>)}</section>;
      })}
      {t.versions.length > 0 && list.length > 0 && <label className="card unit">Fill previews with
        <select value={sample} onChange={(e) => setSample(e.target.value)}>{list.map((a) => <option key={a.id} value={a.id}>{a.company}, {words(a.state)}</option>)}</select></label>}
    </section>
    {compliance ? <form onSubmit={send}>
      <h2>Upload a template</h2>
      <label>Used for<select value={kind} onChange={(e) => setKind(e.target.value)}>{t.kinds.map((k) => <option key={k.kind} value={k.kind}>{k.name} (.{k.ext})</option>)}</select></label>
      <label>File<input key={kind} name="file" type="file" accept={`.${chosen.ext}`} required /></label>
      <label>Where it comes from, or why it changes<input name="reason" required maxLength="2000" /></label>
      <button className="primary" disabled={busy}>{busy ? "Working" : "Save for approval"}</button>
      <p className="muted">Start from a starter file. It holds every reference you can use, such as <code>{"{{FIN.PAT@LATEST}}"}</code>. A different compliance officer must approve the template.</p>
    </form> : <p className="card muted">Compliance officers upload and approve templates.</p>}
    </div></>;
}
