export const words = (s) => s.toLowerCase().replaceAll("_", " ");

/** A period as people write it: FY2026, or Peer 2. */
export const spoken = (p) => p.replace("PEER", "Peer ");

export const Pill = ({ s }) => <span className={`pill ${s}`}>{words(s)}</span>;

export const when = (t) => new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

const PATHS = {
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM9 12l2 2 4-4",
  people: "M9 11a4 4 0 100-8 4 4 0 000 8zM2 21c0-4 3-6 7-6s7 2 7 6M16 4a4 4 0 010 7M18 15c2.5.7 4 2.6 4 6",
  home: "M3 11l9-8 9 8M5 10v10h14V10M10 20v-6h4v6",
  file: "M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h7",
  check: "M4 12l5 5L20 6",
  list: "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
  chart: "M4 20h16M7 16v-5M12 16V5M17 16V9",
  alert: "M12 4l9 16H3zM12 10v4M12 17h.01",
  sliders: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4",
  note: "M4 20l1-5L16 4l4 4L9 19zM14 6l4 4",
  send: "M4 12l16-8-6 16-3-7z",
  clock: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2",
  upload: "M12 16V4M7 9l5-5 5 5M4 16v4h16v-4",
  download: "M12 4v12M7 11l5 5 5-5M4 20h16",
  out: "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
};
export const Icon = ({ n }) => <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[n]} /></svg>;

export const Brand = () => <span className="logo"><i><Icon n="check" /></i>Attestra</span>;

/** A share from 0 to 1. Anything above 1 fills the bar. */
export const Meter = ({ value, label, tone = "" }) => <span className={`meter ${tone}`} role="img" aria-label={label}>
  <i style={{ width: `${Math.min(Math.max(value, 0), 1) * 100}%` }} /></span>;

export const Tile = ({ label, value, sub, share, tone }) => <div className="tile"><span>{label}</span><b>{value}</b>
  {share !== undefined && <Meter value={share} label={`${label}: ${value}`} tone={tone} />}<small>{sub}</small></div>;

/** One measure over the years, oldest first. Every bar carries its value. */
function Bars({ title, unit, rows }) {
  const shown = rows.filter((r) => r.value !== null).map((r) => r.value);
  const top = Math.max(0, ...shown), low = Math.min(0, ...shown), span = top - low || 1;
  const bar = (r) => {
    const size = Math.abs(r.value) / span * 100, [side, from] = r.value < 0 ? ["top", top / span * 100] : ["bottom", -low / span * 100];
    return <><i className={r.value < 0 ? "below" : ""} style={{ [side]: `${from}%`, height: `${size}%` }} />
      <b style={{ [side]: `calc(${from + size}% + 2px)` }}>{r.text}</b></>;
  };
  return <figure className="bars"><figcaption>{title} <small>{unit}</small></figcaption>
    <div className="plot">{rows.map((r) => <div key={r.x} title={`${title}, ${r.x}: ${r.text ?? "not ready"}`}>
      <div className="track">{r.value === null ? <em>Not ready</em> : bar(r)}</div><span>{r.x}</span></div>)}</div></figure>;
}

/** Revenue, EBITDA and profit, from verified values only. */
export function Trends({ data }) {
  const years = data.years.toReversed();
  const row = (x, value, text) => ({ x, value, text: text?.replace("₹", "").replace(" cr", "").replace(/\.00$/, "") });
  const fact = (code) => years.map((x) => {
    const f = data.facts.find((i) => i.code === code && i.period === x)?.current;
    return row(x, f?.status === "VERIFIED" ? f.number : null, f?.display);
  });
  const ebitda = years.map((x) => {
    const r = data.results.find((i) => i.code === "EBITDA" && i.period === x);
    return row(x, r?.value ?? null, r?.display);
  });
  return <div className="trends"><Bars title="Revenue" unit="₹ crore" rows={fact("FIN.REV_OPS")} />
    <Bars title="EBITDA" unit="₹ crore" rows={ebitda} /><Bars title="Profit after tax" unit="₹ crore" rows={fact("FIN.PAT")} /></div>;
}
