/** A File is sent as is, any other body as JSON. Without a body it is a GET. */
export async function api(path, body) {
  const file = body instanceof Blob;
  const r = await fetch(`/api${path}`, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": file ? "application/octet-stream" : "application/json" },
    body: file ? body : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = new Error(typeof data.detail === "string" ? data.detail : data.detail?.[0]?.msg ?? `Request failed (${r.status})`);
    e.status = r.status;
    throw e;
  }
  return data;
}
