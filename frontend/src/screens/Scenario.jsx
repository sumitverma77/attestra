import { useState } from "react";
import { api } from "../api.js";
import { Pill } from "../components/ui.jsx";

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
