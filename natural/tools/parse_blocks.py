"""Turn each thinking step's labelled text block into data, or refuse it by name (bootstrap S4).

One function per step: `parse_b1(text)` .. `parse_b5(text)`, or `parse(step, text)`. Each returns the block's data
with ids minted HERE (the model never writes one: AGENTS rule 7):

    B1  beats beat1.., fails risk1.., outcomes outcomeA..     B2  steps s1..    B3  places place1..
    B4  offer, branches branchA.., fails fail1.., retry, dones doneA.. (done = the one DONE of a quest
        with one way to finish)                                B5  parts p1..

or raises `Refused` carrying every refusal found, each with a code:

    missing-label     a header or label the shape needs is absent
    label-twice       a header or label that must appear once appears again
    numbers-not-1-to-n  STEP / PART / beat numbers are not 1, 2, 3 .. n in order
    empty-field       a label or item with nothing after it
    field-shape       a field that does not have its shape (HOW MANY not a number, FAIL without "during step" ..)
    stray-line        a line the block's shape has no place for (preamble, commentary, markdown, a second block)
    branch-shape      the ways to finish do not fit together: one OUTCOMES/BRANCH line alone, letters not A, B, C ..
                      in order, a beat or step in two ways, a shared beat after a way's beats, a BRANCH that does not
                      start after ORDER's last step, a DONE per way missing or not after that way's last step

Branching outcomes (owner 2026-11-18): B1 OUTCOMES and B4 BRANCH are optional; a quest with one way to finish
writes neither and has one DONE without a letter, exactly as before.
No fail (owner 2026-11-19, "allow no fail"): a plot that gives no way to fail writes `FAILS: nothing` in B1 and
`FAIL: nothing` + `RETRY: nothing` in B4; the data then has `fails: []`, `retry: None` and `no_fail: true`.

A thinking section (<think> .. </think>, or an unclosed <think> to the end) is stripped first. One ``` fence that
wraps the WHOLE answer is stripped too and recorded as `fenced: true` in the data (measured, not refused - review of
T0, 2026-11-17). Line endings and surrounding whitespace are forgiven; nothing else is. The parser judges no wording (AGENTS rule 1) and knows no action
list: whether a phrase is allowed is the scorer's question (criterion 2).
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import block_shapes as S  # noqa: E402

THINK = re.compile(r"<think\b[^>]*>.*?</think>", re.S | re.I)
OPEN_THINK = re.compile(r"<think\b[^>]*>.*\Z", re.S | re.I)


class Refused(Exception):
    def __init__(self, step: str, refusals: list):
        self.step = step
        self.refusals = refusals
        super().__init__(f"{step}: " + "; ".join(f"{r['code']}: {r['detail']}" for r in refusals))


def strip_thinking(text: str) -> str:
    t = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    t = THINK.sub("", t)
    t = OPEN_THINK.sub("", t)
    return t


def _ref(code: str, detail: str, line: int = 0) -> dict:
    return {"code": code, "detail": detail, "line": line}


def _header_re(step: str):
    num, title = S.HEADERS[step].split(None, 1)
    return re.compile(r"^\s*" + num + r"\s+" + re.escape(title) + r"\s*$")


FENCE_OPEN = re.compile(r"^\s*```[A-Za-z0-9_-]*\s*$")
FENCE_CLOSE = re.compile(r"^\s*```\s*$")


def unfence(text: str):
    """(text, True) when the WHOLE answer is wrapped in one ``` fence: the fence is measured, not refused
    (review of T0, 2026-11-17, fix 3). A fence that wraps only part of the answer is left for stray-line."""
    lines = text.split("\n")
    idx = [i for i, ln in enumerate(lines) if ln.strip()]
    if len(idx) >= 2 and FENCE_OPEN.match(lines[idx[0]]) and FENCE_CLOSE.match(lines[idx[-1]]):
        inner = lines[idx[0] + 1:idx[-1]]
        if not any(ln.strip().startswith("```") for ln in inner):
            return "\n".join(inner), True
    return text, False


def _body(step: str, text: str, refusals: list, state: dict) -> list:
    """The block's lines after its header, as (line_no, text) with blanks dropped. Refuses a missing or repeated
    header and anything before it. Records in `state` whether one fence wrapped the whole answer."""
    body, state["fenced"] = unfence(strip_thinking(text))
    lines = body.split("\n")
    hre = _header_re(step)
    at = [i for i, ln in enumerate(lines) if hre.match(ln)]
    if not at:
        refusals.append(_ref("missing-label", f"no header line {S.HEADERS[step]!r}"))
        return []
    if len(at) > 1:
        refusals.append(_ref("label-twice", f"the header {S.HEADERS[step]!r} appears {len(at)} times",
                             at[1] + 1))
    for i in range(at[0]):
        if lines[i].strip():
            refusals.append(_ref("stray-line", f"text before the header: {lines[i].strip()[:60]!r}", i + 1))
    return [(i + 1, ln.rstrip()) for i, ln in enumerate(lines) if i > at[0] and ln.strip() and i not in at[1:]]


def _label(line: str, label: str):
    """'ENDS WHEN: kills' -> 'kills' for label 'ENDS WHEN'; None when the line is not that label."""
    m = re.match(r"^\s*" + re.escape(label) + r"\s*:(.*)$", line)
    return m.group(1).strip() if m else None


def _numbers_ok(nums: list) -> bool:
    return nums == list(range(1, len(nums) + 1))


def _fields(value: str, n: int):
    parts = [p.strip() for p in value.split("|")]
    return parts if len(parts) == n else None


def _list_after(word: str, value: str):
    """'beats: 4, 5 and 6' -> [4, 5, 6] for word 'beats'; None when the field is not that shape."""
    m = re.fullmatch(word + r"\s*:\s*(\d+(?:\s*(?:,|and|>)\s*\d+)*)", value.strip(), re.I)
    return [int(x) for x in re.findall(r"\d+", m.group(1))] if m else None


def _ways_fit(step: str, what: str, ways: list, all_nums: list, refusals: list, shared=None) -> None:
    """The ways to finish fit together (code branch-shape): two or more, lettered A, B, C .. in order, each with its
    own non-empty numbers that exist, no number in two ways, and every shared number (not in any way) before every
    way's numbers. `shared` is the shared list when the block states it (B4 ORDER); else it is what is left (B1)."""
    def bad(detail, line=0):
        refusals.append(_ref("branch-shape", detail, line))
    line = ways[0].get("line", 0)
    if len(ways) < 2:
        bad(f"one way to finish alone is not a choice: write two or more, or none", line)
    letters = [w["letter"] for w in ways]
    if letters != list(S.OUTCOME_LETTERS[:len(ways)]):
        bad(f"the ways are lettered {letters}, not {list(S.OUTCOME_LETTERS[:len(ways)])}", line)
    used = {}
    for w in ways:
        nums = w["beats"] if "beats" in w else w["steps"]
        if not nums:
            bad(f"way {w['letter']} has no {what}", w.get("line", 0))
        for n in nums:
            if all_nums and n not in all_nums:
                bad(f"way {w['letter']} names {what} {n}, which the block does not have", w.get("line", 0))
            if n in used:
                bad(f"{what} {n} is in way {used[n]} and way {w['letter']}", w.get("line", 0))
            used.setdefault(n, w["letter"])
    if shared is None:
        shared = [n for n in all_nums if n not in used]
    else:
        for n in shared:
            if n in used:
                bad(f"{what} {n} is shared (in ORDER) and in way {used[n]}", line)
    if shared and used and max(shared) > min(used):
        bad(f"the shared {what}s {shared} must all come before the ways' {what}s {sorted(used)}", line)


def _finish(step: str, refusals: list, state: dict, data: dict) -> dict:
    if refusals:
        raise Refused(step, refusals)
    data["step"] = step
    data["fenced"] = bool(state.get("fenced"))
    return data


# ---------------------------------------------------------------- B1
def parse_b1(text: str) -> dict:
    refusals, beats, fails, outcomes, state = [], [], [], [], {}
    seen, mode, no_fail = {}, None, False
    for no, ln in _body("B1", text, refusals, state):
        s = ln.strip()
        if re.fullmatch(r"FAILS:\s*" + S.NOTHING, s, re.I):
            if "FAILS:" in seen:
                refusals.append(_ref("label-twice", "FAILS: appears twice", no))
            seen["FAILS:"] = no
            mode, no_fail = "FAILS-NOTHING", True
            continue
        if s in ("BEATS:", "FAILS:", "OUTCOMES:"):
            if s in seen:
                refusals.append(_ref("label-twice", f"{s} appears twice", no))
            seen[s] = no
            mode = s
            continue
        m = re.match(r"^(\d+)[.)]\s*(.*)$", s)
        if mode == "BEATS:" and m:
            if not m.group(2).strip():
                refusals.append(_ref("empty-field", f"beat {m.group(1)} is empty", no))
            beats.append((int(m.group(1)), m.group(2).strip(), no))
            continue
        m = re.match(r"^-\s*(.*)$", s)
        if mode == "FAILS:" and m:
            f = _fields(m.group(1), 2)
            if f is None:
                refusals.append(_ref("field-shape", "a FAILS item needs '<what the hero might do> | <why that "
                                                    f"ruins the plan>': {s[:60]!r}", no))
            elif not all(f):
                refusals.append(_ref("empty-field", f"a FAILS item has an empty side: {s[:60]!r}", no))
            else:
                fails.append((f[0], f[1], no))
            continue
        if mode == "FAILS-NOTHING" and m:
            refusals.append(_ref("field-shape", f"FAILS: nothing has an item under it: {s[:60]!r}", no))
            continue
        if mode == "OUTCOMES:" and m:
            f = _fields(m.group(1), 3)
            nums = _list_after("beats", f[2]) if f else None
            if f is None or nums is None or not re.fullmatch(r"[A-Z]", f[0]):
                refusals.append(_ref("field-shape", "an OUTCOMES item needs '<letter> | <what the hero chooses> | "
                                                    f"beats: <numbers>': {s[:60]!r}", no))
            elif not f[1]:
                refusals.append(_ref("empty-field", f"an OUTCOMES item has no choice: {s[:60]!r}", no))
            else:
                outcomes.append({"letter": f[0], "choice": f[1], "beats": nums, "line": no})
            continue
        refusals.append(_ref("stray-line", f"no place for {s[:60]!r}", no))
    header_missing = any(r["code"] == "missing-label" for r in refusals)
    if "OUTCOMES:" in seen and not outcomes and not any(r["code"] == "field-shape" for r in refusals):
        refusals.append(_ref("empty-field", "OUTCOMES: has no item"))
    if outcomes:
        _ways_fit("B1", "beat", outcomes, [b[0] for b in beats], refusals)
    for lab in ("BEATS:", "FAILS:"):
        if lab not in seen and not header_missing:
            refusals.append(_ref("missing-label", f"no {lab} line"))
    if "BEATS:" in seen and not beats:
        refusals.append(_ref("empty-field", "BEATS: has no numbered beat"))
    if "FAILS:" in seen and not fails and not no_fail and not any(r["code"] == "field-shape" for r in refusals):
        refusals.append(_ref("empty-field", "FAILS: has no item"))
    if beats and not _numbers_ok([b[0] for b in beats]):
        refusals.append(_ref("numbers-not-1-to-n", f"beats are numbered {[b[0] for b in beats]}"))
    return _finish("B1", refusals, state, {
        "beats": [{"id": f"beat{n}", "n": n, "text": t} for n, t, _ in beats],
        "fails": [{"id": f"risk{i}", "act": a, "why": w} for i, (a, w, _) in enumerate(fails, 1)],
        "no_fail": no_fail,
        "outcomes": [{"id": f"outcome{o['letter']}", "letter": o["letter"], "choice": o["choice"], "beats": o["beats"]}
                     for o in outcomes],
    })


# ---------------------------------------------------------------- B2
def parse_b2(text: str) -> dict:
    refusals, steps, cur, state = [], [], None, {}
    for no, ln in _body("B2", text, refusals, state):
        s = ln.strip()
        m = re.match(r"^STEP\s+(\d+)$", s)
        if m:
            cur = {"n": int(m.group(1)), "fields": {}, "line": no}
            steps.append(cur)
            continue
        hit = next((f for f in S.B2_FIELDS if _label(s, f) is not None), None)
        if hit is None or cur is None:
            refusals.append(_ref("stray-line", f"no place for {s[:60]!r}" +
                                 (" (before the first STEP)" if hit and cur is None else ""), no))
            continue
        if hit in cur["fields"]:
            refusals.append(_ref("label-twice", f"STEP {cur['n']} has {hit} twice", no))
            continue
        cur["fields"][hit] = (_label(s, hit), no)
    if not steps and not any(r["code"] == "missing-label" for r in refusals):
        refusals.append(_ref("missing-label", "no STEP line"))
    out = []
    for st in steps:
        for f in S.B2_FIELDS:
            if f not in st["fields"]:
                refusals.append(_ref("missing-label", f"STEP {st['n']} has no {f}", st["line"]))
            elif not st["fields"][f][0]:
                refusals.append(_ref("empty-field", f"STEP {st['n']} {f} is empty", st["fields"][f][1]))
        how = (st["fields"].get("HOW MANY") or ("", 0))[0]
        count = None
        if how:
            if re.fullmatch(r"\d+", how):
                count = int(how)
            elif how.lower() == S.ONE:
                count = 1
            else:
                refusals.append(_ref("field-shape", f"STEP {st['n']} HOW MANY must be digits or 'one', "
                                                    f"not {how!r}", st["fields"]["HOW MANY"][1]))
        g = lambda k: (st["fields"].get(k) or ("", 0))[0]  # noqa: E731
        also, also_who = g("ALSO HAPPENS"), ""
        if also and also.strip().lower() != S.NOTHING:
            f = _fields(also, 2)
            if f is None:
                refusals.append(_ref("field-shape", f"STEP {st['n']} ALSO HAPPENS must be '<phrase> | <who or what>' "
                                                    f"or 'nothing', not {also[:50]!r}", st["fields"]["ALSO HAPPENS"][1]))
            elif not all(f):
                refusals.append(_ref("empty-field", f"STEP {st['n']} ALSO HAPPENS has an empty side: {also[:50]!r}",
                                     st["fields"]["ALSO HAPPENS"][1]))
            else:
                also, also_who = f
        out.append({"id": f"s{st['n']}", "n": st["n"], "ends_when": g("ENDS WHEN"),
                    "who_or_what": g("WHO OR WHAT"), "how_many": count, "also_happens": also.strip(),
                    "also_who": also_who})
    if steps and not _numbers_ok([s["n"] for s in steps]):
        refusals.append(_ref("numbers-not-1-to-n", f"steps are numbered {[s['n'] for s in steps]}"))
    return _finish("B2", refusals, state, {"steps": out})


# ---------------------------------------------------------------- B3
def _step_list(value: str):
    m = re.fullmatch(r"steps\s*:\s*([\d\s,]*(?:and\s*\d+)?)", value.strip(), re.I)
    if not m:
        return None
    nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
    return nums or None


def parse_b3(text: str) -> dict:
    refusals, places, seen, state = [], [], None, {}
    for no, ln in _body("B3", text, refusals, state):
        s = ln.strip()
        if s == "PLACES:":
            if seen:
                refusals.append(_ref("label-twice", "PLACES: appears twice", no))
            seen = no
            continue
        m = re.match(r"^-\s*(.*)$", s)
        if seen and m:
            f = _fields(m.group(1), 3)
            if f is None:
                refusals.append(_ref("field-shape", "a place needs '<designation> | <what it is> | steps: "
                                                    f"<numbers>': {s[:60]!r}", no))
                continue
            if not f[0] or not f[1]:
                refusals.append(_ref("empty-field", f"a place has an empty field: {s[:60]!r}", no))
                continue
            nums = _step_list(f[2])
            if nums is None:
                refusals.append(_ref("field-shape", f"the third field must be 'steps: <numbers>', not "
                                                    f"{f[2][:40]!r}", no))
                continue
            places.append({"id": f"place{len(places) + 1}", "designation": f[0], "what": f[1], "steps": nums})
            continue
        refusals.append(_ref("stray-line", f"no place for {s[:60]!r}", no))
    if seen is None and not any(r["code"] == "missing-label" for r in refusals):
        refusals.append(_ref("missing-label", "no PLACES: line"))
    elif seen and not places and not any(r["code"] in ("field-shape", "empty-field") for r in refusals):
        refusals.append(_ref("empty-field", "PLACES: has no place"))
    return _finish("B3", refusals, state, {"places": places})


# ---------------------------------------------------------------- B4
def _after(prefix: str, value: str):
    m = re.match(r"^" + re.escape(prefix) + r"\b\s*(.*)$", value.strip(), re.I)
    return m.group(1).strip() if m else None


def _num_after(prefix: str, value: str):
    rest = _after(prefix, value)
    return int(rest) if rest is not None and re.fullmatch(r"\d+", rest) else None


def parse_b4(text: str) -> dict:
    keys = S.B4_ONCE + S.B4_MANY + S.B4_OPTIONAL
    refusals, got, state = [], {k: [] for k in keys}, {}
    for no, ln in _body("B4", text, refusals, state):
        s = ln.strip()
        hit = next((k for k in got if _label(s, k) is not None), None)
        if hit is None:
            refusals.append(_ref("stray-line", f"no place for {s[:60]!r}", no))
            continue
        got[hit].append((_label(s, hit), no))
    header_missing = any(r["code"] == "missing-label" for r in refusals)
    for k in keys:
        if not got[k] and not header_missing and k not in S.B4_OPTIONAL:
            refusals.append(_ref("missing-label", f"no {k}: line"))
        if k in S.B4_ONCE and len(got[k]) > 1:
            refusals.append(_ref("label-twice", f"{k}: appears {len(got[k])} times", got[k][1][1]))
        for v, no in got[k]:
            if not v:
                refusals.append(_ref("empty-field", f"{k}: is empty", no))
    data = {"offer": None, "order": [], "branches": [], "fails": [], "retry": None, "dones": [], "done": None}

    def shape(k, no, want):
        refusals.append(_ref("field-shape", f"{k}: must be {want}", no))

    for v, no in got["OFFER"][:1]:
        f = _fields(v, 3) if v else None
        if not f or not all(f):
            if v:
                shape("OFFER", no, "'<who gives the task> | <action> | <who or what>'")
        else:
            data["offer"] = {"id": "offer", "giver": f[0], "action": f[1], "who": f[2]}
    for v, no in got["ORDER"][:1]:
        if v and re.fullmatch(r"\d+(\s*>\s*\d+)*", v):
            data["order"] = [int(x) for x in re.findall(r"\d+", v)]
        elif v:
            shape("ORDER", no, "step numbers joined by ' > '")
    branch_ok = True
    for v, no in got["BRANCH"]:
        f = _fields(v, 3) if v else None
        after = _num_after("after step", f[1]) if f else None
        if not f or not re.fullmatch(r"[A-Z]", f[0]) or after is None or not re.fullmatch(r"\d+(\s*>\s*\d+)*", f[2]):
            branch_ok = False
            if v:
                shape("BRANCH", no, "'<letter> | after step <n> | <step numbers joined by \" > \">'")
        else:
            data["branches"].append({"id": f"branch{f[0]}", "letter": f[0], "after_step": after,
                                     "steps": [int(x) for x in re.findall(r"\d+", f[2])], "line": no})
    fail_nothing = [no for v, no in got["FAIL"] if v and v.strip().lower() == S.NOTHING]
    retry_nothing = bool(got["RETRY"]) and (got["RETRY"][0][0] or "").strip().lower() == S.NOTHING
    if fail_nothing and len(got["FAIL"]) > 1:
        shape("FAIL", fail_nothing[0], "'nothing' on the only FAIL line, or a fail on each line - not both")
    if fail_nothing and got["RETRY"] and not retry_nothing:
        shape("RETRY", got["RETRY"][0][1], "'nothing' when FAIL is nothing (no fail, no second chance)")
    if retry_nothing and got["FAIL"] and not fail_nothing:
        shape("RETRY", got["RETRY"][0][1], "a second chance after the fail, not 'nothing', when there is a FAIL")
    data["no_fail"] = bool(fail_nothing) and retry_nothing
    for i, (v, no) in enumerate(got["FAIL"], 1):
        if no in fail_nothing:
            continue
        f = _fields(v, 4) if v else None
        during = _num_after("during step", f[0]) if f else None
        why = _after("because", f[3]) if f else None
        if not f or during is None or not f[1] or not f[2] or not why:
            if v:
                shape("FAIL", no, "'during step <n> | <action> | <who or what> | because <reason>'")
        else:
            data["fails"].append({"id": f"fail{i}", "during_step": during, "action": f[1], "who": f[2],
                                  "because": why})
    for v, no in got["RETRY"][:1]:
        if retry_nothing:
            continue
        f = _fields(v, 4) if v else None
        back = _num_after("returns to step", f[3]) if f else None
        if not f or not f[0] or not f[1] or not f[2] or back is None:
            if v:
                shape("RETRY", no, "'<what sends the hero back> | <action> | <who or what> | returns to step <n>'")
        else:
            data["retry"] = {"id": "retry", "sends_back": f[0], "action": f[1], "who": f[2],
                             "returns_to_step": back}
    ways = bool(got["BRANCH"])
    for v, no in got["DONE"]:
        f = _fields(v, 3 if ways else 2) if v else None
        letter = f[0] if f and ways else ""
        after = _num_after("after step", f[-2]) if f else None
        if not f or after is None or not f[-1] or (ways and not re.fullmatch(r"[A-Z]", letter)):
            if v:
                shape("DONE", no, "'<letter> | after step <n> | <what has changed>' (one per BRANCH)" if ways
                      else "'after step <n> | <what has changed>'")
        else:
            data["dones"].append({"id": f"done{letter}", "outcome": letter, "after_step": after, "changed": f[-1],
                                  "line": no})
    if not ways and len(got["DONE"]) > 1:
        refusals.append(_ref("label-twice", f"DONE: appears {len(got['DONE'])} times with no BRANCH",
                             got["DONE"][1][1]))
    if ways and branch_ok and data["branches"]:
        br = data["branches"]
        _ways_fit("B4", "step", br, [], refusals, shared=data["order"])
        last = data["order"][-1] if data["order"] else None
        for w in br:
            if w["after_step"] != last:
                refusals.append(_ref("branch-shape", f"BRANCH {w['letter']} starts after step {w['after_step']}, "
                                                     f"not after ORDER's last step {last}", w["line"]))
        dl = [d["outcome"] for d in data["dones"]]
        if sorted(dl) != sorted(w["letter"] for w in br) or len(set(dl)) != len(dl):
            refusals.append(_ref("branch-shape", f"one DONE per BRANCH is needed: BRANCH {[w['letter'] for w in br]}, "
                                                 f"DONE {dl}"))
        for d in data["dones"]:
            w = next((w for w in br if w["letter"] == d["outcome"]), None)
            if w and w["steps"] and d["after_step"] != w["steps"][-1]:
                refusals.append(_ref("branch-shape", f"DONE {d['outcome']} is after step {d['after_step']}, not after "
                                                     f"BRANCH {d['outcome']}'s last step {w['steps'][-1]}", d["line"]))
    for x in data["branches"] + data["dones"]:
        x.pop("line", None)
    if len(data["dones"]) == 1 and not ways:
        data["done"] = data["dones"][0]
    return _finish("B4", refusals, state, data)


# ---------------------------------------------------------------- B5
def parse_b5(text: str) -> dict:
    refusals, parts, cur, state = [], [], None, {}
    for no, ln in _body("B5", text, refusals, state):
        s = ln.strip()
        m = re.match(r"^PART\s+(\d+)$", s)
        if m:
            cur = {"n": int(m.group(1)), "lines": [], "line": no}
            parts.append(cur)
            continue
        if cur is None:
            refusals.append(_ref("stray-line", f"text before the first PART: {s[:60]!r}", no))
            continue
        cur["lines"].append(s)
    if not parts and not any(r["code"] == "missing-label" for r in refusals):
        refusals.append(_ref("missing-label", "no PART line"))
    for p in parts:
        if not p["lines"]:
            refusals.append(_ref("empty-field", f"PART {p['n']} has no text", p["line"]))
    if parts and not _numbers_ok([p["n"] for p in parts]):
        refusals.append(_ref("numbers-not-1-to-n", f"parts are numbered {[p['n'] for p in parts]}"))
    return _finish("B5", refusals, state, {"parts": [{"id": f"p{p['n']}", "n": p["n"], "text": " ".join(p["lines"])}
                                              for p in parts]})


PARSERS = {"B1": parse_b1, "B2": parse_b2, "B3": parse_b3, "B4": parse_b4, "B5": parse_b5}


def parse(step: str, text: str) -> dict:
    return PARSERS[step](text)


def parse_dir(d: Path) -> dict:
    """{'B1': data | {'refused': [...]}, ...} for every B<k>.txt present in a folder."""
    out = {}
    for step in S.STEPS:
        p = Path(d) / f"{step}.txt"
        if not p.exists():
            continue
        try:
            out[step] = parse(step, p.read_text(encoding="utf-8"))
        except Refused as e:
            out[step] = {"step": step, "refused": e.refusals}
    return out


if __name__ == "__main__":
    import json
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if target is None:
        print(__doc__)
        sys.exit(2)
    res = parse_dir(target)
    print(json.dumps(res, indent=2))
    sys.exit(1 if any("refused" in v for v in res.values()) or len(res) < 5 else 0)
