import { spoken, when, words } from "../components/ui.jsx";

export function Audit({ audit, facts }) {
  const labels = Object.fromEntries(facts.map((f) => [f.code, f.label]));
  return <section className="card">
    <p className={audit.intact ? "ok" : "error"}>{audit.intact ? "Hash chain intact." : "Hash chain broken: a record was altered."} {audit.events.length} events.</p>
    <table><thead><tr><th>#</th><th>When</th><th>Who</th><th>What</th><th>Hash</th></tr></thead>
      <tbody>{audit.events.toReversed().map((e) => {
        const p = JSON.parse(e.payload);
        return <tr key={e.seq}><td>{e.seq}</td><td>{when(e.created_at)}</td><td>{e.actor}</td>
          <td><span className="cap">{words(e.action)}</span><small>{[p.code && `${labels[p.code] ?? p.code}${p.period === "-" ? "" : ` ${spoken(p.period)}`}`, p.raw && `${p.raw}${p.scale && p.scale !== "UNITS" ? ` ${words(p.scale)}` : ""}`,
            p.company, p.filename, p.section && words(p.section), p.item, p.body, p.exact && `Exact text, page ${p.page}: ${p.exact}`, p.short && `Short version: ${p.short}`, p.reason].filter(Boolean).join(". ")}</small></td>
          <td><code title={e.hash}>{e.hash.slice(0, 12)}</code></td></tr>;
      })}</tbody></table>
  </section>;
}
