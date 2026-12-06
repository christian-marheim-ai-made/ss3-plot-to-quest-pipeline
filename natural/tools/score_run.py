"""Score a run of the five structure steps against the eight criteria of bootstrap 5a. Refuses; never passes a text.

A run is a folder holding B1.txt .. B5.txt (a model's raw outputs, or the answer key). Each criterion gives:
    ok    True  - hard: PASS     / reported: FULL (the T0 sense of "full marks")
          False - hard: REFUSED  / reported: SHORT (a number for the operator, not a verdict)
          None  - n/a: a block it needs is missing or did not parse (criterion 1 says which)
    partial  True when it was scored on only some of the blocks it reads

Hard (a refusal): 1 format, 2 allowed actions, 3 nothing invented, 6 alignment.
Reported (numbers for the owner): 3b new words (inside 3), 4 the owner's plot kept, 5 separation, 7 stability,
8 closeness to the answer key. The operator judges; these only flag (AGENTS rule 1).

    python -I natural/tools/score_run.py <run folder> [--key <answer-key folder>] [--write]
    python -I natural/tools/score_run.py --round <run folder> <run folder> ... [--write-round <file.md>]
    python -I natural/tools/score_run.py <folder> --expect-full     # exit 0 only if 8 of 8 are PASS/FULL

Exit 1 when any hard criterion refuses (or, with --expect-full, when any criterion is short of full).
"""
import argparse
import itertools
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import block_shapes as S  # noqa: E402
import parse_blocks as P  # noqa: E402
import vocab as V  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PLOT = ROOT / "natural" / "inputs" / "lantern" / "quest-1-plot.md"
QUEST_DIR = ROOT / "natural" / "runs" / "lantern-demo"
KEY = QUEST_DIR / "answer-key"
FACTS = QUEST_DIR / "plot-facts.tsv"

NAMES = {"1": "format", "2": "allowed actions", "3": "nothing invented", "4": "the owner's plot kept",
         "5": "separation", "6": "alignment", "7": "stability", "8": "closeness to the answer key"}
HARD = ("1", "2", "3", "6")
CRITERIA = ("1", "2", "3", "4", "5", "6", "7", "8")

# Words 3b does not count as "new things": function words, and the pipeline's own word for the player character.
STOP = set("""a an the of and or nor but if then than so as at by for from in into on onto to with without within
his her their its it he she they them him himself herself itself themselves this that these those there here who whom
whose which what where wherever when while whom one several another other others each every all some any no not
is are was were be been being does do did must may can could would should will shall say says said
hero""".split())

WORD = re.compile(r"[A-Za-z][A-Za-z0-9'’-]*")


# ---------------------------------------------------------------- context
def owner_plot(path: Path = PLOT) -> str:
    """The owner's verbatim words only: between the first two '---' lines (the agent's notes below are not his)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    rules = [i for i, ln in enumerate(lines) if ln.strip() == "---"]
    if len(rules) < 2:
        raise ValueError(f"{path}: expected the owner's verbatim part between two '---' lines")
    return "\n".join(lines[rules[0] + 1:rules[1]])


def base_word(tok: str) -> str:
    t = tok.lower().replace("’", "'")
    t = re.sub(r"'s$|'$", "", t)
    return t


def word_set(text: str) -> set:
    return {base_word(t) for t in WORD.findall(text)}


def in_words(w: str, words: set) -> bool:
    if w in words:
        return True
    for suffix in ("es", "s"):
        if w.endswith(suffix) and w[: -len(suffix)] in words:
            return True
    return "-" in w and all(p in words for p in w.split("-") if p)


def load_facts(path: Path = FACTS) -> list:
    rows = []
    lines = path.read_text(encoding="utf-8").splitlines()
    head = lines[0].split("\t")
    for ln in lines[1:]:
        if not ln.strip():
            continue
        cells = (ln.split("\t") + [""] * len(head))[: len(head)]
        rows.append(dict(zip(head, (c.strip() for c in cells))))
    return rows


def context(key_dir: Path = KEY, plot_path: Path = PLOT, facts_path=FACTS) -> dict:
    """key_dir None = no answer key (criterion 8 n/a); facts_path None = no plot facts (criterion 4 n/a)."""
    rows = V.load_actions()
    plot = owner_plot(plot_path)
    plot_words = word_set(plot)
    label_words = {w.lower() for w in S.LABEL_WORDS} | {s.lower() for s in S.STEPS}
    key = P.parse_dir(key_dir) if key_dir else {}
    bad = [s for s, d in key.items() if "refused" in d]
    if key_dir and (bad or len(key) < 5):
        raise SystemExit(f"the answer key in {key_dir} does not parse ({bad or 'missing blocks'}); fix it first")
    return {"facts": V.offered(rows, "fact"), "effects": V.offered(rows, "effect"),
            "plot_words": plot_words, "allow": plot_words | label_words, "label_words": label_words,
            "plot_facts": load_facts(facts_path) if facts_path else [], "key": key}


# ---------------------------------------------------------------- helpers
def result(cid, ok, value, details=(), partial=False):
    return {"id": cid, "name": NAMES[cid], "kind": "hard" if cid in HARD else "reported",
            "ok": ok, "value": value, "details": list(details), "partial": bool(partial)}


def good(parsed: dict, step: str):
    d = parsed.get(step)
    return d if d and "refused" not in d else None


def capitals_outside(text: str, allow: set) -> list:
    """Capitalised words that are not sentence-initial and not in the allow-list. A word is sentence-initial when
    it starts a line, a list item, a label's value, a field after '|', a sentence, or a quotation."""
    hits = []
    for no, line in enumerate(P.strip_thinking(text).split("\n"), 1):
        for m in WORD.finditer(line):
            tok = m.group(0)
            if not tok[0].isupper():
                continue
            before = line[: m.start()].rstrip()
            initial = (not before or before[-1] in ".!?:|\"'(“‘-"
                       or re.fullmatch(r"\d+[.)]", before.strip()) is not None)
            if initial:
                continue
            if not in_words(base_word(tok), allow):
                hits.append(f"line {no}: {tok}")
    return hits


def levenshtein(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def play_order(b4) -> list:
    """Every step in the order B4 gives: ORDER, then each BRANCH's steps, way A first."""
    return (b4["order"] + [n for w in b4.get("branches", []) for n in w["steps"]]) if b4 else []


def last_steps(b4, by_n: dict) -> list:
    """The step(s) a quest can end on: each BRANCH's last step, else ORDER's last (else the highest step)."""
    if b4 and b4.get("branches"):
        return [w["steps"][-1] for w in b4["branches"] if w["steps"] and w["steps"][-1] in by_n]
    order = [n for n in ((b4["order"] if b4 else []) or sorted(by_n)) if n in by_n]
    return order[-1:]


def action_sequence(parsed: dict, ctx: dict):
    """The ENDS WHEN actions in the order the hero does them (B4's ORDER, then its BRANCHes, when it parsed; else
    step numbers)."""
    b2 = good(parsed, "B2")
    if not b2:
        return None
    by_n = {s["n"]: s for s in b2["steps"]}
    b4 = good(parsed, "B4")
    order = [n for n in play_order(b4) if n in by_n] or sorted(by_n)
    return [V.norm(by_n[n]["ends_when"]) for n in order]


def fail_actions(parsed: dict, ctx: dict) -> list:
    b4 = good(parsed, "B4")
    return [V.norm(f["action"]) for f in (b4["fails"] if b4 else [])]


def retry_action(parsed: dict, ctx: dict):
    b4 = good(parsed, "B4")
    return V.norm(b4["retry"]["action"]) if b4 and b4["retry"] else None


# ---------------------------------------------------------------- criteria 1-6, 8 (one run)
def c1(parsed):
    missing = [s for s in S.STEPS if s not in parsed]
    refused = [(s, r) for s in S.STEPS if s in parsed and "refused" in parsed[s] for r in parsed[s]["refused"]]
    det = [f"{s}: missing" for s in missing] + [f"{s}: {r['code']}: {r['detail']}" for s, r in refused]
    n = 5 - len(missing) - len({s for s, _ in refused})
    fenced = [s for s in S.STEPS if s in parsed and parsed[s].get("fenced")]
    det += [f"{s}: the whole answer was wrapped in a ``` fence (stripped, measured, not refused)" for s in fenced]
    r = result("1", not (missing or refused), f"{n}/5 blocks parse; {len(fenced)} fenced", det)
    r["fenced"] = fenced
    return r


def c2(parsed, ctx):
    facts = {V.norm(p) for p in ctx["facts"]}
    effects = {V.norm(p) for p in ctx["effects"]} | {S.NOTHING}
    det, used = [], 0
    b2, b4 = good(parsed, "B2"), good(parsed, "B4")
    if b2:
        used += 1
        for s in b2["steps"]:
            if V.norm(s["ends_when"]) not in facts:
                det.append(f"B2 STEP {s['n']} ENDS WHEN {s['ends_when']!r} is not a phrase of the action list")
            if V.norm(s["also_happens"]) not in effects:
                det.append(f"B2 STEP {s['n']} ALSO HAPPENS {s['also_happens']!r} is not a phrase of the effect "
                           f"list nor 'nothing'")
    if b4:
        used += 1
        checks = ([("OFFER", b4["offer"]["action"])] if b4["offer"] else []) + \
                 [(f"FAIL {f['id'][4:]}", f["action"]) for f in b4["fails"]] + \
                 ([("RETRY", b4["retry"]["action"])] if b4["retry"] else [])
        for where, text in checks:
            if V.norm(text) not in facts:
                det.append(f"B4 {where} action {text!r} is not a phrase of the action list")
    if not used:
        return result("2", None, "n/a (B2 and B4 did not parse)")
    return result("2", not det, f"{len(det)} word(s) outside the closed lists", det, partial=used < 2)


def c3(texts, parsed, ctx):
    det = []
    for s in S.STEPS:
        if s in texts:
            det += [f"{s} {h}" for h in capitals_outside(texts[s], ctx["allow"])]
    new = []
    b2, b3 = good(parsed, "B2"), good(parsed, "B3")
    fields = ([(f"B2 STEP {x['n']} WHO OR WHAT", x["who_or_what"]) for x in b2["steps"]] if b2 else []) + \
             ([(f"B2 STEP {x['n']} ALSO HAPPENS", x["also_who"]) for x in b2["steps"] if x["also_who"]]
              if b2 else []) + \
             ([(f"B3 {p['id']}", p["designation"] + " " + p["what"]) for p in b3["places"]] if b3 else [])
    for where, text in fields:
        for tok in WORD.findall(text):
            w = base_word(tok)
            if w in STOP or in_words(w, ctx["plot_words"]):
                continue
            new.append(f"{w} ({where})")
    present = [s for s in S.STEPS if s in texts]
    if not present:
        return result("3", None, "n/a (no block)")
    r = result("3", not det, f"{len(det)} invented capitalised word(s); 3b: {len(new)} word(s) in WHO OR WHAT, ALSO HAPPENS and "
                              f"PLACES not in the owner's plot", det,
               partial=len(present) < 5 or not (b2 and b3))
    r["new_words"] = new
    return r


def _contains(text: str, word: str) -> bool:
    return bool(word) and word.lower() in str(text or "").lower()


def block_texts(parsed: dict, only=None) -> list:
    """Every field a parsed block carries, as text (plot fact test 'mentioned'); `only` = one step's block."""
    out = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in ("id", "step", "fenced"):
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    for s in ([only] if only else S.STEPS):
        walk(good(parsed, s))
    return out


def texts_ok(parsed: dict) -> bool:
    return any(good(parsed, s) for s in S.STEPS)


def c4(parsed, ctx):
    b2, b3, b4 = good(parsed, "B2"), good(parsed, "B3"), good(parsed, "B4")
    by_n = {s["n"]: s for s in b2["steps"]} if b2 else {}
    rows, n_ok, n_scored = [], 0, 0
    for f in ctx["plot_facts"]:
        where = []
        t, acts, who, place = f["test"], [V.norm(a) for a in f["action"].split("|") if a], f["who_or_what"], \
            f["place"]
        ok = None
        if t == "offer" and b4:
            ok = bool(b4["offer"]) and _contains(b4["offer"]["giver"], who)
        elif t == "step" and b2:
            def at_place(s):
                return not place or _contains(s["who_or_what"], place) or (b3 and any(
                    s["n"] in p["steps"] and _contains(p["designation"] + " " + p["what"], place)
                    for p in b3["places"]))
            ok = any(V.norm(s["ends_when"]) in acts and _contains(s["who_or_what"], who) and at_place(s)
                     for s in b2["steps"])
        elif t == "last-step" and b2:
            lasts = last_steps(b4, by_n)
            ok = bool(lasts) and all(V.norm(by_n[n]["ends_when"]) in acts and _contains(by_n[n]["who_or_what"], who)
                                     for n in lasts)
        elif t == "mentioned" and texts_ok(parsed):
            where = sorted({s for s in S.STEPS for txt in block_texts(parsed, s) if _contains(txt, who)})
            ok = bool(where)
        elif t == "ways" and b4:
            ok = len(b4.get("branches", [])) >= int(who or 2)
        elif t == "no-fail" and (good(parsed, "B1") or b4):
            ok = all(not b["fails"] for b in (good(parsed, "B1"), b4) if b)
        elif t == "fail" and b4:
            ok = any(V.norm(x["action"]) in acts and _contains(x["who"], who) and x["because"].strip()
                     for x in b4["fails"])
        if ok is not None:
            n_scored += 1
            n_ok += bool(ok)
        rows.append(f"{f['id']} {f['fact']}: " + {True: "kept", False: "NOT kept", None: "n/a"}[ok] +
                    (f" (the word is in {', '.join(where)})" if t == "mentioned" and ok else ""))
    if not n_scored:
        why = "no plot facts written for this quest" if not ctx["plot_facts"] else "B2 and B4 did not parse"
        return result("4", None, f"n/a ({why})", rows)
    total = len(ctx["plot_facts"])
    return result("4", n_ok == total, f"{n_ok} of {total}", rows, partial=n_scored < total)


def c5(parsed, ctx):
    b5, b2 = good(parsed, "B5"), good(parsed, "B2")
    det = []
    labels = sorted(ctx["label_words"])
    mach = re.compile(r"\b(?:" + "|".join(S.MACHINERY) + r")(?:s|es)?\b", re.I)
    if b5:
        for p in b5["parts"]:
            for w in labels:
                if re.search(r"\b" + re.escape(w.upper()) + r"\b", p["text"]):
                    det.append(f"B5 PART {p['n']}: block label {w.upper()!r}")
            for m in re.finditer(r"\d+", p["text"]):
                det.append(f"B5 PART {p['n']}: digit {m.group(0)!r}")
            for m in mach.finditer(p["text"]):
                det.append(f"B5 PART {p['n']}: machinery word {m.group(0)!r}")
    if b2:
        for s in b2["steps"]:
            n = len(s["who_or_what"].split())
            if n > S.WHO_OR_WHAT_MAX_WORDS:
                det.append(f"B2 STEP {s['n']}: WHO OR WHAT has {n} words (at most {S.WHO_OR_WHAT_MAX_WORDS})")
            n = len(s["also_who"].split())
            if n > S.WHO_OR_WHAT_MAX_WORDS:
                det.append(f"B2 STEP {s['n']}: ALSO HAPPENS names who or what in {n} words "
                           f"(at most {S.WHO_OR_WHAT_MAX_WORDS})")
    if not b5 and not b2:
        return result("5", None, "n/a (B5 and B2 did not parse)")
    return result("5", not det, f"{len(det)} separation flag(s)", det, partial=not (b5 and b2))


def c6(parsed):
    b1, b2, b3, b4, b5 = (good(parsed, s) for s in S.STEPS)
    if not b2:
        return result("6", None, "n/a (B2 did not parse)")
    steps = {s["n"] for s in b2["steps"]}
    det = []
    if b1 and len(b1["beats"]) != len(steps):
        det.append(f"B1 has {len(b1['beats'])} beats, B2 has {len(steps)} steps")
    if b5 and len(b5["parts"]) != len(steps):
        det.append(f"B5 has {len(b5['parts'])} parts, B2 has {len(steps)} steps")
    if b3:
        for p in b3["places"]:
            for n in p["steps"]:
                if n not in steps:
                    det.append(f"B3 {p['designation']!r} names step {n}, which B2 does not have")
    if b4:
        refs = [("ORDER", n) for n in b4["order"]] + \
               [(f"BRANCH {w['letter']}", n) for w in b4.get("branches", []) for n in w["steps"]] + \
               [(f"FAIL during step", f["during_step"]) for f in b4["fails"]] + \
               ([("RETRY returns to step", b4["retry"]["returns_to_step"])] if b4["retry"] else []) + \
               [((f"DONE {d['outcome']} after step" if d["outcome"] else "DONE after step"), d["after_step"])
                for d in b4.get("dones", [])]
        for where, n in refs:
            if n not in steps:
                det.append(f"B4 {where} {n}: B2 has no such step")
        if b4.get("branches"):
            missing = sorted(steps - set(play_order(b4)))
            if missing:
                det.append(f"B4 ORDER and BRANCH leave out step(s) {missing}")
    if b1 and b4 and len(b1["fails"]) != len(b4["fails"]):
        det.append(f"B1 has {len(b1['fails']) or 'no'} fail(s), B4 has {len(b4['fails']) or 'no'} FAIL line(s)")
    if b1 and b4:
        # branching outcomes (owner 2026-11-18): B1's ways and B4's ways are the same ways, beat n = step n
        ways1 = [(o["letter"], o["beats"]) for o in b1.get("outcomes", [])]
        ways4 = [(w["letter"], w["steps"]) for w in b4.get("branches", [])]
        if ways1 != ways4:
            det.append(f"B1 OUTCOMES {ways1 or 'none'} and B4 BRANCH {ways4 or 'none'} are not the same ways")
    scored = sum(1 for b in (b1, b3, b4, b5) if b)
    return result("6", not det, f"{len(det)} misalignment(s)", det, partial=scored < 4)


def c8(parsed, ctx):
    key = ctx["key"]
    mine, theirs = action_sequence(parsed, ctx), action_sequence(key, ctx)
    if mine is None or theirs is None:
        return result("8", None, "n/a (" + ("no answer key for this quest" if not key else "B2 did not parse") + ")")
    dist = levenshtein(mine, theirs)
    kf, kr = fail_actions(key, ctx), retry_action(key, ctx)
    b4 = good(parsed, "B4")
    mf, mr = fail_actions(parsed, ctx), retry_action(parsed, ctx)
    fail_same = bool(b4) and bool(mf) and all(a in mf for a in kf)
    retry_same = bool(b4) and mr is not None and mr == kr
    det = [f"actions: {' > '.join(mine)}", f"answer key: {' > '.join(theirs)}",
           f"fail: {', '.join(str(a) for a in mf) or 'none'} (key: {', '.join(str(a) for a in kf)})",
           f"retry: {mr or 'none'} (key: {kr})"]
    return result("8", dist == 0 and fail_same and retry_same,
                  f"edit distance {dist}; fail {'same' if fail_same else 'differs'}; "
                  f"retry {'same' if retry_same else 'differs'}", det, partial=not b4)


# ---------------------------------------------------------------- criterion 7 (a round)
def c7(runs: list, ctx: dict):
    seqs = [action_sequence(p, ctx) for p in runs]
    seqs = [s for s in seqs if s is not None]
    if not seqs:
        return result("7", None, "n/a (no run's B2 parsed)")
    counts = [len(s) for s in seqs]
    pairs = [levenshtein(a, b) for a, b in itertools.combinations(seqs, 2)]
    spread = max(counts) - min(counts)
    worst = max(pairs) if pairs else 0
    det = [f"step counts: {counts}", f"pairwise edit distances: {pairs or 'none (one run)'}"]
    return result("7", spread == 0 and worst == 0,
                  f"{len(seqs)} run(s); step-count spread {spread}; largest pairwise distance {worst}", det,
                  partial=len(seqs) < len(runs))


# ---------------------------------------------------------------- whole run
def read_blocks(d: Path) -> dict:
    return {s: (Path(d) / f"{s}.txt").read_text(encoding="utf-8")
            for s in S.STEPS if (Path(d) / f"{s}.txt").exists()}


def parse_texts(texts: dict) -> dict:
    out = {}
    for s, t in texts.items():
        try:
            out[s] = P.parse(s, t)
        except P.Refused as e:
            out[s] = {"step": s, "refused": e.refusals}
    return out


def score_texts(texts: dict, ctx: dict, round_runs=None) -> dict:
    parsed = parse_texts(texts)
    res = [c1(parsed), c2(parsed, ctx), c3(texts, parsed, ctx), c4(parsed, ctx), c5(parsed, ctx), c6(parsed),
           c7(round_runs if round_runs is not None else [parsed], ctx), c8(parsed, ctx)]
    full = sum(1 for r in res if r["ok"] is True)
    hard_refused = [r["id"] for r in res if r["kind"] == "hard" and r["ok"] is False]
    return {"criteria": res, "full": full, "of": len(res), "hard_refused": hard_refused, "parsed": parsed}


def score_dir(d: Path, ctx: dict) -> dict:
    return score_texts(read_blocks(d), ctx)


SHOW = {("hard", True): "PASS", ("hard", False): "REFUSED", ("reported", True): "FULL",
        ("reported", False): "SHORT"}


def show(r) -> str:
    return "n/a" if r["ok"] is None else SHOW[(r["kind"], r["ok"])]


def sheet(title: str, sc: dict) -> str:
    out = [f"## {title}", "", f"**{sc['full']}/{sc['of']}** criteria at PASS/FULL. Hard refusals: "
           f"{', '.join(sc['hard_refused']) or 'none'}.", "",
           "| # | criterion | kind | result | value |", "|---|---|---|---|---|"]
    for r in sc["criteria"]:
        out.append(f"| {r['id']} | {r['name']} | {r['kind']} | {show(r)}{' (partial)' if r['partial'] else ''} | "
                   f"{r['value']} |")
    out.append("")
    for r in sc["criteria"]:
        lines = r["details"] + ([f"3b new: {', '.join(r['new_words'])}"] if r.get("new_words") else [])
        if lines:
            out.append(f"- **{r['id']} {r['name']}**")
            out += [f"  - {ln}" for ln in lines]
    return "\n".join(out) + "\n"


def public(sc: dict) -> dict:
    return {k: v for k, v in sc.items() if k != "parsed"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="*", type=Path)
    ap.add_argument("--key", type=Path, default=KEY)
    ap.add_argument("--round", action="store_true", help="score criterion 7 across all the folders given")
    ap.add_argument("--write", action="store_true", help="write score.json and score.md into each run folder")
    ap.add_argument("--write-round", type=Path, help="write the round's sheet to this file")
    ap.add_argument("--expect-full", action="store_true")
    a = ap.parse_args(argv)
    if not a.runs:
        ap.print_help()
        return 2
    ctx = context(a.key)
    texts = [read_blocks(d) for d in a.runs]
    parsed_all = [parse_texts(t) for t in texts] if a.round else None
    rc, blocks = 0, []
    for d, t in zip(a.runs, texts):
        sc = score_texts(t, ctx, parsed_all)
        sh = sheet(str(d), sc)
        blocks.append(sh)
        print(sh)
        if a.write:
            (d / "score.json").write_text(json.dumps(public(sc), indent=2), encoding="utf-8")
            (d / "score.md").write_text(sh, encoding="utf-8")
        if sc["hard_refused"] or (a.expect_full and sc["full"] != sc["of"]):
            rc = 1
    if a.write_round:
        a.write_round.write_text("\n".join(blocks), encoding="utf-8")
    print(f"SCORE: {len(a.runs)} run(s); " + "; ".join(
        f"{d.name} {score_texts(t, ctx, parsed_all)['full']}/8" for d, t in zip(a.runs, texts)))
    return rc


if __name__ == "__main__":
    sys.exit(main())
