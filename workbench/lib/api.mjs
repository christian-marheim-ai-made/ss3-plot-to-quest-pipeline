// The page's door to workbench/server.py. A refusal (HTTP 422) comes back as {refused}, never thrown.
export async function get(path) {
  const r = await fetch(path, {cache: "no-store"});
  return r.json();
}

export async function post(path, body) {
  const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  return r.json();
}

export const $ = id => document.getElementById(id);
export const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

export function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key) || "";
    localStorage.setItem(key, value);
  } catch (e) { /* private window: the page still works, it just forgets */ }
  return value;
}

export function nav(on) {
  return `<nav><a href="prose.html" class="${on === "prose" ? "on" : ""}">Prose</a><a href="runner.html" class="${on === "runner" ? "on" : ""}">Runner</a></nav>`;
}
