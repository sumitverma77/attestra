export const words = (s) => s.toLowerCase().replaceAll("_", " ");

export const Pill = ({ s }) => <span className={`pill ${s}`}>{words(s)}</span>;

export const when = (t) => new Date(t).toLocaleString();
