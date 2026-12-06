"""Generate and parse quest steps and conversations through Story Loom's queue."""
import argparse
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import run_chain as RC  # noqa: E402
import parse_script as PS  # noqa: E402
import scene_v2 as S2  # noqa: E402
from raw_backend import RawQueueBackend  # noqa: E402
from compile_ask import compile_ask  # noqa: E402

ASKS_V1 = ROOT / "natural" / "asks" / "script-v1"
ASKS = ASKS_V1   # --asks DIR points this at a candidate set; a file the set lacks is read from script-v1
CARDS = ROOT / "natural" / "inputs" / "cards"
INPUTS = None   # --inputs DIR points this at candidate quest files; a file the folder lacks is read from natural/inputs
WORDS = ROOT / "docs" / "quest-words.md"
ASK_FILES = {"step": "S-STEP.md", "scene": "S-SCENE-PLOT.md", "write": "S-SCENE-WRITE.md"}   # S-PLAN retired (M54)
TITLES = {"step": "SCRIPT - one step", "scene": "SCRIPT - one conversation, described",
          "write": "SCRIPT - one conversation, written"}
TALK = {"low": "terse", "low-medium": "terse", "medium": "plain", "medium-high": "plain", "high": "chatty"}


def ask_file(name: str) -> Path:
    p = ASKS / name
    return p if p.exists() else ASKS_V1 / name


def input_file(rel: str) -> Path:
    if INPUTS and (INPUTS / rel).exists():
        return INPUTS / rel
    return ROOT / "natural" / "inputs" / rel


def ask_shape(name: str) -> int:
    """1 = the approved script-v1 shape; 2 = the ask file says `SHAPE: 2` (scene_v2.py; the Fable review's draft)."""
    m = re.search(r"^SHAPE: (\d+)", ask_file(ASK_FILES[name]).read_text(encoding="utf-8"), re.M)
    return int(m.group(1)) if m else 1


def blocks() -> dict:
    """The model-facing words a shape-2 request needs beside the ask (block labels, what an ending means, how a
    talkativeness reads): `KEY = text` lines of the ask folder's BLOCKS.md, so they sit under gate 1 with the asks and
    never in code."""
    out = {}
    for ln in ask_file("BLOCKS.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Z][A-Za-z ]*?) = (.+)$", ln)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def read_ask(name: str):
    raw = ask_file(ASK_FILES[name]).read_text(encoding="utf-8")
    body = raw.split(RC.START, 1)[1].split(RC.END, 1)[0].strip("\n")
    m = re.search(r"^STATUS: (\S+)", raw, re.M)
    return body, (m.group(1) if m else "?")


def read_lists(quest: str) -> list:
    f = input_file(f"{quest}-lists.tsv")
    rows = [r.split("\t") for r in f.read_text(encoding="utf-8").splitlines() if r.strip()]
    return [dict(zip(rows[0], r + [""] * (len(rows[0]) - len(r)))) for r in rows[1:]]


def read_plot(quest: str) -> str:
    raw = input_file(f"{quest}-plot.md").read_text(encoding="utf-8")
    lines = raw.replace("\r\n", "\n").split("\n")
    rules = [i for i, ln in enumerate(lines) if ln.strip() == "---"]
    if len(rules) < 2:
        raise SystemExit("REFUSED: the plot file has no two '---' rule lines")
    return "\n".join(lines[rules[0] + 1:rules[1]]).strip()


def card(key: str) -> str:
    for f in CARDS.glob("*.md"):
        text = f.read_text(encoding="utf-8")
        for block in re.split(r"^---$", text, flags=re.M):
            m = re.search(r"^KEY: (\S+)", block, re.M)
            if m and m.group(1) == key:
                return block.strip()
    return ""


def field(text: str, label: str) -> str:
    """Read a card field and discard a parenthetical annotation attached to its label."""
    m = re.search(rf"^{re.escape(label)}(?:\s*\([^()]*\))?:[ \t]*(?:\n(?=[ \t]))?[ \t]*(\S.*?)(?=^\S|\Z)", text, re.M | re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def owner_only(text: str) -> str:
    """Keep approved card text and strip draft notes and placeholders."""
    t = (text or "").strip()
    if not t or t.lower().startswith("seed"):
        return ""
    t = re.split(r"\bseed\b", t, maxsplit=1)[0]
    t = re.sub(r"\[OWNER\b[^\]]*\]", "", t)
    t = re.sub(r"\((?:from|owner)\b[^()]*\)", "", t)
    t = re.sub(r"^inherits \S+?\.?(\s|$)", "", t.strip())
    t = re.sub(r"\s+", " ", t).strip().lstrip(":;,—- ").strip()
    return "" if t.lower() in ("", "none", "none —") else t


def owner_style(ctext: str) -> str:
    """THE SPEAKER'S WRITING STYLE, ANCHORS AND SAMPLE for a write ask: the group's and the speaker's WRITING STYLE,
    the group's ANCHORS and the speaker's VOICE SAMPLE, each through owner_only. One builder for every writer
    (the script round and the workbench's Prose page)."""
    group = field(ctext, "GROUP").split(" ")[0] if ctext else ""
    gtext = card(group) if group and not group.startswith("[") else ""
    parts = [("", field(gtext, "WRITING STYLE")), ("", field(ctext, "WRITING STYLE")),
             ("ANCHORS: ", field(gtext, "ANCHORS")), ("VOICE SAMPLE: ", field(ctext, "VOICE SAMPLE"))]
    return "\n".join(label + kept for label, raw in parts if (kept := owner_only(raw)))


def talkative(key: str) -> str:
    t = field(card(key), "TALKATIVE").lower()
    m = re.match(r"([a-z-]+) \.\. ([a-z-]+)", t)
    return TALK.get(m.group(1), "plain") if m else "plain"   # a stranger: the min


def vocabulary() -> str:
    lines = [ln for ln in WORDS.read_text(encoding="utf-8").splitlines() if ln.startswith("| `")]
    return "\n".join(lines) or "(quest-words.md has no table rows)"


def macro_list() -> str:
    text = ask_file("SCRIPT-FORMAT.md").read_text(encoding="utf-8")
    s = text.find("## 2. The macros")
    e = text.find("## 3.")
    return text[s:e].strip() if s >= 0 and e > s else text


def line_kinds() -> str:
    """SCRIPT-FORMAT §1 and §2 (the line kinds AND the macros): S-SCENE-WRITE's "§1–§2, the exact text"."""
    text = ask_file("SCRIPT-FORMAT.md").read_text(encoding="utf-8")
    s = text.find("## 1. One line per thing")
    e = text.find("## 3.")
    return text[s:e].strip() if s >= 0 and e > s else text


def lists_text(lists: list) -> str:
    return "\n".join(f"{r['kind'].upper()}: {r['words']}  (key {r['key']})" for r in lists if r["kind"] not in ("ways", "fails", "for"))


# ---------------------------------------------------------------- shape 2 (scene_v2.py): what each ask is given
def keys_text(lists: list) -> str:
    """THE KEYS YOU MAY USE: people, places and items, each key with its words. No faction, no FOR: a step uses neither."""
    out = []
    for title, kinds in (("PEOPLE", ("giver", "people", "bosses", "enemies")), ("PLACES", ("places",)), ("ITEMS", ("items",))):
        rows = [r for r in lists if r["kind"] in kinds]
        if rows:
            out.append(title + "\n" + "\n".join(f"  {r['key']} - {r['words']}" for r in rows))
    return "\n".join(out)


def words_of(lists: list, key: str) -> str:
    return next((r["words"] for r in lists if r["key"] == key), key)


def never_said(ctext: str) -> str:
    """Read approved facts the speaker withholds or keeps secret."""
    parts = [owner_only(field(ctext, lab)) for lab in ("WITHHOLDS", "SECRETS")] if ctext else []
    return "\n".join(p for p in parts if p and not p.upper().startswith("SUPERSEDED"))


def owner_rules() -> str:
    """The doctrine lines the OWNER wrote (natural/doctrines/quest.md: `Qn TESTABLE|ADVISORY owner:`), word for word.
    The script asks run with the doctrine off, so until shape 2 his lines reached 0 of 96 requests."""
    text = (ROOT / "natural" / "doctrines" / "quest.md").read_text(encoding="utf-8")
    return "\n".join(m.group(1).strip() for m in re.finditer(r"^Q\d+ (?:TESTABLE|ADVISORY) owner: (?:\[[^\]]*\] )?(.+)$", text, re.M))


def endings(words: dict, ways: list, offer: bool) -> tuple:
    """(the closed endings for this talk, the block text): at the owner's split each way is an ending and `continue`
    is not; at the offer `continue` takes the quest."""
    if ways:
        rows = [(f"way {w['way']}", words["END way"].format(way=w["way"], words=w["text"])) for w in ways]
        names = ("talk ends", "again")
    else:
        rows, names = [("continue", words["END offer continue" if offer else "END continue"])], ("talk ends", "again")
    rows += [("talk ends", words["END offer talk ends" if offer else "END talk ends"]), ("again", words["END again"])]
    return tuple(n for n in ("continue",) + names if any(r[0] == n for r in rows)), "\n".join(f"{n} - {t}" for n, t in rows)


def how_he_talks(words: dict, ctext: str, band: str) -> str:
    style = owner_style(ctext)
    head = (words["SAMPLE"] + "\n" + style) if style else words["NO SAMPLE"]
    return head + "\n" + words[f"TALK {band}"] + " " + words["WORDS plain"]


NOTE = re.compile(r"\s*\[agent:[^\]]*\]")   # a rewrite's provenance mark inside a part: for the owner, never for a model


def read_structure(quest: str) -> dict:
    """The owner's structure from natural/inputs/<quest>.md (CW-D1 + WAY lines, M54): parts, ways, fails. A part that
    is an [OWNER: ...] slot refuses the run (gate 1). Never a model."""
    f = input_file(f"{quest}.md")
    if not f.exists():
        return {"refused": [{"detail": f"no quest file {f.name}: the owner writes the structure (M54)"}], "steps": [], "ways": [], "fails": []}
    raw = f.read_text(encoding="utf-8").replace("\r\n", "\n")
    lines = raw.split("\n")
    rules = [i for i, ln in enumerate(lines) if ln.strip() == "---"]
    body = lines[rules[0] + 1:rules[1]] if len(rules) >= 2 else lines
    steps, ways, fails, refused = [], [], [], []
    offer, offer_gives = "", []
    for ln in body:
        m = re.match(r"^OFFER: (.+)$", ln)
        if m:
            offer = NOTE.sub("", m.group(1)).strip(); continue
        m = re.match(r"^OFFER GIVES: (.+)$", ln)
        if m:
            offer_gives = [x.strip() for x in m.group(1).split(";") if x.strip()]; continue
        m = re.match(r"^PART (\d+): (.+)$", ln)
        if m:
            if "[OWNER" in m.group(2):
                refused.append({"detail": f"PART {m.group(1)} is a slot the owner has not filled (gate 1)"})
            steps.append({"n": int(m.group(1)), "text": NOTE.sub("", m.group(2)).strip()}); continue
        m = re.match(r"^WAY ([A-Z]): (.+?) \| parts: ([\d, ]+)$", ln)
        if m:
            ways.append({"way": m.group(1), "text": m.group(2).strip(), "steps": [int(x) for x in re.findall(r"\d+", m.group(3))]}); continue
        m = re.match(r"^FAIL: (.+)$", ln)
        if m:
            fails.append(None if m.group(1).strip().lower().startswith("none") else m.group(1).strip())
    if not steps:
        refused.append({"detail": "no PART lines"})
    return {"steps": steps, "ways": ways, "fails": fails, "refused": refused, "offer": offer, "offer_gives": offer_gives}


def parse_plan(text: str) -> dict:
    steps, ways, fails, bad = [], [], [], []
    for ln in [x.strip() for x in text.replace("\r\n", "\n").split("\n") if x.strip()]:
        m = re.match(r"^STEP (\d+): (.+)$", ln)
        if m:
            steps.append({"n": int(m.group(1)), "text": m.group(2)}); continue
        m = re.match(r"^WAY ([A-Z]): (.+?) \| steps: ([\d, ]+)$", ln)
        if m:
            ways.append({"way": m.group(1), "text": m.group(2), "steps": [int(x) for x in re.findall(r"\d+", m.group(3))]}); continue
        if ln == "NO FAIL":
            fails.append(None); continue
        m = re.match(r"^FAIL: (.+)$", ln)
        if m:
            fails.append(m.group(1)); continue
        bad.append(ln)
    refused = []
    if bad:
        refused.append({"detail": "lines outside the shape", "lines": bad[:5]})
    if not steps:
        refused.append({"detail": "no STEP lines"})
    if [s["n"] for s in steps] != list(range(1, len(steps) + 1)):
        refused.append({"detail": "steps are not numbered 1..n"})
    return {"steps": steps, "ways": ways, "fails": fails, "refused": refused}


def parse_step(text: str, statuses=2) -> dict:
    lines = [x.rstrip() for x in text.replace("\r\n", "\n").split("\n") if x.strip()]
    scene, macros = None, []
    for ln in lines:
        s = ln.strip()
        if s == "NO SCENE":
            scene = ""; continue
        m = re.match(r"^SCENE: (\S+)$", s)
        if m:
            scene = m.group(1); continue
        if s.startswith("REFUSED:"):
            return {"macros": [], "scene": None, "refused": [{"detail": s}]}
        macros.append(s)
    parsed = PS.parse("\n".join(macros))
    refused = list(parsed["refused"])
    if scene is None:
        refused.append({"detail": "neither NO SCENE nor SCENE: <key>"})
    names = [m["macro"] for m in parsed["pre"]]
    if statuses and names.count("status") != statuses:
        refused.append({"detail": f"two #status# lines expected, {names.count('status')} found"})
    if "trigger" not in names:
        refused.append({"detail": "no #trigger#"})
    return {"macros": parsed["pre"], "scene": scene, "refused": refused, "flags": parsed["flags"]}


SCENE_SHAPES = re.compile(r"^(SPEAKER: \S+|TALKATIVE: (terse|plain|chatty)|WORDS: (simple|plain|elaborate)|CONVEYS: [^\"]+|ACTION: #.+#?|ANSWER \d+: .+ -> (step \d+( \(WAY [A-Z]\))?|way [A-Z]|end|loop)|HOLDS BACK:.*|OPEN:.*)$")   # widened for S1-02 (M54); '-> step n (WAY X)' kept as the way (REVIEW-S1-02 §2)
ANSWER_LINE = re.compile(r"^ANSWER (\d+): (.+) -> (step \d+(?: \(WAY ([A-Z])\))?|way ([A-Z])|end|loop)$")


def parse_scene(text: str) -> dict:
    lines = [x.strip() for x in text.replace("\r\n", "\n").split("\n") if x.strip()]
    good = [ln for ln in lines if SCENE_SHAPES.match(ln)]
    bad = [ln for ln in lines if not SCENE_SHAPES.match(ln)]
    refused = []
    if bad:
        refused.append({"detail": "lines outside the shape (a quote inside CONVEYS counts)", "lines": bad[:5]})
    if not any(ln.startswith("CONVEYS:") for ln in good):
        refused.append({"detail": "no CONVEYS line"})
    answers = [ln for ln in good if ln.startswith("ANSWER")]
    if not 1 <= len(answers) <= 4:
        refused.append({"detail": f"{len(answers)} answers (1..4 expected)"})
    parsed = []   # each answer with its target and its way ('(WAY X)' beside a step, or '-> way X'); '' when it names none
    for ln in answers:
        m = ANSWER_LINE.match(ln)
        if m:
            target = m.group(3).split(" (WAY")[0]
            parsed.append({"n": int(m.group(1)), "text": m.group(2), "target": target, "way": m.group(4) or m.group(5) or ""})
    return {"lines": good, "refused": refused, "answers": parsed}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quest", default="", help="lantern/quest-1 when not given; with --replay, the recorded run's quest")
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=3)
    ap.add_argument("--owner-go", default="")
    ap.add_argument("--server", default="http://127.0.0.1:8888")
    ap.add_argument("--project", default="quest-demo")
    ap.add_argument("--max-wait-min", type=float, default=25)
    ap.add_argument("--poll-s", type=float, default=5)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--frame", choices=("raw", "stage"), default="raw")
    ap.add_argument("--asks", default="", help="a candidate ask folder (e.g. natural/asks/script-v2); a file it lacks is "
                                               "read from script-v1. A DRAFT ask runs only offline (--mock or --replay).")
    ap.add_argument("--replay", default="", help="a recorded run folder (natural/runs/<q>/<round>/script-NN): no model "
                                                 "runs; each call's answer is that run's <call>-response.txt, so every "
                                                 "request of the chain is assembled as the run went, with today's asks, "
                                                 "cards and harness")
    ap.add_argument("--inputs", default="", help="a candidate folder of quest files (<giver>/quest-<n>.md, -plot.md, "
                                                 "-lists.tsv); a file it lacks is read from natural/inputs")
    a = ap.parse_args(argv)
    global ASKS, INPUTS
    ASKS = (ROOT / a.asks).resolve() if a.asks else ASKS_V1
    if a.asks and not ASKS.is_dir():
        print(f"REFUSED: --asks {a.asks} is not a folder"); return 2
    INPUTS = (ROOT / a.inputs).resolve() if a.inputs else None
    if a.inputs and not INPUTS.is_dir():
        print(f"REFUSED: --inputs {a.inputs} is not a folder"); return 2
    replay = (ROOT / a.replay).resolve() if a.replay else None
    if replay and not (replay / "run.json").exists():
        print(f"REFUSED: --replay {a.replay} has no run.json: not a recorded run folder"); return 2
    replay_shape = 1
    if replay:
        rec = json.loads((replay / "run.json").read_text(encoding="utf-8"))
        recorded, replay_shape = rec.get("quest", ""), rec.get("shape", 1)
        if a.quest and a.quest != recorded:
            print(f"REFUSED: --quest {a.quest} but the replayed run is {recorded}"); return 2
        a.quest, a.samples = recorded, 1
    a.quest = a.quest or "lantern/quest-1"
    offline = a.mock or replay is not None
    shapes = {n: ask_shape(n) for n in ASK_FILES}
    if len(set(shapes.values())) > 1:
        print(f"REFUSED: the asks are of different shapes ({shapes}): a set is one shape"); return 2
    shape = shapes["step"]
    for n in ASK_FILES:
        _, status = read_ask(n)
        if not status.upper().startswith("APPROVED"):
            if not offline:
                print(f"REFUSED: the {n} ask is {status}: the owner approves the asks before any run (gate 1)"); return 2
            print(f"offline: the {n} ask ({ask_file(ASK_FILES[n])}) is {status}: assembled only, no model runs", flush=True)
    if not offline and not a.owner_go.strip():
        print("REFUSED: --owner-go <his words> is the GPU go (AGENTS rule 9)"); return 2
    lists, plot = read_lists(a.quest), read_plot(a.quest)
    keys = [r["key"] for r in lists if r["kind"] not in ("ways", "fails", "for")]
    for_line = next((r["key"] for r in lists if r["kind"] == "for"), "self")
    gen = dict(RC.GEN_DEFAULTS)
    Backend = RawQueueBackend if a.frame == "raw" else RC.LoomQueueBackend
    backend = None if offline else Backend(a.server, a.project, gen, a.owner_go.strip(), a.max_wait_min * 60, a.poll_s)
    if backend:
        pf = backend.preflight([])
        if pf:
            print("REFUSED:", "; ".join(pf)); return 2
    out = (ROOT / a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    def call(folder: Path, step: str, kind: str, prior: list, replayable: bool = True) -> str:
        body, _ = read_ask(kind)
        request = {"stage": TITLES[kind], "ask": body, "prior": prior, "doctrine_off": True}
        if backend is None:
            (folder / f"{step}-request.txt").write_text(compile_ask(request, gen) if a.frame == "raw" else RC.compile_locally(request, gen), encoding="utf-8")
            got = replay / f"{step}-response.txt" if replay and replayable else None
            if got and got.exists():   # the recorded answer, named so nobody reads it as a new model's
                text = got.read_text(encoding="utf-8")
                (folder / f"{step}-response.replayed.txt").write_text(text, encoding="utf-8")
                return text
            return ""
        got = backend.call(step, request)
        (folder / f"{step}-request.txt").write_text(got.get("prompt") or RC.compile_locally(request, gen), encoding="utf-8")
        (folder / f"{step}-response.txt").write_text(got.get("text") or "", encoding="utf-8")
        (folder / f"{step}-job.json").write_text(json.dumps({k: got.get(k) for k in ("job", "corr", "seconds", "status", "sealed", "meta", "error")}, indent=1), encoding="utf-8")
        print(f"    {step}: {got.get('status')} {got.get('seconds')}s", flush=True)
        return got.get("text") or ""

    def check(folder: Path, step: str, parsed: dict) -> None:
        (folder / f"{step}-check.txt").write_text(json.dumps(parsed, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    def finish(folder: Path, run: dict, plan: dict, n: int) -> None:
        (folder / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        total = len(run["calls"]); refused = sum(1 for c in run["calls"].values() if c.get("refused"))
        (folder / "SUMMARY.md").write_text(f"# script-{n:02d}\n\ncalls {total}, refused {refused}, steps {len(plan['steps'])}, ways {len(plan['ways'])}, "
                                            f"fails {[f for f in plan['fails'] if f]}\n\n" + "\n".join(f"- {k}: {'REFUSED ' + json.dumps(v['refused'], default=str)[:200] if v.get('refused') else 'parsed'}" for k, v in run["calls"].items()) + "\n", encoding="utf-8")
        print(f"[script-{n:02d}] done: {total} calls, {refused} refused", flush=True)

    def sample_shape2(folder: Path, plan: dict, run: dict) -> None:
        """Shape 2 (scene_v2.py): a step is given its part and the keys; a conversation is described from its part, the
        endings it may use and what changes hands; the writer fills the described lines with words and the harness lays
        the script. The quest's OFFER is the giver's conversation. A refused description never reaches the writer."""
        words, rules = blocks(), owner_rules()
        run["shape"] = 2
        run["note"] = "shape 2: the writer wrote on the model's own description (no owner gate inside a batch); the harness laid the script"
        item_key = {r["words"]: r["key"] for r in lists if r["kind"] == "items"}
        offer_gives = []
        for w in plan.get("offer_gives", []):
            key = item_key.get(w) or (w if w in item_key.values() else "")
            if not key:
                raise SystemExit(f"REFUSED: OFFER GIVES: {w} is not one of the quest's ITEMS")
            offer_gives.append(key)
        steps_out = []
        for st in plan["steps"]:
            sid = f"s{st['n'] + 1:02d}.1-p{st['n']}-step"
            prior = [{"label": words["LABEL part"], "text": st["text"]}, {"label": words["LABEL keys"], "text": keys_text(lists)}]
            text = call(folder, sid, "step", prior)
            parsed = parse_step(text, statuses=None) if text else {"macros": [], "scene": None, "refused": [{"detail": "mock"}]}
            if text and not any(str(r.get("detail", "")).startswith("REFUSED:") for r in parsed["refused"]):
                parsed["refused"] = parsed["refused"] + S2.check_step(parsed, lists)
            check(folder, sid, parsed)
            steps_out.append({"n": st["n"], "text": st["text"], "scene": parsed["scene"], "macros": parsed["macros"]})
            run["calls"][sid] = {"refused": parsed["refused"]}
        hands = {s["n"]: ([m["args"][0] for m in s["macros"] if m["macro"] == "give"], [m["args"][0] for m in s["macros"] if m["macro"] == "take"]) for s in steps_out}
        giver = next((r["key"] for r in lists if r["kind"] == "giver"), "")
        talks = [{"n": 0, "id": "s01.2-p0", "speaker": giver, "text": plan["offer"], "offer": True}] if plan.get("offer") and giver else []
        talks += [{"n": s["n"], "id": f"s{s['n'] + 1:02d}.1-p{s['n']}", "speaker": s["scene"], "text": s["text"], "offer": False} for s in steps_out if s["scene"]]
        shared = set.intersection(*(set(w["steps"]) for w in plan["ways"])) if plan["ways"] else set()
        split = min((t["n"] for t in talks if t["n"] in shared), default=None)

        def named(ks: list) -> str:
            return ", ".join(words_of(lists, k) for k in ks)

        for t in talks:
            spk, name, ctext = t["speaker"], words_of(lists, t["speaker"]), card(t["speaker"])
            gives, takes = (offer_gives, []) if t["offer"] else hands[t["n"]]
            carried = [] if t["offer"] else list(offer_gives)
            for n2 in sorted(k for k in hands if k < t["n"]):   # what the player carries on entering this talk
                carried = [k for k in carried + hands[n2][0] if k not in hands[n2][1]]
            ways_here = plan["ways"] if t["n"] == split else []
            ends, ends_text = endings(words, ways_here, t["offer"])
            in_talk = ([words["GETS"].format(items=named(gives))] if gives else []) + ([words["PAYS"].format(items=named(takes))] if takes else []) \
                + ([words["CARRIES"].format(items=named(carried))] if carried else [])
            prior = [{"label": words["LABEL offer" if t["offer"] else "LABEL part"], "text": t["text"]},
                     {"label": words["LABEL who"], "text": name},
                     {"label": words["LABEL never"], "text": never_said(ctext)},
                     {"label": words["LABEL talk"], "text": "\n".join(in_talk)},
                     {"label": words["LABEL ends"], "text": ends_text},
                     {"label": words["LABEL rules"], "text": rules}]
            sid = t["id"] + "-scene"
            text = call(folder, sid, "scene", prior)
            converted = bool(text) and replay_shape == 1 and "CONVEYS:" in text
            scene = S2.parse_described(S2.from_v1(text) if converted else text, ends, [w["way"] for w in ways_here]) if text \
                else {"opening": [], "options": [], "refused": [{"detail": "mock"}]}
            scene.update({"speaker": spk, "talkative": talkative(spk), "words": "plain"})   # the harness's stamp, for the owner at gate 1
            if converted:
                scene["converted"] = "a shape-1 answer turned into shape 2 for this replay (scene_v2.from_v1)"
            check(folder, sid, scene)
            run["calls"][sid] = {"refused": scene["refused"]}
            if not scene["opening"] or (scene["refused"] and not replay):
                continue   # a live run never sends a refused description on; a replay still shows the write request
            wid = t["id"] + "-write"
            prior = [{"label": words["LABEL conversation"], "text": S2.writer_view(scene, name)},
                     {"label": words["LABEL voice"], "text": how_he_talks(words, ctext, talkative(spk))},
                     {"label": words["LABEL rules"], "text": rules}]
            text = call(folder, wid, "write", prior, replayable=replay_shape == 2)
            res = {"refused": [{"detail": "mock"}]}
            if text:
                written = S2.parse_written(text, scene)
                res = {"refused": written["refused"], "written": written}
                if not written["refused"]:
                    script = S2.lay_script(scene, written, spk)
                    (folder / f"{wid}-script.txt").write_text(script, encoding="utf-8")
                    parsed = PS.parse(script, keys + [spk])
                    res.update({"refused": parsed["refused"], "nodes": len(parsed["nodes"]), "flags": [f[1] for f in parsed["flags"]]})
            check(folder, wid, res)
            run["calls"][wid] = {"refused": res["refused"], "nodes": res.get("nodes", 0)}

    for n in range(1, a.samples + 1):
        folder = out / ("replay-" + "-".join(replay.parts[-3:]) if replay else f"script-{n:02d}")
        folder.mkdir(exist_ok=True)
        print(f"[script-{n:02d}] the owner's structure ...", flush=True)
        run = {"variant": "script", "sample": n, "quest": a.quest, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "gen": gen,
               "owner_go": a.owner_go, "frame": a.frame, "calls": {}, "note": "S-SCENE-WRITE ran on the model's own S-SCENE-PLOT (no owner gate inside a batch)",
               "asks": str(ASKS.relative_to(ROOT)) if ASKS.is_relative_to(ROOT) else str(ASKS),
               "offline": (f"replay of {replay.relative_to(ROOT) if replay.is_relative_to(ROOT) else replay}: no model ran; "
                           "the answers are that run's, the requests are today's") if replay else ("mock: no model ran" if a.mock else None)}
        plan = read_structure(a.quest)
        check(folder, "s01.1-pall-structure", plan)
        if plan["refused"]:
            print("REFUSED:", "; ".join(r["detail"] for r in plan["refused"]), flush=True)
            (folder / "SUMMARY.md").write_text("# refused before any call\n\n" + "\n".join(f"- {r['detail']}" for r in plan["refused"]) + "\n", encoding="utf-8")
            return 2
        run["structure"] = "the owner's quest file (M54)"
        if shape == 2:
            sample_shape2(folder, plan, run)
            finish(folder, run, plan, n)
            continue
        status_before, steps_out = "", []
        for st in plan["steps"]:
            sid = f"s{st['n'] + 1:02d}.1-p{st['n']}-step"
            print(f"[script-{n:02d}] S-STEP {st['n']} ...", flush=True)
            prior = [{"label": f"THE OWNER'S PART {st['n']}", "text": st["text"]}, {"label": "THE LISTS (every key you may use)", "text": lists_text(lists)},
                     {"label": "FOR", "text": for_line}, {"label": "THE PREVIOUS STEP'S STATUS", "text": status_before or "(none: this is the first step)"},
                     {"label": "THE VOCABULARY (facts and effects with their parameters)", "text": vocabulary()},
                     {"label": "THE MACROS", "text": macro_list()}]
            text = call(folder, sid, "step", prior)
            parsed = parse_step(text) if text else {"macros": [], "scene": None, "refused": [{"detail": "mock"}]}
            check(folder, sid, parsed)
            statuses = [m["args"][0] for m in parsed["macros"] if m["macro"] == "status"]
            status_before = statuses[-1] if statuses else status_before
            steps_out.append({"n": st["n"], "scene": parsed["scene"], "refused": parsed["refused"], "macros": parsed["macros"]})
            run["calls"][sid] = {"refused": parsed["refused"]}
        carried = []
        for st in steps_out:
            for m in st["macros"]:
                if m["macro"] == "give":
                    carried.append(m["args"][0])
            if not st["scene"]:
                continue
            spk = st["scene"]
            sid = f"s{st['n'] + 1:02d}.1-p{st['n']}-scene"
            print(f"[script-{n:02d}] S-SCENE-PLOT step {st['n']} ({spk}) ...", flush=True)
            ctext = card(spk)
            ways = "\n".join(f"WAY {w['way']}: {w['text']} (steps {', '.join(map(str, w['steps']))})" for w in plan["ways"])
            prior = [{"label": "THE STEP (its macros)", "text": "\n".join(f"#{m['macro']} {' '.join(map(str, m['args']))}#" for m in st["macros"])},
                     {"label": "THE SPEAKER'S CARD", "text": ctext or f"(no card for {spk})"},
                     {"label": "TALKATIVE", "text": talkative(spk)}, {"label": "WORDS", "text": "plain"},
                     {"label": "WHAT THE HERO CARRIES AND KNOWS NOW", "text": ", ".join(carried) or "nothing yet"},
                     {"label": "THE PART'S WORDS", "text": next((s["text"] for s in plan["steps"] if s["n"] == st["n"]), "")},
                     {"label": "THE WAYS THIS TALK OPENS", "text": ways or "none"}]
            text = call(folder, sid, "scene", prior)
            scene = parse_scene(text) if text else {"lines": [], "refused": [{"detail": "mock"}]}
            check(folder, sid, scene)
            run["calls"][sid] = {"refused": scene["refused"]}
            wid = f"s{st['n'] + 1:02d}.1-p{st['n']}-write"
            print(f"[script-{n:02d}] S-SCENE-WRITE step {st['n']} ...", flush=True)
            style = owner_style(ctext)
            prior = [{"label": "THE CONVERSATION, DESCRIBED (not yet judged by the owner - this round only)", "text": "\n".join(scene["lines"]) or text},
                     {"label": "THE SPEAKER'S WRITING STYLE, ANCHORS AND SAMPLE", "text": style or "(none on the cards yet: plain words)"},
                     {"label": "TALKATIVE", "text": talkative(spk)}, {"label": "WORDS", "text": "plain"},
                     {"label": "THE SCRIPT'S LINE KINDS AND MACROS", "text": line_kinds()}]   # §1-§2 once (11-19..11-22 sent §2 twice)
            text = call(folder, wid, "write", prior)
            written = PS.parse(text, keys + [spk]) if text else {"refused": [{"detail": "mock"}], "nodes": [], "flags": []}
            check(folder, wid, written)
            run["calls"][wid] = {"refused": written["refused"], "nodes": len(written.get("nodes", [])), "flags": [f[1] for f in written.get("flags", [])]}
        finish(folder, run, plan, n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
