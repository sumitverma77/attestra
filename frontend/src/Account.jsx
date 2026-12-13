import { useEffect, useState } from "react";
import { api } from "./api.js";
import { Icon, when, words } from "./ui.jsx";

const fields = (e) => { e.preventDefault(); return Object.fromEntries(new FormData(e.target)); };

export function SignIn({ setup, code, run, done, busy }) {
  const submit = (e) => {
    const f = fields(e);
    run(async () => done(await api(setup ? "/setup" : "/login", { ...f, ...(setup && { test_accounts: Boolean(f.test_accounts) }) })));
  };
  return <form className="signin" onSubmit={submit}>
    <h1>{setup ? "Set up Attestra" : "Sign in"}</h1>
    {setup && <p className="muted">Create the administrator account. It can add the people who will use the app.</p>}
    <label>User name<input name="name" required maxLength="40" autoComplete="username" defaultValue={setup ? "admin" : ""} autoFocus /></label>
    <label>Password<input name="password" type="password" required minLength={setup ? 8 : 1} maxLength="200" autoComplete={setup ? "new-password" : "current-password"} /></label>
    {setup && code && <label>Setup code<input name="code" required maxLength="200" autoComplete="off" />
      <small className="muted">The person who installed this server has it.</small></label>}
    {setup && <label className="check"><input type="checkbox" name="test_accounts" />
      Also create test accounts with this password: maker, checker, compliance1, compliance2 and viewer. Leave this off for real use.</label>}
    <button className="primary" disabled={busy}>{setup ? "Create account" : "Sign in"}</button>
  </form>;
}

export function Users({ user, roles, run, busy }) {
  const [reset, setReset] = useState("");
  const [list, setList] = useState([]);
  useEffect(() => { run(async () => setList(await api("/users"))); }, []);
  const add = (e) => {
    const f = fields(e), form = e.target;
    run(async () => { setList(await api("/users", f)); form.reset(); });
  };
  const tests = ["maker", "checker", "compliance1", "compliance2", "viewer"].filter((n) => !list.some((u) => u.name === n));
  return <><header className="top"><h1>People</h1><p>Who can use Attestra, and what each person may do.</p></header><div className="home">
    <section>
      {list.length > 0 && tests.length > 0 && <form className="card" onSubmit={(e) => { const f = fields(e); run(async () => setList(await api("/users/test-accounts", f))); }}>
        <h2>Trying the app out?</h2>
        <p className="muted">Add test accounts with one password: {tests.join(", ")}. Do not do this for real use.</p>
        <div className="row"><input name="password" type="password" aria-label="Password for the test accounts" placeholder="Password, at least 8 characters" required minLength="8" maxLength="200" autoComplete="new-password" />
          <button className="primary" disabled={busy}>Add test accounts</button></div></form>}
      <div className="card middle"><table><thead><tr><th>User name</th><th>Role</th><th>New password</th></tr></thead>
        <tbody>{list.map((u) => <tr key={u.name}><td>{u.name}</td><td>{words(u.role)}</td><td>{u.name !== user.name &&
          <form className="row" onSubmit={(e) => { const f = fields(e), form = e.target; run(async () => { setList(await api(`/users/${u.name}/password`, f)); form.reset(); setReset(u.name); }); }}>
            <input name="password" type="password" aria-label={`New password for ${u.name}`} required minLength="8" maxLength="200" autoComplete="new-password" />
            <button disabled={busy}>Reset</button>{reset === u.name && <span className="ok">Done</span>}</form>}</td></tr>)}</tbody></table></div>
    </section>
    <form onSubmit={add}>
      <h2>Add a person</h2>
      <label>User name<input name="name" required maxLength="40" autoComplete="off" /></label>
      <label>First password<input name="password" type="password" required minLength="8" autoComplete="new-password" /></label>
      <label>Role<select name="role">{roles.map((r) => <option key={r} value={r}>{words(r)}</option>)}</select></label>
      <button className="primary" disabled={busy}>Add</button>
    </form>
  </div></>;
}

export function Password({ run, busy }) {
  const [done, setDone] = useState(false);
  const submit = (e) => {
    const f = fields(e), form = e.target;
    setDone(false);
    run(async () => { await api("/password", f); form.reset(); setDone(true); });
  };
  return <form className="signin panel" onSubmit={submit}>
    <h1>Change password</h1>
    <label>Current password<input name="current" type="password" required maxLength="200" autoComplete="current-password" /></label>
    <label>New password<input name="password" type="password" required minLength="8" maxLength="200" autoComplete="new-password" /></label>
    <button className="primary" disabled={busy}>Change password</button>
    {done && <p className="ok" role="status">Password changed. Other devices are signed out.</p>}
  </form>;
}

const PERCENT = ["R4", "R5", "R7", "L1", "L2", "L3", "L4"], YEARS = ["R3", "R8", "R10"], AMOUNT = ["R2", "R6"];
const unit = (id) => PERCENT.includes(id) ? "%" : YEARS.includes(id) ? "years" : AMOUNT.includes(id) ? "₹ crore" : "";
const by = (id) => PERCENT.includes(id) ? -2 : AMOUNT.includes(id) ? 7 : 0;
const shown = (id, t) => t == null ? "" : ["SAME", "NO"].includes(t) ? t.toLowerCase() : shift(t, -by(id));
const stored = (id, text) => /^\d/.test(text.trim()) ? shift(text, by(id)) : text.trim();
const BASE = { L1: "of net worth", L2: "of net worth", L3: "of capital and reserves", L4: "of net worth" };
// Shift the decimal point in text, so the stored threshold is exact
const shift = (text, by) => {
  const [whole, part = ""] = text.trim().split(".");
  const digits = `${"0".repeat(Math.max(0, -by))}${whole}${part}${"0".repeat(Math.max(0, by))}`;
  const at = digits.length - part.length - Math.max(0, by) + by;
  return `${digits.slice(0, at)}.${digits.slice(at)}`.replace(/^0+(?=\d)/, "").replace(/\.?0*$/, "") || "0";
};

export function PolicyPack({ user, meta, run, busy }) {
  const [p, setP] = useState(null);
  const [file, setFile] = useState(null); // rules read from a file, waiting to be checked and saved
  useEffect(() => { run(async () => setP(await api("/policy"))); }, []);
  if (!p) return null;
  const compliance = user.role === "COMPLIANCE";
  const rules = Object.fromEntries(Object.entries(p.current.rules).map(([id, r]) => [id, { ...r, ...file?.rules[id] }]));
  const load = (e) => {
    const chosen = e.target.files[0];
    if (chosen) run(async () => {
      let got;
      try { got = JSON.parse(await chosen.text()); } catch { throw new Error("This is not a rules file."); }
      if (!got?.rules) throw new Error("This is not a rules file.");
      setFile({ rules: got.rules, reason: got.reason ?? "", at: Date.now() });
    });
  };
  const propose = (e) => {
    const f = fields(e);
    const sent = Object.fromEntries(Object.entries(p.current.rules).map(([id, r]) => [id, {
      title: f[`${id}.title`], clause: f[`${id}.clause`], ...(r.grade && { grade: f[`${id}.grade`] }),
      ...(f[`${id}.threshold`] && { threshold: stored(id, f[`${id}.threshold`]) }),
      ...(f[`${id}.tech`] && { tech: f[`${id}.tech`] }), sme: stored(id, f[`${id}.sme`]),
    }]));
    run(async () => setP(await api("/policy", { rules: sent, reason: f.reason })));
  };
  return <section>
    <header className="top"><h1>Policy rules</h1><p>In force: <b>{p.current.name} {p.current.version}</b>{p.current.confirmed ? `, approved by ${p.current.approver}` : ". Not approved yet, so no appraisal can be submitted."}</p></header>
    {p.versions.map((v) => <div className="item card" key={v.id}>
      <div><b>{v.version}</b> written by {v.author}. {v.reason}
        {!v.confirmed && <ul>{Object.entries(v.rules).map(([id, r]) => <li key={id}>{id} {r.title}. {r.clause}
          {r.grade && `. Floor ${r.grade}`}{r.threshold && `. Threshold ${[shown(id, r.threshold), unit(id), BASE[id]].filter(Boolean).join(" ")}`}{r.tech && `, tech-led ${r.tech} years`}{r.sme && `. SME: ${shown(id, r.sme)}`}</li>)}</ul>}
        <small>{v.confirmed ? `Approved by ${v.approver}` : "Waiting for a second compliance officer"}</small></div>
      {!v.confirmed && compliance && v.author !== user.name && <button className="primary" disabled={busy}
        onClick={() => run(async () => setP(await api(`/policy/${v.id}/approve`, {})))}>Approve</button>}
    </div>)}
    {compliance ? <form className="card" onSubmit={propose} key={`${p.current.id}${file?.at ?? ""}`}>
      <h2>Write a new version</h2>
      <p className="muted">Copy the clause numbers and limits from the Investment Policy. A different compliance officer must approve the version before it applies. Under SME write <b>same</b>, <b>no</b> if the rule does not apply to SME issues, or the SME figure.</p>
      <label>Fill the form from a rules file<input type="file" accept=".json,application/json" onChange={load} /></label>
      <table className="rules-form"><thead><tr><th>Rule</th><th>Requirement</th><th>Policy clause</th><th>Threshold</th><th>SME</th></tr></thead>
        <tbody>{Object.entries(rules).map(([id, r]) => <tr key={id}><td>{id}</td>
          <td><input aria-label={`${id} requirement`} name={`${id}.title`} defaultValue={r.title} required /></td>
          <td><input aria-label={`${id} clause`} name={`${id}.clause`} defaultValue={r.clause ?? ""} required /></td>
          <td>{id === "R1" ? <select aria-label="R1 rating floor" name="R1.grade" defaultValue={r.grade}>{meta.ratings.map((g) => <option key={g}>{g}</option>)}</select>
            : !unit(id) ? <span className="muted">None</span>
              : <label className="unit"><input aria-label={`${id} threshold`} name={`${id}.threshold`} inputMode="decimal" pattern="\d+(\.\d+)?" defaultValue={shown(id, r.threshold)} required />
                {unit(id)} {BASE[id]}</label>}
            {id === "R3" && <label className="unit"><input aria-label="R3 years for tech-led companies" name="R3.tech" inputMode="numeric" pattern="[123]" defaultValue={r.tech ?? ""} />years if tech-led</label>}</td>
          <td><input aria-label={`${id} for SME issues`} name={`${id}.sme`} defaultValue={shown(id, r.sme)} required maxLength="20" /></td></tr>)}</tbody></table>
      <label>Source of these rules, or reason for the change<input name="reason" required maxLength="2000" defaultValue={file?.reason ?? ""} /></label>
      <button className="primary" disabled={busy}>Save for approval</button>
    </form> : <p className="muted">Compliance officers write and approve these rules.</p>}
  </section>;
}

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
