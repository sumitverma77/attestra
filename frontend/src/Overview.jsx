import { Pill } from "./ui.jsx";

const RESULT = [["REV_GROWTH", "Revenue growth"], ["EBITDA_MARGIN", "EBITDA margin"], ["PAT_MARGIN", "PAT margin"], ["ROE", "Return on equity"],
  ["POST_ISSUE_MCAP", "Post-issue market cap"], ["PE_POST", "P/E"], ["FREE_FLOAT", "Post-issue free float"], ["BANK_HOLDING", "Bank holding"]];

/** Each step: who does it, whether it is finished, what is left, and where to do it. */
function plan(data) {
  const critical = data.facts.filter((f) => f.critical && f.code !== "PROP.APPLICATION_AMOUNT");
  const open = (f) => !["VERIFIED", "NOT_APPLICABLE"].includes(f.current?.status);
  const missing = critical.filter((f) => !f.current || f.current.status === "REJECTED").length;
  const unverified = data.facts.filter((f) => f.current?.status === "PROPOSED" && f.code !== "PROP.APPLICATION_AMOUNT").length;
  const amount = data.facts.find((f) => f.code === "PROP.APPLICATION_AMOUNT");
  const conflicts = data.conflicts.filter((c) => c.open).length;
  const note = data.note.filter((n) => n.typed_numbers.length > 0 || (n.required && !n.body));
  const comments = data.review.comments.filter((c) => !c.resolved_by).length;
  const sent = data.state !== "DRAFT", unsigned = data.review.to_sign.filter((i) => !i.signed_by).length;
  const other = data.exceptions.filter((e) => e.blocks && ["STALE_DATA", "CONSISTENCY", "AUDIT"].includes(e.kind)).length;
  return [
    ["Upload the offer documents", "maker", data.documents.length > 0, "No documents yet", "Documents"],
    ["Fill in the facts", "maker", missing === 0, `${missing} required facts missing. Under Find facts choose In tables, then add the rest by hand`, "Documents"],
    ["Verify each fact against its page", "maker", unverified === 0 && missing === 0, unverified ? `${unverified} waiting` : "Waiting for facts", "Facts"],
    ["Settle sources that differ", "maker", conflicts === 0, `${conflicts} to decide`, "Open items"],
    ["Propose an application amount", "maker", !open(amount), amount.current ? "Not verified yet" : "Not entered yet", "Facts"],
    ["Write the IC Note text", "maker", note.length === 0, `Needs work: ${note.map((n) => n.title).join(", ")}`, "IC Note"],
    ["Approve the bank's policy rules", "compliance", data.policy.confirmed, "Two compliance officers do this under Policy rules", "Policy rules"],
    ...(comments || other ? [["Clear comments and warnings", "maker", false, `${comments + other} open`, comments ? "Review" : "Open items"]] : []),
    ["Submit for review", "maker", sent, "Ready when the steps above are done", "Review"],
    ["Confirm each item and approve", "checker", data.state === "APPROVED", sent ? `${unsigned} items to confirm` : "After submission", "Review"],
  ].map(([title, role, done, left, tab]) => ({ title, role, done, left, tab }));
}

export default function Overview({ data, user, go }) {
  const steps = plan(data), role = user.role.toLowerCase();
  const next = steps.find((s) => !s.done);
  const mine = steps.find((s) => !s.done && s.role === role && (s.tab !== "Review" || s === next)) ?? null;
  const focus = mine ?? next;
  const value = (code) => {
    const rs = data.results.filter((r) => r.code === code && (r.case === "UPPER" || r.period === data.years[0]));
    return rs[0];
  };
  return <div className="split overview">
    <section>
      {focus ? <div className="panel next"><small>{mine ? "Your next step" : `Waiting for the ${focus.role}`}</small>
        <h2>{focus.title}</h2><p>{focus.left}.</p>
        <button className={mine ? "primary" : ""} onClick={() => go(focus.tab)}>Open {focus.tab}</button></div>
        : <div className="panel next"><h2>Approved</h2><p>The final files are ready.</p><button className="primary" onClick={() => go("Review")}>Open Review</button></div>}
      <ol className="steps">{steps.map((s) => <li key={s.title} className={s.done ? "done" : ""}>
        <span aria-hidden="true">{s.done ? "✓" : "○"}</span>
        <button onClick={() => go(s.tab)}>{s.title}<small>{s.done ? "Done" : s.left}</small></button>
        <span className="muted">{s.role}</span></li>)}</ol>
    </section>
    <aside>
      <h2>At a glance</h2>
      <p className="muted">{data.years[0]} figures. Valuation is at the upper end of the price band.</p>
      <table><tbody>{RESULT.map(([code, label]) => { const r = value(code); return <tr key={code}><td>{label}</td>
        <td className="num">{r?.display ?? <span className="muted">{r && ["NOT_MEANINGFUL", "DIV_BY_ZERO"].includes(r.status) ? "n.m." : "Not ready"}</span>}</td></tr>; })}</tbody></table>
      <h3>Policy checks</h3>
      <div className="row">{data.checks.map((c) => <button key={c.rule_id} title={`${c.threshold}: ${c.trace}`} onClick={() => go("Policy checks")}>{c.rule_id} <Pill s={c.status} /></button>)}</div>
    </aside>
  </div>;
}
