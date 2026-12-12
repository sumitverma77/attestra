import { useEffect, useState } from "react";
import { api } from "./api.js";
import Viewer from "./Viewer.jsx";

const USERS = ["analyst.a", "analyst.b", "checker.c"];
const TABS = ["Facts", "Documents", "Financials", "Policy checks", "Audit trail"];
const PROPOSAL = "PROP.APPLICATION_AMOUNT";
const words = (s) => s.toLowerCase().replaceAll("_", " ");

const Pill = ({ s }) => <span className={`pill ${s}`}>{words(s)}</span>;

export default function App() {
  const [user, setUser] = useState(USERS[0]);
  const [meta, setMeta] = useState(null);
  const [list, setList] = useState([]);
  const [data, setData] = useState(null);
  const [tab, setTab] = useState(TABS[0]);
  const [slot, setSlot] = useState(null);
  const [at, setAt] = useState(null); // the page on screen: { document_id, page }
  const [picking, setPicking] = useState(false);
  const [pick, setPick] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async (work) => {
    setBusy(true);
    setError("");
    try { await work(); return true; } catch (e) { setError(e.message); return false; } finally { setBusy(false); }
  };
  const home = () => run(async () => { setData(null); choose(null); setList(await api("/appraisals")); });
  const open = (path, body) => run(async () => { setData(await api(path, user, body)); setTab(TABS[0]); choose(null); });
  const base = `/appraisals/${data?.id}`;
  const post = (path, body) => run(async () => { setData(await api(base + path, user, body)); setPick(null); setPicking(false); });
  const choose = (key) => { setSlot(key); setAt(null); setPick(null); setPicking(false); };
  const upload = (file, kind) => run(async () => setData(
    await api(`${base}/documents?${new URLSearchParams({ filename: file.name, kind })}`, user, file)));
  const pickBox = (box) => run(async () => setPick({
    ...at, ...(await api(`${base}/documents/${at.document_id}/pages/${at.page}/pick`, user, { box })) }));

  useEffect(() => { run(async () => { setMeta(await api("/meta")); setList(await api("/appraisals")); }); }, []);

  const selected = data?.facts.find((f) => `${f.code} ${f.period}` === slot);
  const show = (code, period) => { setTab(TABS[0]); choose(`${code} ${period}`); };
  const here = (e) => e?.document_id === at?.document_id && e?.page === at?.page ? e.box : null;
  const stored = selected?.current && { ...selected.current.evidence, page: selected.current.page };
  const viewer = at && <Viewer base={base} documents={data.documents} at={at} setAt={setAt}
    box={pick ? here(pick) : here(stored)} onBack={() => { setAt(null); setPicking(false); }}
    onPick={picking ? pickBox : null} onLink={() => setPick({ ...at, box: null })} />;

  return <>
    <header>
      <button className="brand" onClick={home}>Attestra</button>
      <span className="company">{data?.company}</span>
      <label>Acting as <select value={user} onChange={(e) => setUser(e.target.value)}>
        {USERS.map((u) => <option key={u}>{u}</option>)}</select></label>
    </header>
    {data?.is_sample && <div className="banner">Sample data. This company is fictional and its numbers are made up.</div>}
    <main aria-busy={busy}>
      {error && <p className="error" role="alert">{error}</p>}
      {!data ? <Home list={list} open={open} busy={busy} /> : <>
        {data.warnings.map((w) => <p className="error" key={w}>{w}</p>)}
        <nav>
          {TABS.map((t) => <button key={t} aria-current={t === tab ? "page" : undefined} onClick={() => { setTab(t); setError(""); choose(null); }}>{t}</button>)}
          <a className="button" href={`/api/appraisals/${data.id}/working.xlsx`}>Download IPO Working</a>
        </nav>
        {tab === "Facts" && <Facts data={data} slot={slot} setSlot={choose} viewer={viewer}>
          {selected ? <Editor key={`${slot} ${selected.current?.version_no}`} f={selected} meta={meta}
            documents={data.documents} pick={pick} openAt={(to, choosing) => { setAt(to); setPicking(choosing); setPick(null); }} post={post} busy={busy} />
            : <p className="muted">Select a fact to see its source, change it or verify it.</p>}
        </Facts>}
        {tab === "Documents" && (viewer || <Documents data={data} meta={meta} upload={upload} openAt={setAt} busy={busy} />)}
        {tab === "Financials" && <Financials data={data} show={show} />}
        {tab === "Policy checks" && <Policy data={data} />}
        {tab === "Audit trail" && <Audit audit={data.audit} />}
      </>}
    </main>
  </>;
}

function Home({ list, open, busy }) {
  const create = (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    open("/appraisals", { company: f.get("company"), latest_fy: Number(f.get("fy")) });
  };
  return <div className="home">
    <section>
      <h1>Appraisals</h1>
      {list.length === 0 && <p className="muted">None yet. Open the sample to see how it works, or start a new one.</p>}
      <ul className="list">{list.map((a) => <li key={a.id}><button onClick={() => open(`/appraisals/${a.id}`)}>
        <b>{a.company}</b><span>Latest year FY{a.latest_fy}, created {new Date(a.created_at).toLocaleString()}</span></button></li>)}</ul>
      <button disabled={busy} onClick={() => open("/sample", {})}>Create sample appraisal</button>
    </section>
    <form onSubmit={create}>
      <h2>New appraisal</h2>
      <label>Company<input name="company" required maxLength="200" /></label>
      <label>Latest audited year (FY)<input name="fy" type="number" min="2000" max="2100" defaultValue="2026" required /></label>
      <button className="primary" disabled={busy}>Create</button>
    </form>
  </div>;
}

function Facts({ data, slot, setSlot, viewer, children }) {
  const sections = [...new Set(data.facts.map((f) => f.section))];
  const verified = data.facts.filter((f) => f.current?.status === "VERIFIED").length;
  const cell = (f) => {
    const key = `${f.code} ${f.period}`;
    return <button className={`fact ${f.current?.status ?? "MISSING"}`} aria-pressed={key === slot} onClick={() => setSlot(key)}
      aria-label={`${f.label} ${f.period === "-" ? "" : f.period}, ${f.current?.display ?? "no value"}, ${words(f.current?.status ?? "MISSING")}`}>
      {f.current?.display ?? "Add"}</button>;
  };
  return <div className={viewer ? "split reading" : "split"}>
    {viewer || <section>
      <p className="muted">{verified} of {data.facts.length} facts verified. Only verified facts reach calculations and policy checks.</p>
      <p className="legend"><i className="VERIFIED" />Verified <i className="PROPOSED" />Needs verification <i className="REJECTED" />Rejected <i className="MISSING" />Missing</p>
      {sections.map((s) => {
        const rows = Object.groupBy(data.facts.filter((f) => f.section === s), (f) => f.code);
        const yearly = s === "Financials";
        return <table key={s}>
          <thead><tr><th>{s}</th>{yearly ? data.years.map((y) => <th className="num" key={y}>{y}</th>) : <th className="num">Value</th>}</tr></thead>
          <tbody>{Object.values(rows).map((fs) => <tr key={fs[0].code}><td>{fs[0].label}</td>
            {fs.map((f) => <td className="num" key={f.period}>{cell(f)}</td>)}</tr>)}</tbody>
        </table>;
      })}
    </section>}
    <aside>{children}</aside>
  </div>;
}

const EMPTY = { raw: "", scale: "", source: "", page: "", row_label: "", column_header: "", document_id: null, box: null };

function Editor({ f, meta, documents, pick, openAt, post, busy }) {
  const c = f.current;
  const proposal = f.code === PROPOSAL;
  const amount = f.unit === "INR";
  const yearly = f.period !== "-";
  const options = { RATING: meta?.ratings, OUTLOOK: meta?.outlooks }[f.unit];
  const [v, setV] = useState(() => ({
    ...EMPTY, scale: amount ? "" : "UNITS", ...(c && Object.fromEntries(Object.keys(EMPTY).map((k) => [k, c[k] ?? EMPTY[k]]))),
    ...c?.evidence, reason: "",
  }));
  const [open, setOpen] = useState(!c || c.missing_citation.length > 0);
  const [rejection, setRejection] = useState("");
  const set = (k) => (e) => setV({ ...v, [k]: e.target.value });

  useEffect(() => {
    if (!pick) return;
    const { raw, scale, ...place } = pick;
    setV((old) => ({
      ...old, ...place, source: documents.find((d) => d.id === pick.document_id).filename,
      ...(pick.box && !options && { raw }), ...(pick.box && amount && { scale: scale ?? "" }),
    }));
    setOpen(true);
  }, [pick]);

  const save = (e) => {
    e.preventDefault();
    post("/facts", { ...v, code: f.code, period: f.period, base_version: c?.version_no ?? 0, page: v.page ? Number(v.page) : null });
  };
  const decide = (verified) => post(`/facts/${c.id}/decision`, { verified, reason: rejection });
  const find = () => openAt({ document_id: v.document_id ?? documents[0].id, page: Number(v.document_id && v.page) || 1 }, true);

  return <>
    <h2>{f.label}{yearly && `, ${f.period}`}</h2>
    {c && <>
      <p className="big">{c.display} <Pill s={c.status} /></p>
      {c.warning && <p className="error" role="alert">{c.warning}</p>}
      <dl>
        <dt>As printed</dt><dd>{c.raw}{c.scale !== "UNITS" && ` (${words(c.scale)})`}</dd>
        {!proposal && <><dt>Source</dt><dd>{c.source || "Not given"}{c.page && `, page ${c.page}`}</dd>
          <dt>Page check</dt><dd className={c.evidence?.box ? "ok" : ""}>{!c.evidence ? "Typed reference, no file" : c.evidence.box
            ? "Matched on the page" : "Page linked, not matched. Check by eye."}</dd>
          <dt>Row</dt><dd>{c.row_label || "Not given"}</dd>
          {yearly && <><dt>Column</dt><dd>{c.column_header || "Not given"}</dd></>}</>}
        {c.reason && <><dt>Reason</dt><dd>{c.reason}</dd></>}
        <dt>Version</dt><dd>{c.version_no}, by {c.actor}</dd>
      </dl>
      {c.evidence && <button onClick={() => openAt({ document_id: c.evidence.document_id, page: c.page }, false)}>Show on page</button>}
      {c.status === "PROPOSED" && <div className="decide">
        {c.missing_citation.length > 0 && <p className="error">Add before verifying: {c.missing_citation.join(", ")}.</p>}
        <button className="primary" disabled={busy || c.missing_citation.length > 0} onClick={() => decide(true)}>Verify</button>
        <label>Reason, if rejecting<input value={rejection} onChange={(e) => setRejection(e.target.value)} /></label>
        <button disabled={busy || !rejection.trim()} onClick={() => decide(false)}>Reject</button>
      </div>}
    </>}
    <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{c ? "Change this value" : "Add a value"}</summary>
      <form onSubmit={save}>
        {!proposal && (documents.length ? <button type="button" onClick={find}>Pick from a document</button>
          : <p className="muted">Upload a PDF in the Documents tab to pick the value from its page.</p>)}
        <label>Value as printed{options
          ? <select value={v.raw} onChange={set("raw")} required><option value="">Choose</option>{options.map((o) => <option key={o}>{o}</option>)}</select>
          : <input value={v.raw} onChange={set("raw")} required maxLength="60" />}</label>
        {(amount || f.unit === "SHARES") && <label>Printed in<select value={v.scale} onChange={set("scale")} required>
          {amount && <option value="">Choose</option>}
          {meta?.scales.map((s) => <option key={s} value={s}>{s === "UNITS" ? (amount ? "rupees" : "units") : words(s)}</option>)}</select></label>}
        {!proposal && <>
          {v.document_id ? <p className="linked">{v.source}, page {v.page}. {v.box ? "Place selected." : "Page only."}{" "}
            <button type="button" onClick={() => setV({ ...v, document_id: null, box: null })}>Unlink</button></p> : <>
            <label>Source document<input value={v.source} onChange={set("source")} maxLength="200" /></label>
            <label>Page<input type="number" min="1" max="100000" value={v.page} onChange={set("page")} /></label></>}
          <label>Row label<input value={v.row_label} onChange={set("row_label")} maxLength="200" /></label>
          {yearly && <label>Column header<input value={v.column_header} onChange={set("column_header")} maxLength="200" /></label>}</>}
        {(c || proposal) && <label>Reason{c && " for the change"}<input value={v.reason} onChange={set("reason")} required maxLength="2000" /></label>}
        <button disabled={busy}>{c ? "Save new version" : "Save"}</button>
      </form>
    </details>
  </>;
}

function Documents({ data, meta, upload, openAt, busy }) {
  const send = async (e) => {
    e.preventDefault();
    const form = e.target, f = new FormData(form);
    if (await upload(f.get("file"), f.get("kind"))) form.reset();
  };
  return <div className="home">
    <section>
      <table><thead><tr><th>File</th><th>Type</th><th className="num">Pages</th><th>SHA-256</th></tr></thead>
        <tbody>{data.documents.map((d) => <tr key={d.id}><td><button onClick={() => openAt({ document_id: d.id, page: 1 })}>{d.filename}</button></td>
          <td>{d.kind}</td><td className="num">{d.page_count}</td><td><code title={d.sha256}>{d.sha256.slice(0, 12)}</code></td></tr>)}</tbody></table>
      {data.documents.length === 0 && <p className="muted">No documents yet.</p>}
    </section>
    <form onSubmit={send}>
      <h2>Upload a PDF</h2>
      <label>File<input name="file" type="file" accept="application/pdf,.pdf" required /></label>
      <label>Type<select name="kind">{meta?.kinds.map((k) => <option key={k}>{k}</option>)}</select></label>
      <button className="primary" disabled={busy}>{busy ? "Working" : "Upload"}</button>
      <p className="muted">Up to 80 MB. The file stays on this machine, in the app's database.</p>
    </form>
  </div>;
}

function Financials({ data, show }) {
  const [key, setKey] = useState(null);
  const id = (r) => `${r.code} ${r.period} ${r.case}`;
  const picked = data.results.find((r) => id(r) === key);
  const cell = (r) => r ? <button className={`fact calc ${r.status}`} aria-pressed={id(r) === key} onClick={() => setKey(id(r))}>
    {r.display ?? ({ NOT_MEANINGFUL: "n.m.", DIV_BY_ZERO: "n.m.", MISSING_INPUT: "Missing" }[r.status] ?? "Blocked")}</button> : <span className="muted">n/a</span>;
  const table = (title, rows, heads, find) => <table>
    <thead><tr><th>{title}</th>{heads.map((h) => <th className="num" key={h}>{h}</th>)}</tr></thead>
    <tbody>{Object.values(Object.groupBy(rows, (r) => r.code)).map((rs) => <tr key={rs[0].code}><td>{rs[0].label}</td>
      {heads.map((h) => <td className="num" key={h}>{cell(rs.find((r) => find(r, h)))}</td>)}</tr>)}</tbody>
  </table>;
  return <div className="split">
    <section>
      {table("Financial analysis", data.results.filter((r) => r.scope !== "CASE"), data.years, (r, h) => r.period === h)}
      {table("Valuation and holding", data.results.filter((r) => r.scope === "CASE"), ["Lower band", "Upper band"],
        (r, h) => h.toUpperCase().startsWith(r.case))}
    </section>
    <aside>{picked ? <>
      <h2>{picked.label}</h2>
      <p className="big">{picked.display ?? words(picked.status)}</p>
      {picked.detail && <p className="error">{picked.detail}</p>}
      <p><code>{picked.expr}</code></p>
      {picked.note && <p className="muted">{picked.note}</p>}
      <h3>Inputs</h3>
      <ul className="list">{picked.inputs.map((i) => {
        const from = i.kind === "fact" ? data.facts.find((f) => f.code === i.code && f.period === i.period)
          : data.results.find((r) => r.code === i.code && r.period === i.period && r.case === i.case);
        const value = i.kind === "fact" ? from.current?.display : from.display;
        return <li key={i.name}><button onClick={() => i.kind === "fact" ? show(i.code, i.period) : setKey(id(from))}>
          <b>{i.name}: {value ?? "no value"}</b><span>{from.label}{i.period !== "-" && `, ${i.period}`} ({i.kind === "fact" ? "open source" : "open calculation"})</span></button></li>;
      })}</ul></> : <p className="muted">Select a number to see its formula and inputs.</p>}</aside>
  </div>;
}

function Policy({ data }) {
  const { policy, checks } = data;
  return <section>
    <div className="headline"><Pill s={policy.headline} />
      <div>{policy.withheld.length > 0 && <p>No overall conclusion yet: {policy.withheld.join("; ")}.</p>}
        {policy.by_status.FAIL.length > 0 && <p><b>Certain failures: {policy.by_status.FAIL.join(", ")}</b></p>}</div></div>
    <table className="checks"><thead><tr><th>Rule</th><th>Requirement</th><th>Status</th><th>Result</th><th>Headroom</th></tr></thead>
      <tbody>{checks.map((c) => <tr key={c.rule_id}><td>{c.rule_id}</td>
        <td>{c.threshold}<small>{c.clause ?? "Clause not confirmed"}</small></td>
        <td><Pill s={c.status} /></td>
        <td>{c.actual}<small>{c.trace}</small>{c.blocking.map((b) => <small key={b}>• {b}</small>)}</td>
        <td>{c.headroom || "n/a"}</td></tr>)}</tbody></table>
    <p className="muted">Rule pack {policy.pack}. {policy.source}</p>
  </section>;
}

function Audit({ audit }) {
  return <section>
    <p className={audit.intact ? "ok" : "error"}>{audit.intact ? "Hash chain intact." : "Hash chain broken: a record was altered."} {audit.events.length} events.</p>
    <table><thead><tr><th>#</th><th>When</th><th>Who</th><th>What</th><th>Hash</th></tr></thead>
      <tbody>{audit.events.toReversed().map((e) => {
        const p = JSON.parse(e.payload);
        return <tr key={e.seq}><td>{e.seq}</td><td>{new Date(e.created_at).toLocaleString()}</td><td>{e.actor}</td>
          <td>{words(e.action)}<small>{p.code ? `${p.code}${p.period === "-" ? "" : ` ${p.period}`} v${p.version}: ${p.raw}${p.scale === "UNITS" ? "" : ` ${words(p.scale)}`}` : p.company ?? `${p.filename}, ${p.pages} pages`}{p.reason && `. ${p.reason}`}</small></td>
          <td><code title={e.hash}>{e.hash.slice(0, 12)}</code></td></tr>;
      })}</tbody></table>
  </section>;
}
