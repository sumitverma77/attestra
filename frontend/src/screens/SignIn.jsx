import { api } from "../api.js";
import { fields } from "../components/form.js";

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
