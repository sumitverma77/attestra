import { Meter, Pill } from "../components/ui.jsx";

export function Policy({ data }) {
  const { policy, checks } = data;
  const used = (c) => `${(c.used * 100).toFixed(1)}% of the limit used`;
  return <section>
    <div className="card headline"><Pill s={policy.headline} />
      <div>{policy.withheld.length > 0 ? <p>No overall conclusion yet: {policy.withheld.join("; ")}.</p> : <p>All inputs are settled and the rules are approved.</p>}
        {policy.by_status.FAIL.length > 0 && <p className="error"><b>Certain failures: {policy.by_status.FAIL.join(", ")}</b></p>}</div></div>
    <div className="card">{checks.map((c) => <article className={`rule ${c.status}`} key={c.rule_id}><b>{c.rule_id}</b>
      <div><b>{c.threshold}</b><small>{c.clause ? `Policy clause: ${c.clause}` : "Clause not confirmed"}</small></div>
      <div><p>{c.actual || "No result yet"}</p><small>{c.trace}</small>{c.blocking.length > 0 && <small>Waiting for: {c.blocking.join("; ")}</small>}</div>
      <div className="room"><Pill s={c.status} />
        {c.used !== null && <><Meter value={c.used} tone={c.status === "FAIL" ? "bad" : c.used > 0.9 ? "warn" : ""} label={used(c)} /><small>{used(c)}</small></>}
        {c.headroom && <small>Headroom {c.headroom}</small>}</div></article>)}</div>
    <p className="muted">Rule pack {policy.pack}. {policy.source}</p>
  </section>;
}
