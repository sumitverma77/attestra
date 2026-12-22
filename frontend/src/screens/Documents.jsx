import { useState } from "react";
import { Icon, when, words } from "../components/ui.jsx";

export function Documents({ data, meta, upload, extract, found, openAt, editable, busy }) {
  const [kind, setKind] = useState(meta?.kinds[0]);
  const dated = meta?.dated_kinds.includes(kind), internal = meta?.internal_kinds.includes(kind);
  const send = async (e) => {
    e.preventDefault();
    const form = e.target, f = new FormData(form);
    const taken = f.get("as_of");
    if (await upload(f.get("file"), { kind, owner: f.get("owner"), edition: f.get("edition"), level: f.get("level"),
      ...(taken && { as_of: new Date(taken).toISOString() }) })) { form.reset(); setKind(meta.kinds[0]); }
  };
  return <div className="home">
    <section>
      {data.documents.map((d) => <article className="card doc" key={d.id}><Icon n="file" /><div>
        <h2>{d.filename}</h2><small>{d.kind}, {d.page_count} {d.page_count === 1 ? "page" : "pages"}</small>
        <dl>
          <div><dt>Source owner</dt><dd>{d.owner || "Not given"}</dd></div><div><dt>Version or date</dt><dd>{d.edition || "Not given"}</dd></div>
          <div><dt>Confidentiality</dt><dd className="cap">{words(d.confidentiality)}</dd></div>
          {d.as_of && <div><dt>Data taken</dt><dd>{when(d.as_of)}</dd></div>}
          <div><dt>Uploaded</dt><dd>{when(d.created_at)} by {d.actor}</dd></div><div><dt>Checksum (SHA-256)</dt><dd><code title={d.sha256}>{d.sha256.slice(0, 16)}</code></dd></div>
        </dl>
        <div className="row"><button onClick={() => openAt({ document_id: d.id, page: 1 })}>Open</button>
          {editable && <><button className="primary" disabled={busy} onClick={() => extract(d, "find")}>{busy ? "Working" : "Find facts in tables"}</button>
            {!d.internal && <button disabled={busy} onClick={() => extract(d, "extract")}>Find facts with AI</button>}</>}</div></div></article>)}
      {data.documents.length === 0 && <p className="muted">No documents yet.</p>}
      {editable && data.documents.length > 0 && <p className="muted">"Find facts in tables" reads the document on this machine and looks for known row labels and the standard wording of offer documents. It also lists the business overview, strategies and every numbered risk under Business and risks. A long prospectus can take a minute. "Find facts with AI" needs an API key and sends text from the likely pages to the Claude AI service, so it is for public documents only. Either way, a person must verify every suggestion.</p>}
      {found && <div className="panel" role="status"><b>{found.filename}</b>: {found.added} added,{found.approved > 0 && <b> {found.approved} approved automatically,</b>}{found.withdrawn > 0 && ` ${found.withdrawn} sent back to a person because this document differs,`} {found.second_source} recorded as a second source, {found.same} already present.{found.texts > 0 && ` ${found.texts} texts are listed under Business and risks.`}{found.chosen > 0 && ` ${found.chosen} of them were chosen for the note. Check the choice there.`}
        {found.skipped.length > 0 && <details><summary>{found.skipped.length} left out, with reasons</summary><ul>{found.skipped.map((x) => <li key={x}>{x}</li>)}</ul></details>}</div>}
    </section>
    {editable && <form onSubmit={send}>
      <h2>Upload a PDF</h2>
      <label>File<input name="file" type="file" accept="application/pdf,.pdf" required /></label>
      <label>Type<select value={kind} onChange={(e) => setKind(e.target.value)}>{meta?.kinds.map((k) => <option key={k}>{k}</option>)}</select></label>
      {dated && <label>Taken at<input name="as_of" type="datetime-local" required /></label>}
      <label>Source owner<input name="owner" maxLength="200" placeholder="Such as the lead manager" /></label>
      <label>Version or date on the document<input name="edition" maxLength="100" /></label>
      <label>Confidentiality<select name="level" key={kind}>{meta?.levels.filter((l) => !(internal && l === "PUBLIC")).map((l) => <option key={l} value={l}>{words(l)}</option>)}</select></label>
      <button className="primary" disabled={busy}>{busy ? "Working" : "Upload"}</button>
      <p className="muted">Up to 80 MB. The file is kept in the app's database.</p>
    </form>}
  </div>;
}
