import { useState } from "react";
import { spoken, words } from "../components/ui.jsx";

export function Facts({ data, slot, setSlot, viewer, review, children }) {
  const [only, setOnly] = useState("All");
  const groups = {
    All: () => true, "To verify": (f) => f.current?.status === "PROPOSED", Missing: (f) => f.current ? f.current.status === "REJECTED" : !f.spare,
    Automatic: (f) => f.current?.automatic,
    "Found once": (f) => f.current?.automatic && f.current.proof?.once,
    Settled: (f) => ["VERIFIED", "NOT_APPLICABLE"].includes(f.current?.status),
  };
  const codes = new Set(data.facts.filter(groups[only]).map((f) => f.code));
  const listed = data.facts.filter((f) => codes.has(f.code));
  const sections = [...new Set(listed.map((f) => f.section))];
  const cell = (f) => {
    const key = `${f.code} ${f.period}`;
    return <button className={`fact ${f.current?.status ?? "MISSING"}`} aria-pressed={key === slot} onClick={() => setSlot(key)}
      aria-label={`${f.label} ${f.period === "-" ? "" : spoken(f.period)}, ${f.current?.display ?? "no value"}, ${words(f.current?.status ?? "MISSING")}`}>
      {f.current?.display === "Not applicable" ? "n/a" : f.current?.display ?? "Add"}</button>;
  };
  return <div className={viewer ? "split reading" : "split"}>
    {viewer || <section>
      <div className="chips">{Object.entries(groups).map(([name, test]) => <button key={name} aria-pressed={only === name} onClick={() => setOnly(name)}>
        {name} {data.facts.filter((f) => test(f) && !f.spare).length}</button>)}{review && <button className="primary" onClick={review}>Check facts one by one</button>}</div>
      <p className="legend"><i className="VERIFIED" />Verified <i className="PROPOSED" />Needs verification <i className="REJECTED" />Rejected <i className="MISSING" />Missing</p>
      {listed.length === 0 && <p className="card muted">None.</p>}
      {sections.map((s) => {
        const rows = Object.groupBy(listed.filter((f) => f.section === s), (f) => f.code);
        const columns = [...new Set(listed.filter((f) => f.section === s).map((f) => f.period))];
        if (s === "Peers") return <div className="card" key={s}><table>
          <thead><tr><th>{s}</th>{["P/E", "Diluted EPS", "Return on net worth", "Net asset value"].map((x) => <th className="num" key={x}>{x}</th>)}</tr></thead>
          <tbody>{columns.map((p) => <tr key={p}>{data.facts.filter((f) => f.section === s && f.period === p).map((f, i) => <td className={i ? "num" : "peer"} key={f.code}>{cell(f)}</td>)}</tr>)}</tbody>
        </table></div>;
        return <div className="card" key={s}><table>
          <thead><tr><th>{s}</th>{columns.map((x) => <th className="num" key={x}>{x === "-" ? "Value" : spoken(x)}</th>)}</tr></thead>
          <tbody>{Object.values(rows).map((fs) => <tr key={fs[0].code}><td>{fs[0].label}{!fs[0].critical && <small>Optional</small>}</td>
            {fs.map((f) => <td className="num" key={f.period}>{cell(f)}</td>)}</tr>)}</tbody>
        </table></div>;
      })}
    </section>}
    <aside>{children}</aside>
  </div>;
}
