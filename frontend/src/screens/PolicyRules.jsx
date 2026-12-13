import { useEffect, useState } from "react";
import { api } from "../api.js";
import { fields } from "../components/form.js";

const PERCENT = ["R4", "R5", "R7", "L1", "L2", "L3", "L4"], YEARS = ["R3", "R8", "R10"], AMOUNT = ["R2", "R6"];
const unit = (id) => PERCENT.includes(id) ? "%" : YEARS.includes(id) ? "years" : AMOUNT.includes(id) ? "₹ crore" : "";
const by = (id) => PERCENT.includes(id) ? -2 : AMOUNT.includes(id) ? 7 : 0;
const shown = (id, t) => t == null ? "" : ["SAME", "NO"].includes(t) ? t.toLowerCase() : shift(t, -by(id));
const stored = (id, text) => /^\d/.test(text.trim()) ? shift(text, by(id)) : text.trim();
const BASE = { L1: "of net worth", L2: "of net worth", L3: "of capital and reserves", L4: "of net worth" };
// Shift the decimal point in text, so the stored threshold is exact
const shift = (text, by) => {
  const [whole, part = ""] = text.trim().split(".");
  const digits = `${"0".repeat(Math.max(0, -by))}${whole}${part}${"0".repeat(Math.max(0, by))}`;
  const at = digits.length - part.length - Math.max(0, by) + by;
  return `${digits.slice(0, at)}.${digits.slice(at)}`.replace(/^0+(?=\d)/, "").replace(/\.?0*$/, "") || "0";
};

export function PolicyPack({ user, meta, run, busy }) {
  const [p, setP] = useState(null);
  const [file, setFile] = useState(null); // rules read from a file, waiting to be checked and saved
  useEffect(() => { run(async () => setP(await api("/policy"))); }, []);
  if (!p) return null;
  const compliance = user.role === "COMPLIANCE";
  const rules = Object.fromEntries(Object.entries(p.current.rules).map(([id, r]) => [id, { ...r, ...file?.rules[id] }]));
  const load = (e) => {
    const chosen = e.target.files[0];
    if (chosen) run(async () => {
      let got;
      try { got = JSON.parse(await chosen.text()); } catch { throw new Error("This is not a rules file."); }
      if (!got?.rules) throw new Error("This is not a rules file.");
      setFile({ rules: got.rules, reason: got.reason ?? "", at: Date.now() });
    });
  };
  const propose = (e) => {
    const f = fields(e);
    const sent = Object.fromEntries(Object.entries(p.current.rules).map(([id, r]) => [id, {
      title: f[`${id}.title`], clause: f[`${id}.clause`], ...(r.grade && { grade: f[`${id}.grade`] }),
      ...(f[`${id}.threshold`] && { threshold: stored(id, f[`${id}.threshold`]) }),
      ...(f[`${id}.tech`] && { tech: f[`${id}.tech`] }), sme: stored(id, f[`${id}.sme`]),
    }]));
    run(async () => setP(await api("/policy", { rules: sent, reason: f.reason })));
  };
  return <section>
    <header className="top"><h1>Policy rules</h1><p>In force: <b>{p.current.name} {p.current.version}</b>{p.current.confirmed ? `, approved by ${p.current.approver}` : ". Not approved yet, so no appraisal can be submitted."}</p></header>
    {p.versions.map((v) => <div className="item card" key={v.id}>
      <div><b>{v.version}</b> written by {v.author}. {v.reason}
        {!v.confirmed && <ul>{Object.entries(v.rules).map(([id, r]) => <li key={id}>{id} {r.title}. {r.clause}
          {r.grade && `. Floor ${r.grade}`}{r.threshold && `. Threshold ${[shown(id, r.threshold), unit(id), BASE[id]].filter(Boolean).join(" ")}`}{r.tech && `, tech-led ${r.tech} years`}{r.sme && `. SME: ${shown(id, r.sme)}`}</li>)}</ul>}
        <small>{v.confirmed ? `Approved by ${v.approver}` : "Waiting for a second compliance officer"}</small></div>
      {!v.confirmed && compliance && v.author !== user.name && <button className="primary" disabled={busy}
        onClick={() => run(async () => setP(await api(`/policy/${v.id}/approve`, {})))}>Approve</button>}
    </div>)}
    {compliance ? <form className="card" onSubmit={propose} key={`${p.current.id}${file?.at ?? ""}`}>
      <h2>Write a new version</h2>
      <p className="muted">Copy the clause numbers and limits from the Investment Policy. A different compliance officer must approve the version before it applies. Under SME write <b>same</b>, <b>no</b> if the rule does not apply to SME issues, or the SME figure.</p>
      <label>Fill the form from a rules file<input type="file" accept=".json,application/json" onChange={load} /></label>
      <table className="rules-form"><thead><tr><th>Rule</th><th>Requirement</th><th>Policy clause</th><th>Threshold</th><th>SME</th></tr></thead>
        <tbody>{Object.entries(rules).map(([id, r]) => <tr key={id}><td>{id}</td>
          <td><input aria-label={`${id} requirement`} name={`${id}.title`} defaultValue={r.title} required /></td>
          <td><input aria-label={`${id} clause`} name={`${id}.clause`} defaultValue={r.clause ?? ""} required /></td>
          <td>{id === "R1" ? <select aria-label="R1 rating floor" name="R1.grade" defaultValue={r.grade}>{meta.ratings.map((g) => <option key={g}>{g}</option>)}</select>
            : !unit(id) ? <span className="muted">None</span>
              : <label className="unit"><input aria-label={`${id} threshold`} name={`${id}.threshold`} inputMode="decimal" pattern="\d+(\.\d+)?" defaultValue={shown(id, r.threshold)} required />
                {unit(id)} {BASE[id]}</label>}
            {id === "R3" && <label className="unit"><input aria-label="R3 years for tech-led companies" name="R3.tech" inputMode="numeric" pattern="[123]" defaultValue={r.tech ?? ""} />years if tech-led</label>}</td>
          <td><input aria-label={`${id} for SME issues`} name={`${id}.sme`} defaultValue={shown(id, r.sme)} required maxLength="20" /></td></tr>)}</tbody></table>
      <label>Source of these rules, or reason for the change<input name="reason" required maxLength="2000" defaultValue={file?.reason ?? ""} /></label>
      <button className="primary" disabled={busy}>Save for approval</button>
    </form> : <p className="muted">Compliance officers write and approve these rules.</p>}
  </section>;
}
