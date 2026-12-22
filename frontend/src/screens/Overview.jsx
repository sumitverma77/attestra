import { Icon, Meter, Pill, Tile, Trends } from "../components/ui.jsx";

const RATIOS = [["REV_GROWTH", "Revenue growth"], ["EBITDA_MARGIN", "EBITDA margin"], ["PAT_MARGIN", "PAT margin"], ["ROE", "Return on equity"],
  ["DEBT_EQUITY", "Debt / equity"], ["POST_ISSUE_MCAP", "Post-issue market cap"], ["PE_POST", "P/E"], ["EV_EBITDA", "EV / EBITDA"],
  ["FREE_FLOAT", "Free float"], ["ANCHOR_TOP", "Largest anchor's share"]];
const PROPOSAL = ["PROP.APPLICATION_AMOUNT", "PROP.EXPECTED_SUBSCRIPTION"];
const settled = (f) => ["VERIFIED", "NOT_APPLICABLE"].includes(f.current?.status);

/** Each step: who does it, whether it is finished, what is left, and where to do it. */
function plan(data) {
  const missing = data.facts.filter((f) => f.critical && !PROPOSAL.includes(f.code) && (!f.current || f.current.status === "REJECTED")).length;
  const unverified = data.facts.filter((f) => f.current?.status === "PROPOSED" && !PROPOSAL.includes(f.code)).length;
  const amount = data.facts.filter((f) => PROPOSAL.includes(f.code));
  const texts = data.passages.filter((p) => p.status);
  const conflicts = data.conflicts.filter((c) => c.open).length;
  const note = data.note.filter((n) => n.typed_numbers.length > 0 || (n.required && !n.body));
  const comments = data.review.comments.filter((c) => !c.resolved_by).length;
  const sent = data.state !== "DRAFT", unsigned = data.review.to_sign.filter((i) => !i.signed_by).length;
  const other = data.exceptions.filter((e) => e.blocks && ["STALE_DATA", "CONSISTENCY", "AUDIT"].includes(e.kind)).length;
  return [
    ["Upload the offer documents", "maker", data.documents.length > 0, "No documents yet", "Documents"],
    ["Fill in the facts", "maker", missing === 0, `${missing} required facts missing. Use Find facts in tables, then add the rest by hand`, "Documents"],
    ["Verify each fact against its page", "maker", unverified === 0 && missing === 0, unverified ? `${unverified} waiting to be checked` : "Waiting for facts", "Facts"],
    ["Choose the business, strategies and key risks", "maker", !data.note.find((n) => n.id === "RISKS")?.required && !texts.some((p) => p.status !== "VERIFIED"),
      texts.length ? `${texts.filter((p) => p.status !== "VERIFIED").length || "No risks"} ${texts.some((p) => p.status !== "VERIFIED") ? "waiting to be checked" : "picked yet"}` : data.passages.length ? `${data.passages.length} found, none picked yet` : "Nothing found yet", "Business and risks"],
    ["Settle sources that differ", "maker", conflicts === 0, `${conflicts} to decide`, "Open items"],
    ["Propose an amount and expected subscription", "maker", amount.every(settled), amount.every((f) => f.current) ? "Entered, not verified yet" : "Not entered yet", "Facts"],
    ["Write the IC Note text", "maker", note.length === 0, `Needs work: ${note.map((n) => n.title).join(", ")}`, "IC Note"],
    ["Approve the bank's policy rules", "compliance", data.policy.confirmed, "Two compliance officers do this under Policy rules", "Policy rules"],
    ...(comments || other ? [["Clear comments and warnings", "maker", false, `${comments + other} open`, comments ? "Review" : "Open items"]] : []),
    ["Submit for review", "maker", sent, "Ready when the steps above are done", "Review"],
    ["Confirm each item and approve", "checker", data.state === "APPROVED", sent ? `${unsigned} items to confirm` : "After submission", "Review"],
  ].map(([title, role, done, left, tab]) => ({ title, role, done, left, tab }));
}

/** The path from documents to an approved note. Each stage is done, in progress or not started. */
function journey(data, steps) {
  const done = (title) => steps.find((s) => s.title.startsWith(title)).done;
  const started = data.facts.some((f) => f.current), results = data.results.some((r) => r.display);
  const stage = (name, finished, begun, tab) => ({ name, tab, state: finished ? "done" : begun ? "now" : "" });
  return [
    stage("Documents", data.documents.length > 0, true, "Documents"),
    stage("Facts", done("Verify"), data.documents.length > 0 || started, "Facts"),
    stage("Conflicts", started && done("Settle"), started, "Open items"),
    stage("Calculations", data.results.every((r) => ["OK", "NOT_MEANINGFUL", "DIV_BY_ZERO"].includes(r.status)), results, "Financials"),
    stage("Policy checks", data.policy.withheld.length === 0, results, "Policy checks"),
    stage("IC Note", done("Write"), data.note.some((n) => n.body), "IC Note"),
    stage("Review", data.state === "APPROVED", data.state === "SUBMITTED", "Review"),
  ];
}

export function Overview({ data, user, go }) {
  const steps = plan(data), role = user.role.toLowerCase();
  const next = steps.find((s) => !s.done);
  const mine = steps.find((s) => !s.done && s.role === role && (s.tab !== "Review" || s === next)) ?? null;
  const focus = mine ?? next;
  const ratio = (code) => data.results.find((r) => r.code === code && ["UPPER", "-"].includes(r.case) && ["-", data.years[0]].includes(r.period));
  const ready = data.facts.filter(settled).length, total = data.facts.filter((f) => !f.spare).length;
  const cited = data.facts.filter((f) => f.current && !PROPOSAL.includes(f.code) && f.current.status !== "NOT_APPLICABLE");
  const linked = cited.filter((f) => f.current.evidence?.box).length;
  const by = (s) => data.checks.filter((c) => c.status === s).length;
  const testable = data.checks.length - by("NOT_APPLICABLE");
  const blocking = data.exceptions.filter((e) => e.blocks).length;
  const sections = data.note.filter((n) => !n.human_only);
  const filled = sections.filter((n) => n.body || n.checks || n.tables.some((t) => t.rows.some((r) => r.cells.some((c) => !c.missing)))).length;
  return <div className="overview">
    <ol className="journey">{journey(data, steps).map((s, i) => <li key={s.name} className={s.state}><button onClick={() => go(s.tab)}>
      <i>{s.state === "done" ? <Icon n="check" /> : i + 1}</i><span>{s.name}<small>{{ done: "Done", now: "In progress" }[s.state] ?? "Not started"}</small></span></button></li>)}</ol>
    <div className="hero">{focus ? <>
      <div><small>{mine ? "Your next step" : `Waiting for the ${focus.role}`}</small><h2>{focus.title}</h2><p>{focus.left}.</p></div>
      <button className={mine ? "primary" : ""} onClick={() => go(focus.tab)}>Open {focus.tab}</button></> : <>
      <div><small>All steps done</small><h2>Approved</h2><p>The final files are ready to download.</p></div>
      <button className="primary" onClick={() => go("Review")}>Get the files</button></>}</div>
    <div className="tiles">
      <Tile label="Facts settled" value={`${ready} of ${total}`} share={ready / total} sub="Only verified facts reach the calculations" />
      <Tile label="Matched to a page" value={cited.length ? `${Math.floor(linked / cited.length * 100)}%` : "None yet"} share={linked / (cited.length || 1)} sub={`${linked} of ${cited.length} values found in place on the page`} />
      <Tile label="Policy checks passed" value={`${by("PASS")} of ${testable}`} share={by("PASS") / testable} tone={by("FAIL") ? "bad" : ""} sub={by("FAIL") ? `${by("FAIL")} failed` : "None failed"} />
      <Tile label="Stopping submission" value={blocking} sub={blocking ? "Listed under Open items" : "Nothing is in the way"} />
    </div>
    <div className="columns">
      <div className="stack">
        <section className="card"><h2>Three-year performance</h2><Trends data={data} /></section>
        <section className="card"><h2>What is left to do</h2>
          <ol className="steps">{steps.map((s) => <li key={s.title} className={s.done ? "done" : ""}>
            <i>{s.done && <Icon n="check" />}</i><button onClick={() => go(s.tab)}>{s.title}<small>{s.done ? "Done" : s.left}</small></button>
            <span className="who">{s.role}</span></li>)}</ol></section>
      </div>
      <div className="stack">
        <section className="card"><h2>Key ratios</h2><p className="muted">{data.years[0]}, valued at the upper price band.</p>
          <dl className="pairs">{RATIOS.map(([code, label]) => { const r = ratio(code); return <div key={code}><dt>{label}</dt>
            <dd>{r?.display ?? <span className="muted">{["NOT_MEANINGFUL", "DIV_BY_ZERO"].includes(r?.status) ? "n.m." : "Not ready"}</span>}</dd></div>; })}</dl></section>
        <section className="card"><h2>Investment Policy</h2>
          <ul className="rules">{data.checks.map((c) => <li key={c.rule_id}><button title={c.threshold} onClick={() => go("Policy checks")}><b>{c.rule_id}</b><span>{c.threshold}</span><Pill s={c.status} /></button></li>)}</ul></section>
        <section className="card"><h2>Output quality</h2>
          <dl className="pairs">
            <div><dt>Values matched to a page</dt><dd>{linked} of {cited.length}</dd><Meter value={linked / (cited.length || 1)} label="Values matched to a page" /></div>
            <div><dt>Note sections filled</dt><dd>{filled} of {sections.length}</dd><Meter value={filled / sections.length} label="Note sections filled" /></div>
            <div><dt>Audit trail</dt><dd className={data.audit.intact ? "ok" : "error"}>{data.audit.intact ? "Intact" : "Altered"}</dd></div>
          </dl></section>
      </div>
    </div>
  </div>;
}
