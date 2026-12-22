import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

const union = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];
const place = ([x0, y0, x1, y1]) => ({
  left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%`,
});

/** Shows one page. With onPick, clicking a word reports its box and Shift-click extends the selection. */
export function Viewer({ base, documents, at, setAt, box, names, onPick, onLink, onRead, onBack, busy, texts }) {
  const doc = documents.find((d) => d.id === at.document_id);
  const url = `${base}/documents/${doc.id}`;
  const [page, setPage] = useState({ words: null, error: "" });
  const [hover, setHover] = useState(null);
  const [wide, setWide] = useState(false);
  const [hits, setHits] = useState(null);
  const mark = useRef(null);

  const [reads, setReads] = useState(0); // counts scans read, to fetch the new text
  const read = async () => { if (await onRead()) setReads(reads + 1); };
  useEffect(() => {
    let live = true;
    setPage({ words: null, error: "" });
    setHover(null);
    api(`${url}/pages/${at.page}`).then(
      (words) => live && setPage({ words, error: "" }), (e) => live && setPage({ words: null, error: e.message }));
    return () => { live = false; };
  }, [url, at.page, reads]);
  useEffect(() => setHits(null), [url]);
  const reveal = () => { mark.current?.scrollIntoView({ block: "nearest", inline: "nearest" }); };
  useEffect(reveal, [at.page, wide]);

  const [spots, setSpots] = useState([]); // where the names of a list are on this page
  const wanted = names?.join("\n");
  useEffect(() => {
    let live = true;
    setSpots([]);
    if (wanted) api(`${url}/pages/${at.page}/names`, { names: wanted.split("\n") }).then((found) => live && setSpots(found), () => {});
    return () => { live = false; };
  }, [url, at.page, wanted]);
  const marks = box ? [box] : spots;
  useEffect(reveal, [marks.length]);

  const go = (n) => setAt({ ...at, page: Math.min(Math.max(n, 1), doc.page_count) });
  const wordAt = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    return page.words?.find((w) => x >= w[0] && x <= w[2] && y >= w[1] && y <= w[3]) ?? null;
  };
  const click = (e) => {
    const w = wordAt(e);
    if (w && onPick) texts ? onPick(w, e.shiftKey) : onPick(e.shiftKey && box ? union(box, w) : w);
  };
  const search = async (e) => {
    e.preventDefault();
    const q = new FormData(e.target).get("q").trim();
    if (!q) return setHits(null);
    try {
      const found = await api(`${url}/search?q=${encodeURIComponent(q)}`);
      setHits({ q, found });
      if (found.length) go(found[0]);
    } catch (err) { setHits({ q, found: [], error: err.message }); }
  };

  return <section className="viewer">
    <div className="toolbar">
      <button onClick={onBack}>Back</button>
      <select aria-label="Document" value={doc.id} onChange={(e) => setAt({ document_id: e.target.value, page: 1 })}>
        {documents.map((d) => <option key={d.id} value={d.id}>{d.filename}</option>)}</select>
      <button aria-label="Previous page" disabled={at.page <= 1} onClick={() => go(at.page - 1)}>‹</button>
      <label>Page <input key={at.page} type="number" min="1" max={doc.page_count} defaultValue={at.page}
        onKeyDown={(e) => e.key === "Enter" && go(Number(e.target.value) || 1)}
        onBlur={(e) => Number(e.target.value) !== at.page && go(Number(e.target.value) || 1)} /> of {doc.page_count}</label>
      <button aria-label="Next page" disabled={at.page >= doc.page_count} onClick={() => go(at.page + 1)}>›</button>
      <button aria-pressed={wide} onClick={() => setWide(!wide)}>{wide ? "Fit" : "Zoom"}</button>
      <form onSubmit={search}><input name="q" placeholder="Find in document" aria-label="Find in document" /><button>Find</button></form>
    </div>
    {hits && <p className="hits">{hits.error ?? (hits.found.length ? `"${hits.q}" is on page` : `"${hits.q}" was not found.`)}{" "}
      {hits.found.map((n) => <button key={n} aria-pressed={n === at.page} onClick={() => go(n)}>{n}</button>)}</p>}
    {page.error && <p className="error">{page.error}</p>}
    {onPick && page.words && <p className="muted">{page.words.length
      ? texts ? "Click the first word of the text, then Shift-click the last word." : "Click the value on the page. Shift-click another word to extend the selection."
      : texts ? "This page is a scan. Read its text first." : "This page is a scan. Read its text first, or link the page and type the value."}
      {" "}{!texts && <button onClick={onLink}>Link page only</button>}</p>}
    {onRead && page.words?.length === 0 && <p><button className="primary" disabled={busy} onClick={read}>{busy ? "Reading" : "Read the text on this scan"}</button></p>}
    <div className="paper">
      <div className={onPick ? "sheet picking" : "sheet"} style={{ width: wide ? "180%" : "100%" }}
        onPointerMove={(e) => onPick && setHover(wordAt(e))} onPointerLeave={() => setHover(null)} onClick={click}>
        <img src={`/api${url}/pages/${at.page}/image`} alt={`${doc.filename}, page ${at.page}`} onLoad={reveal} draggable="false" />
        {hover && <i className="hover" style={place(hover)} />}
        {marks.map((m, i) => <i key={i} className="mark" ref={i ? null : mark} style={place(m)} />)}
      </div>
    </div>
  </section>;
}
