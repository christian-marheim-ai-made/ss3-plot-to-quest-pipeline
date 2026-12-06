// The workbench's view-models: pure functions over the server's JSON, tested by tests/run.mjs. No DOM here.

export const VERDICTS = ["approve", "change", "reject"];

// A take's script as display rows, in order: the speaker, spoken lines, actions, macros, options with where they lead.
export function scriptRows(parsed) {
  if (!parsed) return [];
  const rows = [{kind: "speaker", text: parsed.speaker || ""}];
  for (const m of parsed.pre || []) rows.push({kind: "macro", text: macroText(m)});
  (parsed.nodes || []).forEach((node, k) => {
    rows.push({kind: "node", text: `node ${k + 1}`, line: node.line_no});
    for (const c of node.cursive || []) rows.push({kind: "act", text: c});
    for (const l of node.lines || []) rows.push({kind: "say", text: l});
    for (const m of node.macros || []) rows.push({kind: "macro", text: macroText(m)});
    for (const o of node.options || []) {
      const then = (o.then || []).map(t => t.say !== undefined ? `"${t.say}"` : macroText(t)).join(" ");
      rows.push({kind: "opt", n: o.n, text: unquote(o.text), then});
    }
  });
  return rows;
}

// A macro as the owner writes it (SCRIPT-FORMAT §2): the parser keeps only the argument groups, so the units, quotes
// and words between them are put back here. '#free: text#' carries its text as one string.
const MACRO_FORMS = {
  status: a => `"${a[0]}"`, trigger: a => `${a[0]}{${a[1] || ""}}`, give: a => `${a[0]} x${a[1]}`, take: a => `${a[0]} x${a[1]}`,
  break: a => `${a[0]}s`, bark: a => `${a[0]} "${a[1]}" at ${a[2]}m`, move: a => `${a[0]} to ${a[1]}`,
};

export function macroText(m) {
  if (m.macro === "free") return `#free: ${Array.isArray(m.args) ? m.args.join(" ") : String(m.args || "")}#`;
  const a = Array.isArray(m.args) ? m.args : [m.args].filter(x => x !== undefined && x !== "");
  if (!a.length) return `#${m.macro}#`;
  return `#${m.macro} ${MACRO_FORMS[m.macro] ? MACRO_FORMS[m.macro](a) : a.join(" ")}#`;
}

export function unquote(s) {
  return String(s || "").trim().replace(/^"(.*)"$/, "$1");
}

// What gate a conversation is at, in the owner's words.
export function convState(c) {
  const g1 = c.gate1 && c.gate1.verdict;
  if (c.approved_missing) return {cls: "bad", text: `approved take ${c.approved_missing} is gone`};
  if (c.approved && g1 !== "approve") return {cls: "chg", text: `approved: ${c.approved} · scene: ${g1 || "not approved"}`};
  if (c.approved) return {cls: "ok", text: `approved: ${c.approved}`};
  if (g1 === "approve") {
    const cyd = (c.takes || []).filter(t => t.take.startsWith("cydonia")).length;
    return {cls: "busy", text: cyd ? `${cyd} Cydonia take${cyd > 1 ? "s" : ""} to judge` : "scene approved: write it"};
  }
  if (g1) return {cls: "chg", text: `scene: ${g1}`};
  return {cls: "", text: "scene to approve"};
}

// The same rule the server enforces, so the page can say it before posting.
export function takeVerdictProblem(verdict, tags, take) {
  if (!VERDICTS.includes(verdict)) return "pick approve, change or reject";
  if (verdict !== "approve" && !(tags || []).length) return "a change or reject needs at least one tag";
  if (verdict === "approve" && (!take || !take.parsed || (take.parsed.refused || []).length))
    return "this take does not parse; it cannot go to the bank";
  return "";
}

export function writeProblem(conv, gpuGo, job) {
  if (!conv || !conv.gate1 || conv.gate1.verdict !== "approve") return "approve the described scene first (gate 1)";
  if (!String(gpuGo || "").trim()) return "type your GPU go first";
  if (job) return `a Prose job is running (${job.conv} ${job.take})`;
  return "";
}

// Problems and flags of a parsed take, as short lines for the page.
export function takeNotes(take) {
  const p = take && take.parsed;
  if (take && take.error) return {refused: [`the job failed: ${take.error}`], flags: []};
  if (!p) return {refused: ["no answer (empty)"], flags: []};
  return {
    refused: (p.refused || []).map(r => (r.line ? `line ${r.line}: ` : "") + (r.detail || JSON.stringify(r))),
    flags: (p.flags || []).map(f => Array.isArray(f) ? f.join(" ") : String(f)),
  };
}

// A take with no text (a failed job, an empty answer) has nothing to judge: the page shows why instead of the buttons.
export function canJudge(take) {
  return !!String((take && take.text) || "").trim();
}

// The queue chip: our own job first, then what kind of writer this server has, then Story Loom's own state.
export function queueChip(st) {
  const l = (st && st.loom) || {}, job = st && st.job;
  if (job) return {cls: "busy", text: `writing ${job.conv} ${job.take} since ${job.since}`};
  if (st && st.mock_writer) return {cls: "chg", text: "mock writer (no model)"};
  if (l.loom === "down") return {cls: "bad", text: "Story Loom down"};
  if (l.queued || l.running) return {cls: "busy", text: "Story Loom busy (another job)"};
  if (l.loom === "up") return {cls: "ok", text: "queue idle"};
  return {cls: "", text: "queue …"};
}

// The line beside the Write button: a note the owner must read (a refusal, a start) stays until he moves on.
export function writeLine(problem, note) {
  return note || problem || "";
}

// The job the page started (or found running after a reload) has ended: reload the takes.
export function jobLanded(watching, job) {
  return !!watching && (!job || job.conv !== watching.conv || job.take !== watching.take);
}

// A verdict being picked belongs to one take of one conversation of one run.
export function pickKey(run, conv, take) {
  return `${run}|${conv}|${take}`;
}

// Words typed and not saved yet win over the saved words on every redraw (a tag click redraws the page).
export function draftOf(drafts, key, saved) {
  return (drafts || {})[key] ?? saved ?? "";
}

export function pickOf(picks, key, saved) {
  return (picks || {})[key] || {verdict: (saved && saved.verdict) || "", tags: [...((saved && saved.tags) || [])]};
}

// The step's gate: S-STEP's statuses, direction, trigger and effects, as rows the owner reads.
const EFFECTS = ["give", "take", "standing", "regard"], STEP_FLAGS = ["break", "bark", "move", "free", "goto", "end"];

export function stepRows(step) {
  const ms = (step && step.macros) || [];
  const rows = [{label: "status", text: `${step.status_before || "—"} → ${step.status_after || "—"}`}];
  for (const m of ms.filter(m => m.macro === "direction")) rows.push({label: "direction", text: `${m.args[0]} ${m.args[1]}`});
  for (const m of ms.filter(m => m.macro === "trigger")) rows.push({label: "trigger", text: `${m.args[0]}{${m.args[1] || ""}}`});
  for (const m of ms.filter(m => EFFECTS.includes(m.macro))) rows.push({label: "effect", text: macroText(m)});
  for (const m of ms.filter(m => STEP_FLAGS.includes(m.macro))) rows.push({label: "flag", text: macroText(m)});
  rows.push({label: "conversation", text: step.scene ? `${step.scene} speaks` : step.scene === "" ? "none (NO SCENE)" : "none (S-STEP wrote no SCENE line)"});
  return rows;
}

export function stepState(step) {
  const g = step && step.gate && step.gate.verdict;
  if (g === "approve") return {cls: "ok", text: "step approved"};
  if (g) return {cls: "chg", text: `step: ${g}`};
  if (((step && step.refused) || []).length) return {cls: "bad", text: "step does not parse"};
  return {cls: "", text: "step to approve"};
}

// The same rule the server enforces for a step's verdict.
export function stepVerdictProblem(verdict, words, step) {
  if (!VERDICTS.includes(verdict)) return "pick approve, change or reject";
  if (verdict !== "approve" && !String(words || "").trim()) return "a change or reject of a step needs your words (what to change)";
  if (verdict === "approve" && ((step && step.refused) || []).length) return "this step does not parse; approving it would compile a stage from part of it";
  return "";
}

// The Runner's verdict, as one heading line that never passes the pipeline's check off as the game's.
export function verdictHeading(v) {
  if (!v) return {cls: "", text: "not checked yet"};
  const who = String(v.engine || "").startsWith("ss3") ? "the game's engine" : "the pipeline's stub (not the game)";
  const cls = v.verdict === "accepted" ? "ok" : v.verdict === "refused" ? "bad" : "chg";
  return {cls, text: `${v.verdict} by ${who}`};
}
