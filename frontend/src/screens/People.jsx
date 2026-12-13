import { useEffect, useState } from "react";
import { api } from "../api.js";
import { words } from "../components/ui.jsx";
import { fields } from "../components/form.js";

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
