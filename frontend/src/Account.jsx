import { useEffect, useState } from "react";
import { api } from "./api.js";
import { words } from "./ui.jsx";

const fields = (e) => { e.preventDefault(); return Object.fromEntries(new FormData(e.target)); };

export function SignIn({ setup, run, done, busy }) {
  const submit = (e) => {
    const f = fields(e);
    run(async () => done(await api(setup ? "/setup" : "/login", { ...f, ...(setup && { test_accounts: Boolean(f.test_accounts) }) })));
  };
  return <form className="signin" onSubmit={submit}>
    <h1>{setup ? "Set up Attestra" : "Sign in"}</h1>
    {setup && <p className="muted">Create the administrator account. It can add the people who will use the app.</p>}
    <label>User name<input name="name" required maxLength="40" autoComplete="username" defaultValue={setup ? "admin" : ""} autoFocus /></label>
    <label>Password<input name="password" type="password" required minLength={setup ? 8 : 1} maxLength="200" autoComplete={setup ? "new-password" : "current-password"} /></label>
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

const PERCENT = ["R4", "R5", "R7"], CRORE = 10000000;
const shown = (id, t) => t == null ? "" : String(Number((PERCENT.includes(id) ? t * 100 : t / CRORE).toFixed(6)));
// Shift the decimal point in text, so the stored threshold is exact
const shift = (text, by) => {
  const [whole, part = ""] = text.trim().split(".");
  const digits = `${"0".repeat(Math.max(0, -by))}${whole}${part}${"0".repeat(Math.max(0, by))}`;
  const at = digits.length - part.length - Math.max(0, by) + by;
  return `${digits.slice(0, at)}.${digits.slice(at)}`.replace(/^0+(?=\d)/, "").replace(/\.?0*$/, "") || "0";
};

export function PolicyPack({ user, meta, run, busy }) {
  const [p, setP] = useState(null);
  useEffect(() => { run(async () => setP(await api("/policy"))); }, []);
  if (!p) return null;
  const compliance = user.role === "COMPLIANCE";
  const propose = (e) => {
    const f = fields(e);
    const rules = Object.fromEntries(Object.entries(p.current.rules).map(([id, r]) => [id, {
      title: f[`${id}.title`], clause: f[`${id}.clause`], ...(r.grade && { grade: f[`${id}.grade`] }),
      ...(f[`${id}.threshold`] && { threshold: shift(f[`${id}.threshold`], PERCENT.includes(id) ? -2 : 7) }),
    }]));
    run(async () => setP(await api("/policy", { rules, reason: f.reason })));
  };
  return <section>
    <header className="top"><h1>Policy rules</h1><p>In force: <b>{p.current.name} {p.current.version}</b>{p.current.confirmed ? `, approved by ${p.current.approver}` : ". Not approved yet, so no appraisal can be submitted."}</p></header>
    {p.versions.map((v) => <div className="item card" key={v.id}>
      <div><b>{v.version}</b> written by {v.author}. {v.reason}
        {!v.confirmed && <ul>{Object.entries(v.rules).map(([id, r]) => <li key={id}>{id} {r.title}. {r.clause}
          {r.grade && `. Floor ${r.grade}`}{r.threshold && `. Threshold ${PERCENT.includes(id) ? `${shown(id, r.threshold)}%` : `₹${shown(id, r.threshold)} crore`}`}</li>)}</ul>}
        <small>{v.confirmed ? `Approved by ${v.approver}` : "Waiting for a second compliance officer"}</small></div>
      {!v.confirmed && compliance && v.author !== user.name && <button className="primary" disabled={busy}
        onClick={() => run(async () => setP(await api(`/policy/${v.id}/approve`, {})))}>Approve</button>}
    </div>)}
    {compliance ? <form className="card" onSubmit={propose} key={p.current.id}>
      <h2>Write a new version</h2>
      <p className="muted">Copy the clause numbers and limits from the Investment Policy. A different compliance officer must approve the version before it applies.</p>
      <table><thead><tr><th>Rule</th><th>Requirement</th><th>Policy clause</th><th>Threshold</th></tr></thead>
        <tbody>{Object.entries(p.current.rules).map(([id, r]) => <tr key={id}><td>{id}</td>
          <td><input aria-label={`${id} requirement`} name={`${id}.title`} defaultValue={r.title} required /></td>
          <td><input aria-label={`${id} clause`} name={`${id}.clause`} defaultValue={r.clause ?? ""} required /></td>
          <td>{id === "R1" ? <select aria-label="R1 rating floor" name="R1.grade" defaultValue={r.grade}>{meta.ratings.map((g) => <option key={g}>{g}</option>)}</select>
            : id === "R3" ? <span className="muted">None</span>
              : <label className="unit"><input aria-label={`${id} threshold`} name={`${id}.threshold`} inputMode="decimal" pattern="\d+(\.\d+)?" defaultValue={shown(id, r.threshold)} required />
                {PERCENT.includes(id) ? "%" : "₹ crore"}</label>}</td></tr>)}</tbody></table>
      <label>Source of these rules, or reason for the change<input name="reason" required maxLength="2000" /></label>
      <button className="primary" disabled={busy}>Save for approval</button>
    </form> : <p className="muted">Compliance officers write and approve these rules.</p>}
  </section>;
}
