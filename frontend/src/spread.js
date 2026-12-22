/** A list of names can run over two pages. The value keeps the place on its first page; its row label, such as
 *  "7 on page 101, 2 on page 102", says where the rest are, and the names are found again on those pages. */
export function pagesOf(value) {
  const pages = [...(value?.row_label ?? "").matchAll(/\d+ on page (\d+)/g)].map((m) => Number(m[1]));
  return pages.length > 1 && pages[0] === value.page ? pages : [];
}

export const namesOf = (value) => value.raw.replace(/ \(\d+ tied\)$/, "").split(value.raw.includes(";") ? ";" : ",").map((n) => n.trim()).filter(Boolean);
