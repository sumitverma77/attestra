import { useEffect, useState } from "react";
import { Icon, Meter, Pill, spoken, words } from "../components/ui.jsx";
import { pagesOf } from "../spread.js";

const EMPTY = { raw: "", scale: "", source: "", page: "", row_label: "", column_header: "", document_id: null, box: null };

export function Editor({ f, meta, editable, verifyNext, documents, pick, openAt, post, busy }) {
  const c = f.current;
  const proposal = meta?.own.includes(f.code); // the bank's own judgement: a reason, not a source page
  const amount = f.unit === "INR";
  const passed = c?.confidence?.filter((x) => x.ok).length;
  const yearly = f.period.startsWith("FY");
  const options = meta?.choices[f.unit];
  const [v, setV] = useState(() => ({
    ...EMPTY, scale: amount ? "" : "UNITS", ...(c && c.status !== "NOT_APPLICABLE" && { ...Object.fromEntries(Object.keys(EMPTY).map((k) => [k, c[k] ?? EMPTY[k]])), ...c.evidence }), reason: "",
  }));
  const [open, setOpen] = useState(!c || c.missing_citation.length > 0);
  const [rejection, setRejection] = useState("");
  const [why, setWhy] = useState("");
  const [second, setSecond] = useState(false); // recording another source instead of correcting the value
  const comparable = c && !proposal && ["PROPOSED", "VERIFIED"].includes(c.status);
  const calculated = c?.row_label.startsWith("Calculated: ") && !c.evidence?.box; // a sum, so no single figure on the page matches
  const applies = c?.status !== "NOT_APPLICABLE";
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
    const { reason, ...cited } = { ...v, code: f.code, period: f.period, page: v.page ? Number(v.page) : null };
    post(second ? "/second-sources" : "/facts", second ? cited : { ...cited, reason, base_version: c?.version_no ?? 0 });
  };
  const mode = (other) => { setSecond(other); setV({ ...EMPTY, scale: amount ? "" : "UNITS", reason: "", ...(!other && Object.fromEntries(Object.keys(EMPTY).map((k) => [k, c[k] ?? EMPTY[k]])), !other && c.evidence) }); };
  const decide = (verified) => post(`/facts/${c.id}/decision`, { verified, reason: rejection });
  const find = () => openAt({ document_id: v.document_id ?? documents[0].id, page: Number(v.document_id && v.page) || 1 }, true);

  return <>
    <h2>{f.label}{f.period !== "-" && `, ${spoken(f.period)}`}</h2>
    {c && <>
      <p className="big">{c.display} <Pill s={c.status} /></p>
      {c.warning && <p className="error" role="alert">{c.warning}</p>}
      <dl>
        {applies && <><dt>As printed</dt><dd>{c.raw}{c.scale !== "UNITS" && ` (${words(c.scale)})`}</dd></>}
        {!proposal && applies && <><dt>Source</dt><dd>{c.source || "Not given"}{c.page && `, page ${c.page}`}</dd>
          <dt>Page check</dt><dd className={c.evidence?.box ? "ok" : ""}>{!c.evidence ? "Typed reference, no file" : c.evidence.box
            ? (c.scanned ? "Matched on text read from a scan. Check by eye." : "Matched on the page") : calculated ? "Calculated. The source does not print this total, so check the figures added below." : "Page linked, not matched. Check by eye."}</dd>
          <dt>{calculated ? "Calculation" : "Row"}</dt><dd>{(calculated ? c.row_label.slice(12) : c.row_label) || "Not given"}</dd>
          {yearly && <><dt>Column</dt><dd>{c.column_header || "Not given"}</dd></>}</>}
        {!applies && c.evidence && <><dt>Source</dt><dd>{c.source}, page {c.page}</dd></>}
        {c.reason && <><dt>Reason</dt><dd>{c.reason}</dd></>}
        <dt>Version</dt><dd>{c.version_no}, by {c.actor}</dd>
      </dl>
      {c.proof && applies && <><h3>{c.automatic && c.status === "VERIFIED" ? "Approved automatically" : c.status === "VERIFIED" ? "Confirmed by the documents" : "Why a person checks this"}</h3>
        <ul className="proof">{c.proof.confirmed.map((x) => <li key={x}><Icon n="check" />{x}</li>)}
          {c.proof.once && <li>Found only once in the documents. Nothing contradicts it, and nothing else confirms it.</li>}
          {c.status === "PROPOSED" && c.proof.doubts.map((x) => <li key={x} className="error"><Icon n="alert" />{x}</li>)}</ul>
        {c.automatic && c.status === "VERIFIED" && editable && <p className="muted">You can still change it below. A changed value is checked by a person.</p>}</>}
      {c.confidence && <><h3>Source confidence: {passed} of {c.confidence.length} checks</h3>
        <Meter value={passed / c.confidence.length} label="Source checks passed" />
        <ul className="proof">{c.confidence.map((x) => <li key={x.text} className={x.ok ? "" : "error"}><Icon n={x.ok ? "check" : "alert"} />{!x.ok && "Not met: "}{x.text}</li>)}</ul></>}
      {c.evidence && (pagesOf(c).length ? <div className="row">{pagesOf(c).map((n) => <button key={n} onClick={() => openAt({ document_id: c.evidence.document_id, page: n }, false)}>Show on page {n}</button>)}</div>
        : <button onClick={() => openAt({ document_id: c.evidence.document_id, page: c.page }, false)}>Show on page</button>)}
      {editable && c.status === "PROPOSED" && <div className="decide">
        {c.missing_citation.length > 0 && <p className="error">Add before verifying: {c.missing_citation.join(", ")}.</p>}
        <button className="primary" disabled={busy || c.missing_citation.length > 0} onClick={() => verifyNext ? verifyNext(c.id) : decide(true)}>{verifyNext ? "Verify and open next" : "Verify"}</button>
        <label>Reason, if rejecting<input value={rejection} onChange={(e) => setRejection(e.target.value)} /></label>
        <button disabled={busy || !rejection.trim()} onClick={() => decide(false)}>Reject</button>
      </div>}
    </>}
    {editable && <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{c ? "Change or compare" : "Add a value"}</summary>
      <form onSubmit={save}>
        {comparable && <fieldset><label className="check"><input type="radio" checked={!second} onChange={() => mode(false)} />Correct this value</label>
          <label className="check"><input type="radio" checked={second} onChange={() => mode(true)} />Record another source</label></fieldset>}
        {!proposal && (documents.length ? <button type="button" onClick={find}>Pick from a document</button>
          : <p className="muted">Upload a PDF in the Documents tab to pick the value from its page.</p>)}
        <label>Value as printed{options
          ? <select value={v.raw} onChange={set("raw")} required><option value="">Choose</option>{options.map((o) => <option key={o}>{o}</option>)}</select>
          : <input value={v.raw} onChange={set("raw")} required maxLength="1000" />}</label>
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
        {(c || proposal) && !second && <label>Reason{c && " for the change"}<input value={v.reason} onChange={set("reason")} required maxLength="2000" /></label>}
        <button disabled={busy}>{second ? "Compare with the current value" : c ? "Save new version" : "Save"}</button>
      </form>
    </details>}
    {editable && !proposal && applies && <details>
      <summary>Does not apply</summary>
      <form onSubmit={(e) => { e.preventDefault(); post("/facts/not-applicable", { code: f.code, period: f.period, base_version: c?.version_no ?? 0, reason: why }); }}>
        <label>Why this does not apply<input value={why} onChange={(e) => setWhy(e.target.value)} required maxLength="2000" /></label>
        {f.code === "CAP.LOCKED_IN_SHARES" && <p className="muted">Use this when no holder outside the promoter group is locked in. It is then counted as zero, and the checker confirms it.</p>}
        {f.code === "ISSUE.FRESH_AMOUNT" && <p className="muted">Use this when the whole issue is an offer for sale. It is then counted as zero, and the checker confirms it.</p>}
        <button disabled={busy}>Mark as not applicable</button>
      </form>
    </details>}
  </>;
}
