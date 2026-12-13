import { useState } from "react";
import { Trends, spoken, words } from "../components/ui.jsx";

export function Financials({ data, show }) {
  const [key, setKey] = useState(null);
  const id = (r) => `${r.code} ${r.period} ${r.case}`;
  const picked = data.results.find((r) => id(r) === key);
  const cell = (r) => r ? <button className={`fact calc ${r.status}`} aria-pressed={id(r) === key} onClick={() => setKey(id(r))}>
    {r.display ?? ({ NOT_MEANINGFUL: "n.m.", DIV_BY_ZERO: "n.m.", MISSING_INPUT: "Missing" }[r.status] ?? "Blocked")}</button> : <span className="muted">n/a</span>;
  const table = (title, rows, heads, find) => <div className="card"><table>
    <thead><tr><th>{title}</th>{heads.map((h) => <th className="num" key={h}>{h}</th>)}</tr></thead>
    <tbody>{Object.values(Object.groupBy(rows, (r) => r.code)).map((rs) => <tr key={rs[0].code}><td>{rs[0].label}</td>
      {heads.map((h) => <td className="num" key={h}>{cell(rs.find((r) => find(r, h)))}</td>)}</tr>)}</tbody>
  </table></div>;
  return <div className="split">
    <section>
      <div className="card"><h2>Three-year performance</h2><Trends data={data} /></div>
      {table("Financial analysis", data.results.filter((r) => ["YEAR", "GROWTH"].includes(r.scope)), data.years, (r, h) => r.period === h)}
      {table("Valuation and holding", data.results.filter((r) => r.scope === "CASE"), ["Lower band", "Upper band"],
        (r, h) => h.toUpperCase().startsWith(r.case))}
      {table("Growth, peers and allotment", data.results.filter((r) => r.scope === "ONCE" && !r.code.startsWith("ANCHOR")), ["Value"], () => true)}
      {table("Anchor allocation", data.results.filter((r) => r.code.startsWith("ANCHOR")), ["Value"], () => true)}
    </section>
    <aside>{picked ? <>
      <h2>{picked.label}</h2>
      <p className="big">{picked.display ?? words(picked.status)}</p>
      {picked.detail && <p className={picked.status === "OK" ? "muted" : "error"}>{picked.detail}</p>}
      <p><code>{picked.expr}</code></p>
      {picked.note && <p className="muted">{picked.note}</p>}
      <h3>Inputs</h3>
      <ul className="list">{picked.inputs.map((i) => {
        const from = i.kind === "fact" ? data.facts.find((f) => f.code === i.code && f.period === i.period)
          : data.results.find((r) => r.code === i.code && r.period === i.period && r.case === i.case);
        const value = i.kind === "fact" ? from.current?.display : from.display;
        return <li key={`${i.name} ${i.period}`}><button onClick={() => i.kind === "fact" ? show(i.code, i.period) : setKey(id(from))}>
          <b>{i.name}: {value ?? "no value"}</b><span>{from.label}{i.period !== "-" && `, ${spoken(i.period)}`} ({i.kind === "fact" ? "open source" : "open calculation"})</span></button></li>;
      })}</ul></> : <p className="muted">Select a number to see its formula and inputs.</p>}</aside>
  </div>;
}
