import { Icon, Meter, Pill, Tile, when } from "../components/ui.jsx";

export function Home({ list, user, open, busy, go }) {
  const create = (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    open("/appraisals", { company: f.get("company"), latest_fy: Number(f.get("fy")) });
  };
  const maker = user.role === "MAKER", viewer = user.role === "VIEWER";
  const inState = (s) => list.filter((a) => a.state === s).length;
  const left = (a) => a.failed ? `${a.failed} policy ${a.failed === 1 ? "check" : "checks"} failed` : a.blocking ? `${a.blocking} open ${a.blocking === 1 ? "item" : "items"}` : "Nothing open";
  return <>
    <header className="top"><h1>{viewer ? "Approved notes" : "IPO appraisals"}</h1>
      {maker && <div className="row"><button disabled={busy} onClick={() => open("/sample", {})}>Create sample appraisal</button></div>}
      <p>{viewer ? "Notes a checker has approved." : "Figures traced to their page, limits tested, and people making every decision."}</p></header>
    {user.role === "ADMIN" && <div className="hero"><div><small>Administrator</small><h2>You manage people, not appraisals</h2>
      <p>Makers create appraisals, checkers approve them, and two compliance officers set the policy rules.</p></div>
      <button className="primary" onClick={() => go("People")}>Open People</button></div>}
    {!viewer && <div className="tiles"><Tile label="Appraisals" value={list.length} sub="In total" /><Tile label="In draft" value={inState("DRAFT")} sub="With the maker" />
      <Tile label="In review" value={inState("SUBMITTED")} sub="With the checker" /><Tile label="Approved" value={inState("APPROVED")} sub="Final files stored" /></div>}
    <div className={maker ? "home" : ""}>
      <section>
        {list.length === 0 && <p className="card muted">{maker ? "None yet. Create the sample to see how it works, or start a new one."
          : viewer ? "None yet." : "None yet. A person with the maker role creates appraisals."}</p>}
        <ul className="deals">{list.map((a) => <li key={a.id}>{viewer
          ? <a className="button deal" href={`/api/appraisals/${a.id}/files/IC_Note.docx`}><span className="name">{a.company}<Icon n="download" /></span><small>Download the approved IC Note (Word)</small></a>
          : <button className="deal" onClick={() => open(`/appraisals/${a.id}`)}><span className="name">{a.company} <Pill s={a.state} /></span>
            <small>FY{a.latest_fy}, created {when(a.created_at)}</small>
            {a.total && <><Meter value={a.settled / a.total} label={`${a.settled} of ${a.total} facts settled`} />
              <span><small>{a.settled} of {a.total} facts settled</small><small className={a.failed ? "error" : ""}>{left(a)}</small></span></>}</button>}</li>)}</ul>
      </section>
      {maker && <form onSubmit={create}>
        <h2>New appraisal</h2>
        <label>Company<input name="company" required maxLength="200" /></label>
        <label>Latest audited year (FY)<input name="fy" type="number" min="2000" max="2100" defaultValue="2026" required /></label>
        <button className="primary" disabled={busy}>Create</button>
      </form>}
    </div>
  </>;
}
