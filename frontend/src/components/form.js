// The named values of a submitted form.
export const fields = (e) => { e.preventDefault(); return Object.fromEntries(new FormData(e.target)); };
