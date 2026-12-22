import { Fragment, useEffect, useState } from "react";
import { api } from "./api.js";
import { Brand, Icon, Pill, words } from "./components/ui.jsx";
import { Viewer } from "./components/Viewer.jsx";
import { Home } from "./screens/Appraisals.jsx";
import { BusinessRisks } from "./screens/BusinessRisks.jsx";
import { Audit } from "./screens/AuditTrail.jsx";
import { Documents } from "./screens/Documents.jsx";
import { Editor } from "./screens/FactEditor.jsx";
import { Facts } from "./screens/Facts.jsx";
import { Financials } from "./screens/Financials.jsx";
import { Note } from "./screens/Note.jsx";
import { OpenItems } from "./screens/OpenItems.jsx";
import { Overview } from "./screens/Overview.jsx";
import { Password } from "./screens/Password.jsx";
import { Users } from "./screens/People.jsx";
import { Policy } from "./screens/PolicyChecks.jsx";
import { PolicyPack } from "./screens/PolicyRules.jsx";
import { Review } from "./screens/Review.jsx";
import { Scenario } from "./screens/Scenario.jsx";
import { SignIn } from "./screens/SignIn.jsx";
import { Templates } from "./screens/Templates.jsx";
import { namesOf, pagesOf } from "./spread.js";

const TABS = [
  ["This appraisal", [["Overview", "grid"], ["Documents", "file"], ["Facts", "list"], ["Business and risks", "alert"]]],
  ["Analysis", [["Financials", "chart"], ["Policy checks", "shield"], ["Open items", "check"], ["Scenario", "sliders"]]],
  ["Output", [["IC Note", "note"], ["Review", "send"], ["Audit trail", "clock"]]],
];

export default function App() {
  const [me, setMe] = useState(null); // { needs_setup, user }
  const [screen, setScreen] = useState("Appraisals");
  const [meta, setMeta] = useState(null);
  const [list, setList] = useState([]);
  const [data, setData] = useState(null);
  const [tab, setTab] = useState("Overview");
  const [slot, setSlot] = useState(null);
  const [at, setAt] = useState(null); // the page on screen: { document_id, page }
  const [picking, setPicking] = useState(false);
  const [pick, setPick] = useState(null);
  const [item, setItem] = useState(null); // the business text, strategy or risk on screen
  const [found, setFound] = useState(null); // what the last AI search did
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const user = me?.user;

  const run = async (work) => {
    setBusy(true);
    setError("");
    try { await work(); return true; } catch (e) {
      if (e.status === 401) setMe({ needs_setup: false, user: null });
      setError(e.message);
      return false;
    } finally { setBusy(false); }
  };
  const start = async (u) => {
    setMe({ needs_setup: false, user: u });
    setData(null);
    setScreen("Appraisals");
    setMeta(await api("/meta"));
    setList(await api("/appraisals"));
  };
  const go = (name) => run(async () => { setData(null); choose(null); setScreen(name); if (name === "Appraisals") setList(await api("/appraisals")); });
  const open = (path, body) => run(async () => { setData(await api(path, body)); setTab("Overview"); choose(null); setFound(null); });
  const base = `/appraisals/${data?.id}`;
  const post = (path, body) => run(async () => { setData(await api(base + path, body)); setPick(null); setPicking(false); });
  const choose = (key) => { setSlot(key); setItem(null); setAt(null); setPick(null); setPicking(false); };
  const upload = (file, about) => run(async () => setData(
    await api(`${base}/documents?${new URLSearchParams({ filename: file.name, ...about })}`, file)));
  const extract = (d, how) => run(async () => {
    setFound(null);
    const r = await api(`${base}/documents/${d.id}/${how}`, {});
    setData(r.appraisal);
    setFound({ filename: d.filename, ...r.summary });
  });
  const waiting = (from) => from.facts.filter((f) => f.current?.status === "PROPOSED");
  const review = (from, after) => { // open the next fact to verify, beside its page
    const list = waiting(from), start = from.facts.findIndex((f) => `${f.code} ${f.period}` === after);
    const f = list.find((x) => from.facts.indexOf(x) > start) ?? list[0];
    setTab("Facts");
    choose(f ? `${f.code} ${f.period}` : null);
    if (f?.current.evidence) setAt({ document_id: f.current.evidence.document_id, page: f.current.page });
  };
  const verifyNext = (id) => run(async () => {
    const fresh = await api(`${base}/facts/${id}/decision`, { verified: true });
    setData(fresh);
    review(fresh, slot);
  });
  const pickText = (word, extend) => run(async () => { // from the first word clicked to the last, for exact text
    const start = extend && pick?.start && here(pick) ? pick.start : word;
    setPick({ ...at, start, end: word, ...(await api(`${base}/documents/${at.document_id}/pages/${at.page}/span`, { start, end: word })) });
  });
  const pickBox = (box) => run(async () => setPick({
    ...at, ...(await api(`${base}/documents/${at.document_id}/pages/${at.page}/pick`, { box })) }));

  useEffect(() => { run(async () => {
    const m = await api("/me");
    setMe(m);
    if (m.user) await start(m.user);
  }); }, []);

  if (!user) return <div className="door">
    <div className="pitch"><Brand /><h1>Every number, attested.</h1><p>IPO appraisals for the Debt Capital Markets team, from offer document to committee note.</p>
      <ul><li><Icon n="file" />Figures linked to their page in the source</li><li><Icon n="shield" />Investment Policy limits tested, with headroom</li><li><Icon n="people" />People verify, decide and approve</li></ul></div>
    <main>{error && <p className="alert" role="alert">{error}</p>}
      {me && <SignIn setup={me.needs_setup} code={me.needs_code} run={run} done={start} busy={busy} />}</main></div>;

  const editable = user.role === "MAKER" && data?.state === "DRAFT";
  const selected = data?.facts.find((f) => `${f.code} ${f.period}` === slot);
  const show = (code, period) => { setTab("Facts"); choose(`${code} ${period}`); };
  const openPage = (to) => { setTab("Documents"); choose(null); setAt(to); };
  const here = (e) => e?.document_id === at?.document_id && e?.page === at?.page ? e.box : null;
  const texts = tab === "Business and risks";
  const text = texts && data?.passages.find((p) => p.id === item);
  const stored = text || selected?.current && { ...selected.current.evidence, page: selected.current.page };
  const rest = !pick && !picking && selected?.current?.evidence?.document_id === at?.document_id && at?.page !== selected?.current?.page
    && pagesOf(selected?.current).includes(at?.page) ? namesOf(selected.current) : null; // the names of a list that runs onto this page
  const viewer = at && <Viewer base={base} documents={data.documents} at={at} setAt={setAt}
    names={rest} texts={texts} box={pick ? here(pick) : here(stored)} onBack={() => { setAt(null); setPicking(false); }}
    onRead={editable ? () => run(async () => setData(await api(`${base}/documents/${at.document_id}/pages/${at.page}/ocr`, {}))) : null} busy={busy}
    onPick={picking ? texts ? pickText : pickBox : null} onLink={() => setPick({ ...at, box: null })} />;
  const count = { "Open items": data?.exceptions.filter((e) => e.blocks).length };
  const screens = [["Appraisals", "home"], ...(user.role === "VIEWER" ? [] : [["Policy rules", "shield"], ["Templates", "note"]]), ...(user.role === "ADMIN" ? [["People", "people"]] : [])];
  const turn = (t) => { setTab(t); setError(""); choose(null); };
  const signOut = () => run(async () => { await api("/logout", {}); setData(null); setMe({ needs_setup: false, user: null }); });
  const link = (name, icon, on, act, extra) => <button key={name} aria-current={on ? "page" : undefined} onClick={act}><Icon n={icon} />{name}{extra}</button>;

  return <div className="shell">
    <nav className="side" aria-label="Main">
      <button className="brand" aria-label="Attestra, all appraisals" onClick={() => go("Appraisals")}><Brand /></button>
      {screens.map(([x, n]) => link(x, n, !data && x === screen, () => go(x)))}
      {data && TABS.map(([group, tabs]) => <Fragment key={group}><h3>{group}</h3>
        {tabs.map(([t, n]) => link(t, n, t === tab, () => turn(t), count[t] > 0 && <span className="count">{count[t]}</span>))}</Fragment>)}
      <div className="me"><button title="Change password" aria-current={!data && screen === "Change password" ? "page" : undefined} onClick={() => go("Change password")}>
        <Icon n="people" /><span>{user.name}<small>{words(user.role)}</small></span></button>{link("Sign out", "out", false, signOut)}</div>
    </nav>
    <main aria-busy={busy}>
      {error && <p className="alert" role="alert">{error}</p>}
      {!data ? screen === "People" ? <Users user={user} roles={meta?.roles ?? []} run={run} busy={busy} />
        : screen === "Change password" ? <Password run={run} busy={busy} />
        : screen === "Policy rules" ? meta && <PolicyPack user={user} meta={meta} run={run} busy={busy} />
        : screen === "Templates" ? <Templates user={user} list={list} run={run} busy={busy} />
          : <Home list={list} user={user} open={open} busy={busy} go={go} /> : <>
        <header className="top"><h1>{data.company}</h1><Pill s={data.state} />
          <div className="row"><a className="button" href={`/api${base}/files/IC_Note.docx`}>Download IC Note</a><a className="button" href={`/api${base}/files/IPO_Working.xlsx`}>Download IPO Working</a></div>
          <p>Version {data.version_no}, financials {data.years.at(-1)} to {data.years[0]}, {data.policy.confirmed ? "policy rules approved" : "policy rules not approved yet"}</p></header>
        {data.is_sample && <div className="banner">Sample data. This company is fictional and its numbers are made up.</div>}
        {tab === "Overview" && <Overview data={data} user={user} go={(t) => t === "Policy rules" ? go(t) : turn(t)} />}
        {tab === "Facts" && <Facts data={data} slot={slot} setSlot={choose} viewer={viewer} review={editable && waiting(data).length > 0 ? () => review(data, null) : null}>
          {selected ? <Editor key={`${slot} ${selected.current?.version_no}`} f={selected} meta={meta} editable={editable} verifyNext={waiting(data).length > 1 ? verifyNext : null}
            documents={data.documents} pick={pick} openAt={(to, choosing) => { setAt(to); setPicking(choosing); setPick(null); }} post={post} busy={busy} />
            : <p className="muted">Select a fact to see its source, change it or verify it.</p>}
        </Facts>}
        {texts && <BusinessRisks data={data} item={text} open={(id) => { choose(null); setItem(id); }} viewer={viewer} picking={picking} pick={pick} post={post} editable={editable} busy={busy}
          openAt={(to, choosing) => { setAt(to); setPicking(choosing); setPick(null); }} />}
        {tab === "Documents" && (viewer || <Documents data={data} meta={meta} upload={upload} extract={extract} found={found}
          openAt={setAt} editable={editable} busy={busy} />)}
        {tab === "Financials" && <Financials data={data} show={show} />}
        {tab === "Policy checks" && <Policy data={data} />}
        {tab === "Open items" && <OpenItems data={data} post={post} openAt={openPage} show={show} editable={editable} busy={busy} />}
        {tab === "IC Note" && <Note data={data} post={post} editable={editable} busy={busy} />}
        {tab === "Scenario" && <Scenario base={base} data={data} run={run} busy={busy} />}
        {tab === "Review" && <Review base={base} data={data} user={user} post={post} busy={busy} />}
        {tab === "Audit trail" && <Audit audit={data.audit} facts={data.facts} />}
      </>}
    </main>
  </div>;
}
