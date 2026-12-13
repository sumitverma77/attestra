import { useState } from "react";
import { api } from "../api.js";
import { fields } from "../components/form.js";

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
