// node workbench/tests/run.mjs - the view-model rows. Exit 1 on any failure.
import {scriptRows, convState, takeVerdictProblem, writeProblem, takeNotes, verdictHeading, unquote} from "../lib/vm.mjs";
let bad = 0, n = 0;
const eq = (name, got, want) => { n++; const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) { bad++; console.log("FAIL", name, "\n  got ", JSON.stringify(got), "\n  want", JSON.stringify(want)); } };

const parsed = {speaker: "keeper", pre: [], nodes: [{line_no: 2, lines: ["Work done."], cursive: ["nods"], macros: [],
  options: [{n: 1, text: "\"Report ogres dead.\"", then: [{macro: "end", args: []}]}, {n: 2, text: "Return signal_lamps.", then: [{macro: "goto", args: ["2"]}]}]}], refused: [], flags: []};
const rows = scriptRows(parsed);
eq("rows: speaker first", rows[0], {kind: "speaker", text: "keeper"});
eq("rows: an option loses its quotes and keeps where it leads", rows.find(r => r.kind === "opt"), {kind: "opt", n: 1, text: "Report ogres dead.", then: "#end#"});
eq("rows: a goto", rows.filter(r => r.kind === "opt")[1].then, "#goto 2#");
eq("rows: action before speech", rows.slice(2, 4).map(r => r.kind), ["act", "say"]);
eq("rows: no parse, no rows", scriptRows(null), []);
eq("unquote", unquote(' "a b" '), "a b");

eq("state: nothing yet", convState({takes: []}).text, "scene to approve");
eq("state: scene approved", convState({gate1: {verdict: "approve"}, takes: []}).text, "scene approved: write it");
eq("state: takes to judge", convState({gate1: {verdict: "approve"}, takes: [{take: "qwen-round"}, {take: "cydonia-01"}]}).text, "1 Cydonia take to judge");
eq("state: approved", convState({approved: "cydonia-02", gate1: {verdict: "approve"}, takes: []}).cls, "ok");   // PR4: a take is approved only after gate 1

const good = {parsed};
eq("verdict: approve a parsed take", takeVerdictProblem("approve", [], good), "");
eq("verdict: change needs a tag", takeVerdictProblem("change", [], good), "a change or reject needs at least one tag");
eq("verdict: reject with a tag", takeVerdictProblem("reject", ["too long"], good), "");
eq("verdict: approve a refused take", takeVerdictProblem("approve", [], {parsed: {...parsed, refused: [{detail: "x"}]}}), "this take does not parse; it cannot go to the bank");
eq("verdict: nothing picked", takeVerdictProblem("", [], good), "pick approve, change or reject");

eq("write: gate 1 first", writeProblem({gate1: {verdict: "change"}}, "go", null), "approve the described scene first (gate 1)");
eq("write: the GPU go", writeProblem({gate1: {verdict: "approve"}}, "  ", null), "type your GPU go first");
eq("write: one at a time", writeProblem({gate1: {verdict: "approve"}}, "go", {conv: "p2", take: "cydonia-01"}), "a Prose job is running (p2 cydonia-01)");
eq("write: ready", writeProblem({gate1: {verdict: "approve"}}, "go", null), "");

eq("notes: refusal with its line", takeNotes({parsed: {refused: [{line: 3, detail: "bad"}], flags: [["V2C-14", "#break#"]]}}), {refused: ["line 3: bad"], flags: ["V2C-14 #break#"]});
eq("notes: empty", takeNotes({}).refused, ["no answer (empty)"]);

eq("heading: the stub is never the game", verdictHeading({engine: "stub", verdict: "accepted"}).text, "accepted by the pipeline's stub (not the game)");
eq("heading: the game", verdictHeading({engine: "ss3@example", verdict: "refused"}), {cls: "bad", text: "refused by the game's engine"});
eq("heading: none", verdictHeading(null).text, "not checked yet");

// ---------------------------------------------------------------- PR4: what the browser run found (one row per bug)
const VM = await import("../lib/vm.mjs");
const fn = name => typeof VM[name] === "function" ? VM[name] : () => ({missing: name});
const eqf = (name, thunk, want) => { let got; try { got = thunk(); } catch (e) { got = String(e); } eq(name, got, want); };

// the status chip: a job beats everything; a mock server says so; Story Loom's own busy queue is not "idle"
eq("chip: a job in flight is named even when Story Loom is down (mock mode)",
  fn("queueChip")({loom: {loom: "down"}, job: {conv: "p2", take: "cydonia-02", since: "17:14"}, mock_writer: true}).text, "writing p2 cydonia-02 since 17:14");
eq("chip: a mock server says mock, never 'Story Loom down'", fn("queueChip")({loom: {loom: "down"}, job: null, mock_writer: true}).text, "mock writer (no model)");
eq("chip: Story Loom busy with another job is busy, not idle", fn("queueChip")({loom: {loom: "up", queued: 1, running: 0}, job: null}), {cls: "busy", text: "Story Loom busy (another job)"});
eq("chip: down", fn("queueChip")({loom: {loom: "down"}, job: null}), {cls: "bad", text: "Story Loom down"});
eq("chip: idle", fn("queueChip")({loom: {loom: "up", queued: 0, running: 0}, job: null}).text, "queue idle");

// a refused write stays on the page until the owner moves on (the status poll used to wipe it)
eq("write line: a refusal outlives the next status poll", fn("writeLine")("", "refused: Story Loom is not answering"), "refused: Story Loom is not answering");
eq("write line: no note, the problem", fn("writeLine")("type your GPU go first", ""), "type your GPU go first");

// a job that ends before the first poll (a mock, a write that fails at once) still reloads the takes
eq("landed: the watched job is gone at the first poll", fn("jobLanded")({conv: "p2", take: "cydonia-03"}, null), true);
eq("landed: still writing", fn("jobLanded")({conv: "p2", take: "cydonia-03"}, {conv: "p2", take: "cydonia-03"}), false);
eq("landed: nothing watched", fn("jobLanded")(null, null), false);

// a pick (verdict, tags) belongs to one take of one conversation of one run: 'qwen-round' is in every conversation
const picks = {[fn("pickKey")("r", "p2", "qwen-round")]: {verdict: "reject", tags: ["too long"]}};
eq("pick: a pick on p2's qwen-round does not show on p4's qwen-round", fn("pickOf")(picks, fn("pickKey")("r", "p4", "qwen-round"), {}), {verdict: "", tags: []});
eq("pick: the saved verdict is the starting pick", fn("pickOf")(picks, fn("pickKey")("r", "p4", "qwen-round"), {verdict: "change", tags: ["mourns"]}), {verdict: "change", tags: ["mourns"]});
eq("draft: words typed before a tag click survive the redraw", fn("draftOf")({"take|r|p2|qwen-round": "the ogre explains too much"}, "take|r|p2|qwen-round", ""), "the ogre explains too much");
eq("draft: no draft, the saved words", fn("draftOf")({}, "k", "saved words"), "saved words");
eq("pick: p2's own pick", fn("pickOf")(picks, fn("pickKey")("r", "p2", "qwen-round"), {}).verdict, "reject");

// the step's gate
const step = {part: 2, conv: "p2", scene: "keeper", status_before: "Find the lantern", status_after: "The keeper agrees to help",
  macros: [{macro: "status", args: ["Find the lantern"]}, {macro: "direction", args: ["marker", "lantern_post"]}, {macro: "trigger", args: ["Talked", "with: keeper"]},
    {macro: "give", args: ["signal_lamp", "1"]}, {macro: "status", args: ["The keeper agrees to help"]}, {macro: "break", args: ["3"]}], refused: [], gate: null};
eqf("step rows: status, direction, trigger, effects, flags, the conversation", () => fn("stepRows")(step).map(r => r.label),
  ["status", "direction", "trigger", "effect", "flag", "conversation"]);
eqf("step rows: the trigger as the engine word", () => fn("stepRows")(step).find(r => r.label === "trigger")?.text, "Talked{with: keeper}");
eqf("step rows: a step without a conversation says so", () => fn("stepRows")({...step, scene: ""}).at(-1)?.text, "none (NO SCENE)");
eqf("step rows: a step whose SCENE line is missing is not shown as NO SCENE", () => fn("stepRows")({...step, scene: null}).at(-1)?.text, "none (S-STEP wrote no SCENE line)");
eq("step state: to approve", fn("stepState")(step).text, "step to approve");
eq("step state: approved", fn("stepState")({...step, gate: {verdict: "approve"}}), {cls: "ok", text: "step approved"});
eq("step state: a step that does not parse says so", fn("stepState")({...step, refused: [{detail: "x"}]}).cls, "bad");
eq("step verdict: change needs words", fn("stepVerdictProblem")("change", " ", step), "a change or reject of a step needs your words (what to change)");
eq("step verdict: approve a refused step", fn("stepVerdictProblem")("approve", "", {...step, refused: [{detail: "x"}]}),
  "this step does not parse; approving it would compile a stage from part of it");
eq("step verdict: approve", fn("stepVerdictProblem")("approve", "", step), "");

// a conversation's state tells the truth about its gates
eq("state: an approved take whose files are gone", convState({approved_missing: "cydonia-01", takes: []}), {cls: "bad", text: "approved take cydonia-01 is gone"});
eq("state: an approved take whose scene was un-approved", convState({approved: "cydonia-02", gate1: {verdict: "change"}, takes: []}),
  {cls: "chg", text: "approved: cydonia-02 · scene: change"});

// a failed or empty take: its reason, and nothing to judge
eq("notes: a failed job says why", takeNotes({status: "failed", error: "ConnectionRefusedError: no answer", parsed: null, text: ""}).refused,
  ["the job failed: ConnectionRefusedError: no answer"]);
eq("judge: a take with no text cannot be judged", fn("canJudge")({text: "  ", status: "done"}), false);
eq("judge: a take with text can", fn("canJudge")({text: "SPEAKER: keeper", status: "done"}), true);

// a macro is shown as the owner writes it: '#free: …#' (args is a string) never throws; units and quotes come back
const mt = m => { try { return VM.macroText(m); } catch (e) { return "THROWS " + e.message; } };
eq("macro: #free: text# (the owner's fixture form) renders instead of throwing", mt({macro: "free", args: "He picks up a sword"}), "#free: He picks up a sword#");
eq("macro: a break keeps its seconds, a decimal too", [mt({macro: "break", args: ["3"]}), mt({macro: "break", args: ["0.5"]})], ["#break 3s#", "#break 0.5s#"]);
eq("macro: give, take, bark, move, status, trigger as written", [mt({macro: "give", args: ["signal_lamp", "1"]}), mt({macro: "take", args: ["gold", "2"]}),
  mt({macro: "bark", args: ["keeper", "Hey", "5"]}), mt({macro: "move", args: ["keeper", "lantern_post"]}), mt({macro: "status", args: ["Find it"]}),
  mt({macro: "trigger", args: ["Talked", "with: keeper"]}), mt({macro: "goto", args: ["2"]}), mt({macro: "end", args: []})],
  ["#give signal_lamp x1#", "#take gold x2#", '#bark keeper "Hey" at 5m#', "#move keeper to lantern_post#", '#status "Find it"#', "#trigger Talked{with: keeper}#", "#goto 2#", "#end#"]);
eqf("rows: a take with a free action in a node renders", () => scriptRows({speaker: "keeper", pre: [], nodes: [{line_no: 2, lines: ["Hi."], cursive: [],
  macros: [{macro: "free", args: "He picks up a sword"}], options: []}]}).find(r => r.kind === "macro")?.text, "#free: He picks up a sword#");

// phone width: the Runner's tables scroll inside their box, long cells wrap (measured 559px in a 375px view before)
const {readFileSync} = await import("node:fs");
const css = readFileSync(new URL("../style.css", import.meta.url), "utf8"), runner = readFileSync(new URL("../runner.html", import.meta.url), "utf8");
eq("phone: tables sit in a scrolling wrapper and their cells wrap", [/\.tw\{[^}]*overflow-x:auto/.test(css), /table\.t td\.mono\{[^}]*overflow-wrap:anywhere/.test(css),
  (runner.match(/<div class="tw"><table/g) || []).length], [true, true, 2]);

console.log(`${n - bad} / ${n} rows green`);
process.exit(bad ? 1 : 0);
