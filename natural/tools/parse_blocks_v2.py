"""The v2 structure blocks (asks in `natural/asks/quest-structure-v2/`, owner M40/M41, 2026-11-19), and the harness
join that turns them into the v1 shape every later tool reads.

New blocks, parsed here:
    B1   (v2)  BEATS up to the choice, FAILS, WAYS (letter | what the hero chooses; no numbers)
    B1W        one way's BEATS, numbered from 1 (one call per way, variant "split")
    B1H        B1 with each way under a "WAY A: <choice>" heading, numbered from 1 (variant "headed")
    B4   (v2)  OFFER, FAIL, RETRY, DONE (lettered per way); no ORDER, no BRANCH - the harness writes those
    B6         one scene: SPEAKER, SAYS, THE HERO CAN, HOLDS BACK, OPEN

The harness (never a model):
    join_ways(b1, ways)          shared beats + each way's beats numbered on, OUTCOMES with each way's numbers
    render_b1_v1(plan)           that plan as v1 B1 text, so B2-B5, the scorer and the quest editor read it unchanged
    complete_b4(b4, plan)        ORDER, BRANCH and each DONE's step, from the plan
    render_b4_v1(b4)             as v1 B4 text
    scenes_to_make(b2, b4)       the item list of scenes: the offer, every talk/choice step, a talking retry
    scene_fits(scene, ways)      the choice scene has one answer per way, by letter

Refusals use parse_blocks' codes. Nothing here passes a text (AGENTS rule 1).
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import block_shapes as S  # noqa: E402
import parse_blocks as P  # noqa: E402

HEADERS = {"B1": "B1  WHAT HAPPENS", "B1W": "B1W  ONE WAY", "B1H": "B1  WHAT HAPPENS", "B4": "B4  STRUCTURE",
           "B6": "B6  SCENE"}
LABELS = {"B1": ("BEATS:", "FAILS:", "WAYS:"), "B1W": ("BEATS:",), "B1H": ("BEATS:", "FAILS:", "WAY A:"),
          "B4": ("OFFER:", "FAIL:", "RETRY:", "DONE:"),
          "B6": ("SPEAKER:", "SAYS:", "THE HERO CAN:", "HOLDS BACK:", "OPEN:")}
SAYS_MAX, ANSWERS_MAX = 5, 4
QUOTES = re.compile(r"[\"“”„«»]")
SCENE_ACTIONS = ("talks to", "chooses in a conversation")
Refused = P.Refused
_ref = P._ref


def _body(step: str, text: str, refusals: list, state: dict) -> list:
    body, state["fenced"] = P.unfence(P.strip_thinking(text))
    lines = body.split("\n")
    num, title = HEADERS[step].split(None, 1)
    hre = re.compile(r"^\s*" + num + r"\s+" + re.escape(title) + r"\s*$")
    at = [i for i, ln in enumerate(lines) if hre.match(ln)]
    if not at:
        refusals.append(_ref("missing-label", f"no header line {HEADERS[step]!r}"))
        return []
    if len(at) > 1:
        refusals.append(_ref("label-twice", f"the header {HEADERS[step]!r} appears {len(at)} times", at[1] + 1))
    for i in range(at[0]):
        if lines[i].strip():
            refusals.append(_ref("stray-line", f"text before the header: {lines[i].strip()[:60]!r}", i + 1))
    return [(i + 1, ln.rstrip()) for i, ln in enumerate(lines) if i > at[0] and ln.strip() and i not in at[1:]]


def _finish(step, refusals, state, data):
    return P._finish(step, refusals, state, data)


BEAT = re.compile(r"^(\d+)[.)]\s*(.*)$")


def _beat(m, no, out, refusals, where):
    if not m.group(2).strip():
        refusals.append(_ref("empty-field", f"{where} beat {m.group(1)} is empty", no))
    out.append((int(m.group(1)), m.group(2).strip(), no))


def _fail_line(s, no, fails, refusals):
    f = P._fields(s, 2)
    if f is None:
        refusals.append(_ref("field-shape", f"a FAILS item needs '<what the hero might do> | <why>': {s[:60]!r}", no))
    elif not all(f):
        refusals.append(_ref("empty-field", f"a FAILS item has an empty side: {s[:60]!r}", no))
    else:
        fails.append((f[0], f[1], no))


def _check_beats(beats, where, refusals):
    if not beats:
        refusals.append(_ref("empty-field", f"{where} has no numbered beat"))
    elif not P._numbers_ok([b[0] for b in beats]):
        refusals.append(_ref("numbers-not-1-to-n", f"{where} beats are numbered {[b[0] for b in beats]}"))


def _check_letters(letters, refusals, what="ways"):
    if len(letters) == 1:
        refusals.append(_ref("branch-shape", "one way to finish alone is not a choice: write two or more, or none"))
    if letters and letters != list(S.OUTCOME_LETTERS[:len(letters)]):
        refusals.append(_ref("branch-shape", f"the {what} are lettered {letters}, not "
                                             f"{list(S.OUTCOME_LETTERS[:len(letters)])}"))


# ---------------------------------------------------------------- B1 (v2) and B1H
def _parse_b1_like(step: str, text: str) -> dict:
    refusals, beats, fails, ways, state = [], [], [], [], {}
    seen, mode, no_fail, cur = {}, None, False, None
    for no, ln in _body(step, text, refusals, state):
        s = ln.strip()
        if re.fullmatch(r"FAILS:\s*" + S.NOTHING, s, re.I):
            if "FAILS:" in seen:
                refusals.append(_ref("label-twice", "FAILS: appears twice", no))
            seen["FAILS:"], mode, no_fail = no, "FAILS-NOTHING", True
            continue
        if s in ("BEATS:", "FAILS:") or (step == "B1" and s == "WAYS:"):
            if s in seen:
                refusals.append(_ref("label-twice", f"{s} appears twice", no))
            seen[s], mode = no, s
            continue
        wh = re.match(r"^WAY\s+([A-Z])\s*:\s*(.*)$", s) if step == "B1H" else None
        if wh:
            cur = {"letter": wh.group(1), "choice": wh.group(2).strip(), "beats": [], "line": no}
            if not cur["choice"]:
                refusals.append(_ref("empty-field", f"WAY {cur['letter']} names no choice", no))
            ways.append(cur)
            mode = "WAY"
            continue
        m = BEAT.match(s)
        if mode == "BEATS:" and m:
            _beat(m, no, beats, refusals, "a shared")
            continue
        if mode == "WAY" and m:
            _beat(m, no, cur["beats"], refusals, f"way {cur['letter']}'s")
            continue
        d = re.match(r"^-\s*(.*)$", s)
        if mode == "FAILS:" and d:
            _fail_line(d.group(1), no, fails, refusals)
            continue
        if mode == "FAILS-NOTHING" and d:
            refusals.append(_ref("field-shape", f"FAILS: nothing has an item under it: {s[:60]!r}", no))
            continue
        if mode == "WAYS:" and d:
            f = P._fields(d.group(1), 2)
            if f is None or not re.fullmatch(r"[A-Z]", f[0]) or not f[1]:
                refusals.append(_ref("field-shape", f"a WAYS item needs '<letter> | <what the hero chooses>' and no "
                                                    f"numbers: {s[:60]!r}", no))
            else:
                ways.append({"letter": f[0], "choice": f[1], "line": no})
            continue
        refusals.append(_ref("stray-line", f"no place for {s[:60]!r}", no))
    header_missing = any(r["code"] == "missing-label" for r in refusals)
    for lab in ("BEATS:", "FAILS:"):
        if lab not in seen and not header_missing:
            refusals.append(_ref("missing-label", f"no {lab} line"))
    if "FAILS:" in seen and not fails and not no_fail and not any(r["code"] == "field-shape" for r in refusals):
        refusals.append(_ref("empty-field", "FAILS: has no item"))
    if "WAYS:" in seen and not ways and not any(r["code"] == "field-shape" for r in refusals):
        refusals.append(_ref("empty-field", "WAYS: has no item"))
    if not header_missing:
        _check_beats(beats, "BEATS:", refusals)
    _check_letters([w["letter"] for w in ways], refusals)
    for w in ways if step == "B1H" else []:
        _check_beats(w["beats"], f"WAY {w['letter']}", refusals)
    data = {"beats": [{"n": n, "text": t} for n, t, _ in beats],
            "fails": [{"act": a, "why": w} for a, w, _ in fails], "no_fail": no_fail,
            "ways": [{"letter": w["letter"], "choice": w["choice"]} for w in ways]}
    if step == "B1H":
        data["way_beats"] = {w["letter"]: [{"n": n, "text": t} for n, t, _ in w["beats"]] for w in ways}
    return _finish(step, refusals, state, data)


def parse_b1(text: str) -> dict:
    return _parse_b1_like("B1", text)


def parse_b1h(text: str) -> dict:
    return _parse_b1_like("B1H", text)


def parse_b1w(text: str) -> dict:
    refusals, beats, state, seen = [], [], {}, False
    for no, ln in _body("B1W", text, refusals, state):
        s = ln.strip()
        if s == "BEATS:":
            if seen:
                refusals.append(_ref("label-twice", "BEATS: appears twice", no))
            seen = True
            continue
        m = BEAT.match(s)
        if seen and m:
            _beat(m, no, beats, refusals, "this way's")
            continue
        refusals.append(_ref("stray-line", f"no place for {s[:60]!r}", no))
    if not seen and not any(r["code"] == "missing-label" for r in refusals):
        refusals.append(_ref("missing-label", "no BEATS: line"))
    if seen:
        _check_beats(beats, "BEATS:", refusals)
    return _finish("B1W", refusals, state, {"beats": [{"n": n, "text": t} for n, t, _ in beats]})


# ---------------------------------------------------------------- B4 (v2)
def parse_b4(text: str) -> dict:
    keys = ("OFFER", "FAIL", "RETRY", "DONE")
    refusals, got, state = [], {k: [] for k in keys}, {}
    for no, ln in _body("B4", text, refusals, state):
        s = ln.strip()
        hit = next((k for k in keys if P._label(s, k) is not None), None)
        if hit is None:
            refusals.append(_ref("stray-line", f"no place for {s[:60]!r} (ORDER and BRANCH are written by the "
                                               f"harness in v2)" if re.match(r"^(ORDER|BRANCH)\s*:", s)
                                 else f"no place for {s[:60]!r}", no))
            continue
        got[hit].append((P._label(s, hit), no))
    header_missing = any(r["code"] == "missing-label" for r in refusals)
    for k in keys:
        if not got[k] and not header_missing:
            refusals.append(_ref("missing-label", f"no {k}: line"))
        if k in ("OFFER", "RETRY") and len(got[k]) > 1:
            refusals.append(_ref("label-twice", f"{k}: appears {len(got[k])} times", got[k][1][1]))
    # OFFER / FAIL / RETRY: v1's own field rules, by parsing a v1-shaped stand-in with ORDER: 1
    v1 = ["B4  STRUCTURE", "ORDER: 1"] + [f"{k}: {v}" for k in ("OFFER", "FAIL", "RETRY") for v, _ in got[k]]
    v1 += ["DONE: after step 1 | x"]
    data = {"offer": None, "fails": [], "retry": None, "no_fail": False, "dones": []}
    try:
        d1 = P.parse_b4("\n".join(v1))
        data.update({k: d1[k] for k in ("offer", "fails", "retry", "no_fail")})
    except P.Refused as e:
        refusals += [r for r in e.refusals if r["code"] != "missing-label"]
    lettered = [v for v, _ in got["DONE"] if v and re.match(r"^[A-Z]\s*\|", v)]
    if lettered and len(lettered) != len(got["DONE"]):
        refusals.append(_ref("field-shape", "DONE: every line lettered when there are ways, or one unlettered line"))
    for v, no in got["DONE"]:
        f = P._fields(v, 2) if v and lettered else None
        if lettered:
            if not f or not re.fullmatch(r"[A-Z]", f[0]) or not f[1]:
                refusals.append(_ref("field-shape", "DONE: must be '<letter> | <what has changed>'", no))
            else:
                data["dones"].append({"outcome": f[0], "changed": f[1]})
        elif v:
            if "after step" in v.lower():
                refusals.append(_ref("field-shape", "DONE: says only what has changed; its step is written by the "
                                                    "harness in v2", no))
            data["dones"].append({"outcome": "", "changed": v.strip()})
        else:
            refusals.append(_ref("empty-field", "DONE: is empty", no))
    if not lettered and len(got["DONE"]) > 1:
        refusals.append(_ref("label-twice", f"DONE: appears {len(got['DONE'])} times with no letters"))
    _check_letters([d["outcome"] for d in data["dones"] if d["outcome"]], refusals, "DONE lines")
    return _finish("B4", refusals, state, data)


# ---------------------------------------------------------------- B6
def parse_b6(text: str) -> dict:
    refusals, state, seen, mode = [], {}, {}, None
    sc = {"speaker": "", "says": [], "answers": [], "holds_back": "", "open": ""}
    for no, ln in _body("B6", text, refusals, state):
        s = ln.strip()
        single = next((k for k in ("SPEAKER", "HOLDS BACK", "OPEN") if P._label(s, k) is not None), None)
        if single:
            if single in seen:
                refusals.append(_ref("label-twice", f"{single}: appears twice", no))
            seen[single], mode = no, None
            v = P._label(s, single)
            if not v:
                refusals.append(_ref("empty-field", f"{single}: is empty (write the word nothing)", no))
            sc[{"SPEAKER": "speaker", "HOLDS BACK": "holds_back", "OPEN": "open"}[single]] = v
            continue
        if s in ("SAYS:", "THE HERO CAN:"):
            if s in seen:
                refusals.append(_ref("label-twice", f"{s} appears twice", no))
            seen[s], mode = no, s
            continue
        d = re.match(r"^-\s*(.*)$", s)
        if d and mode == "SAYS:":
            if not d.group(1).strip():
                refusals.append(_ref("empty-field", "an empty SAYS line", no))
            sc["says"].append(d.group(1).strip())
            continue
        if d and mode == "THE HERO CAN:":
            f = P._fields(d.group(1), 2)
            if f is None or not all(f):
                refusals.append(_ref("field-shape", f"an answer needs '<what the hero answers or does> | <what "
                                                    f"follows>': {s[:60]!r}", no))
            else:
                lm = re.match(r"^([A-Z]):\s+(.*)$", f[0])
                sc["answers"].append({"way": lm.group(1) if lm else "", "answer": lm.group(2) if lm else f[0],
                                      "follows": f[1]})
            continue
        refusals.append(_ref("stray-line", f"no place for {s[:60]!r}", no))
    if not any(r["code"] == "missing-label" for r in refusals):
        for lab in ("SPEAKER", "SAYS:", "THE HERO CAN:", "HOLDS BACK", "OPEN"):
            if lab not in seen:
                refusals.append(_ref("missing-label", f"no {lab.rstrip(':')}: line"))
    if "SAYS:" in seen and not sc["says"]:
        refusals.append(_ref("empty-field", "SAYS: has no line"))
    if len(sc["says"]) > SAYS_MAX:
        refusals.append(_ref("too-many", f"SAYS has {len(sc['says'])} lines; at most {SAYS_MAX}"))
    if "THE HERO CAN:" in seen and not sc["answers"]:
        refusals.append(_ref("empty-field", "THE HERO CAN: has no answer"))
    if len(sc["answers"]) > ANSWERS_MAX:
        refusals.append(_ref("too-many", f"THE HERO CAN has {len(sc['answers'])} answers; at most {ANSWERS_MAX}"))
    for line in sc["says"] + [a["answer"] for a in sc["answers"]]:
        if QUOTES.search(line):
            refusals.append(_ref("speech-in-scene", f"a scene says what is got across, never the words: {line[:60]!r}"))
    for k in ("holds_back", "open"):
        if sc[k].strip().lower() == S.NOTHING:
            sc[k] = ""
    return _finish("B6", refusals, state, sc)


PARSERS = {"B1": parse_b1, "B1W": parse_b1w, "B1H": parse_b1h, "B4": parse_b4, "B6": parse_b6}


def parse(step: str, text: str) -> dict:
    return PARSERS[step](text)


# ---------------------------------------------------------------- the harness join
def join_ways(b1: dict, way_beats: dict) -> dict:
    """The joined plan: shared beats 1..k, then each way's beats numbered on, in letter order."""
    beats = [b["text"] for b in b1["beats"]]
    outcomes = []
    for w in b1["ways"]:
        own = [b["text"] for b in way_beats.get(w["letter"], [])]
        nums = list(range(len(beats) + 1, len(beats) + len(own) + 1))
        beats += own
        outcomes.append({"letter": w["letter"], "choice": w["choice"], "beats": nums})
    return {"beats": beats, "fails": b1["fails"], "no_fail": b1["no_fail"], "outcomes": outcomes,
            "shared": list(range(1, len(b1["beats"]) + 1))}


def render_b1_v1(plan: dict) -> str:
    out = ["B1  WHAT HAPPENS", "BEATS:"] + [f"{i}. {t}" for i, t in enumerate(plan["beats"], 1)]
    out += ["FAILS: nothing"] if plan["no_fail"] else ["FAILS:"] + [f"- {f['act']} | {f['why']}" for f in plan["fails"]]
    if plan["outcomes"]:
        out += ["OUTCOMES:"] + [f"- {o['letter']} | {o['choice']} | beats: {', '.join(map(str, o['beats']))}"
                                for o in plan["outcomes"]]
    return "\n".join(out) + "\n"


def complete_b4(b4: dict, plan: dict) -> dict:
    """v2 B4 + the plan -> v1 B4 data: ORDER = the shared beats (all beats when one way), BRANCH per way, DONE steps."""
    ways = plan["outcomes"]
    order = plan["shared"] if ways else list(range(1, len(plan["beats"]) + 1))
    done_by = {d["outcome"]: d for d in b4["dones"]}
    if ways:
        branches = [{"letter": w["letter"], "after_step": order[-1], "steps": w["beats"]} for w in ways]
        dones = [{"outcome": w["letter"], "after_step": w["beats"][-1] if w["beats"] else order[-1],
                  "changed": done_by.get(w["letter"], {}).get("changed", "")} for w in ways]
    else:
        branches = []
        dones = [{"outcome": "", "after_step": order[-1],
                  "changed": (b4["dones"][0]["changed"] if b4["dones"] else "")}]
    return {"offer": b4["offer"], "order": order, "branches": branches, "fails": b4["fails"], "retry": b4["retry"],
            "no_fail": b4["no_fail"], "dones": dones}


def render_b4_v1(b: dict) -> str:
    o = b["offer"] or {}
    out = ["B4  STRUCTURE", f"OFFER: {o.get('giver', '')} | {o.get('action', '')} | {o.get('who', '')}",
           "ORDER: " + " > ".join(map(str, b["order"]))]
    out += [f"BRANCH: {w['letter']} | after step {w['after_step']} | " + " > ".join(map(str, w["steps"]))
            for w in b["branches"]]
    if b["no_fail"]:
        out += ["FAIL: nothing", "RETRY: nothing"]
    else:
        out += [f"FAIL: during step {f['during_step']} | {f['action']} | {f['who']} | because {f['because']}"
                for f in b["fails"]]
        r = b["retry"] or {}
        out.append(f"RETRY: {r.get('sends_back', '')} | {r.get('action', '')} | {r.get('who', '')} | "
                   f"returns to step {r.get('returns_to_step', '')}")
    for d in b["dones"]:
        out.append(f"DONE: {d['outcome'] + ' | ' if d['outcome'] else ''}after step {d['after_step']} | {d['changed']}")
    return "\n".join(out) + "\n"


def scenes_to_make(b2: dict, b4: dict) -> list:
    """The item list of scenes, derived from the mechanics (never a model): the offer; every step that ends on a
    conversation; the retry moment when it is a conversation."""
    out = []
    if b4.get("offer"):
        out.append({"id": "B6-offer", "speaker": b4["offer"]["giver"], "when": "the task is offered"})
    for s in b2["steps"]:
        if s["ends_when"] in SCENE_ACTIONS:
            out.append({"id": f"B6-step{s['n']}", "speaker": s["who_or_what"],
                        "when": f"the hero {s['ends_when']} {s['who_or_what']}", "step": s["n"],
                        "choice": s["ends_when"] == "chooses in a conversation"})
    r = b4.get("retry")
    if r and r.get("action") in SCENE_ACTIONS:
        out.append({"id": "B6-retry", "speaker": r["who"], "when": "the second chance after a fail"})
    return out


def choice_step(b4v1: dict):
    return b4v1["order"][-1] if b4v1["branches"] else None


def scene_fits(scene: dict, item: dict, ways: list, choice_n) -> list:
    """Refusals (code scene-ways) for the scene in which the hero chooses: one answer per way, by letter."""
    if choice_n is None or item.get("step") != choice_n:
        return []
    got = [a["way"] for a in scene["answers"]]
    want = [w["letter"] for w in ways]
    if got != want:
        return [_ref("scene-ways", f"the choice scene's answers are lettered {got}; the ways are {want}")]
    return []
