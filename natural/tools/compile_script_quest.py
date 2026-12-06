"""C1 on the script form (natural/PLAN-prose-and-runner-pages.md §3): a script run + the owner's quest file + the
approved takes -> the game's files, `quest_src_v0` (FORMATS-v0 §1), the dialogue trees (the PoC dialogue shape) and
the text catalogue (`quest_text_v0`, §3).

    python -X utf8 -I natural/tools/compile_script_quest.py <run folder> [--play-only]
        -> natural/out/<quest>/<round>/<sample>/  <quest>.quest.json · dialogue/<tree>.json · <quest>.texts.en.json
                                                  · compile-report.json
        exit 0 written · 1 refused (nothing written) · 2 bad input

What the compiler cannot say in the game's words it never guesses: it writes the gap into the report's `flags` and
leaves the field out (a gold reward has no engine word; S-STEP wrote one step for both ways; the round has no offer
conversation). Without --play-only it refuses while a gate is open: a part whose step is not approved (the step's
gate), a conversation whose described scene is not approved (gate 1) or that has no approved take (gate 2);
--play-only compiles what is there, flags each open gate and marks the files `play_only`. Either way it compiles from
the parts the run was made from (its own record of the owner's quest file): a run planned by S-PLAN before M54 is
refused, and a quest file changed since the run is a refusal (strict) or a flag (play only). A successful compile
replaces the folder's earlier compile: the old trees, verdict and fold files go, so no verdict outlives its files.
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "workbench"))
import runs as R  # noqa: E402
import run_script as RS  # noqa: E402

CATALOGUE_MAP = ROOT / "natural" / "inputs" / "catalogue-map.tsv"
OUT = ROOT / "natural" / "out"
ROLE_ARGS = {"at", "with", "item", "role", "into", "npc", "marker", "to", "path", "who", "group"}


def catalogue_map() -> dict:
    rows = [r.split("\t") for r in R.read_text(CATALOGUE_MAP).splitlines() if r.strip()]
    if not rows:
        return {}
    head = rows[0]
    return {r[head.index("key")]: dict(zip(head, r)) for r in rows[1:] if len(r) >= len(head)}


def out_dir(d: Path) -> Path:
    """natural/runs/<quest>/<round>/<sample> -> natural/out/<quest>/<round>/<sample>: one folder per run, never shared."""
    return OUT / d.resolve().relative_to(R.RUNS.resolve())


def fact_args(s: str) -> dict:
    """'at: cache_area, hero: true' -> {'at': 'cache_area', 'hero': True}"""
    out = {}
    for part in [p.strip() for p in s.split(",") if p.strip()]:
        k, _, v = part.partition(":")
        v = v.strip().strip('"')
        out[k.strip()] = True if v == "true" else False if v == "false" else int(v) if re.fullmatch(r"-?\d+", v) else v
    return out


def compile_run(run: str, play_only: bool) -> dict:
    d = R.run_dir(run)
    data = R.read_run(run)
    meta = data["meta"]
    q = data["quest_key"]
    structure = data["structure"]   # the parts the run was made from (runs.structure_of), never re-read as if current
    lists = RS.read_lists(meta["quest"])
    cmap = catalogue_map()
    refused, flags = [], []
    if structure.get("origin") == "S-PLAN":
        return {"refused": ["this run's parts were planned by S-PLAN (the model's plan, before M54), not read from the owner's quest file: "
                            "its steps do not line up with his parts - run it again from his quest file"], "flags": []}
    if structure.get("origin") != "owner":
        return {"refused": ["this run has no record of the owner's structure (s01.1-pall-structure-check.txt): not a script run of M54 or later"], "flags": []}
    if structure["refused"]:
        return {"refused": [r["detail"] for r in structure["refused"]], "flags": []}
    now = RS.read_structure(meta["quest"])
    if [{k: now.get(k) for k in ("steps", "ways", "fails")}] != [{k: structure.get(k) for k in ("steps", "ways", "fails")}]:
        msg = "the owner's quest file changed since this run (its parts, ways or fails differ from what the run was made from)"
        if play_only:
            flags.append(msg + " - compiled from the parts the run was made from (play only)")
        else:
            refused.append(msg + " - run it again, or compile for play only")

    # ---------------------------------------------------------------- roles
    roles = {}
    giver = next((r["key"] for r in lists if r["kind"] == "giver"), "")
    if giver:
        roles[giver] = {"kind": "npc", "bind": {"anchor": giver}, "on_lost": "ignore"}
    for r in lists:
        if r["kind"] == "people":
            roles[r["key"]] = {"kind": "npc", "bind": {"anchor": r["key"]}, "on_lost": "ignore"}
        elif r["kind"] == "places":
            roles[r["key"]] = {"kind": "location", "bind": {"anchor": r["key"]}}
    items_used = set()

    def item_role(key: str) -> None:
        items_used.add(key)
        if key in roles:
            return
        game = (cmap.get(key) or {}).get("game_id")
        if not game:
            if play_only:
                flags.append(f"item {key}: no game id in natural/inputs/catalogue-map.tsv - the key stands in (play only)")
                game = key
            else:
                refused.append(f"item {key} has no game id in natural/inputs/catalogue-map.tsv (the owner fills it, V2C-3)")
        roles[key] = {"kind": "item", "bind": {"issued": {"item": game or key}}, "on_lost": "ignore"}

    flags.append("anchors are the pipeline's keys until a map contract is pinned (GAPS G7); the game's builder decides whether they bind")

    # ---------------------------------------------------------------- the steps' macros -> effects
    def effects_of(step: dict) -> tuple:
        eff, progress = [], []
        for m in step["macros"]:
            name, args = m.get("macro"), m.get("args", [])
            if name == "give":
                item_role(args[0])
                eff.append({"Issue": {"item": args[0], "required": True}})
                if args[1:] and str(args[1]) != "1":
                    flags.append(f"part {step['part']}: #give {args[0]} x{args[1]}# - Issue has no count; one is issued")
            elif name == "take":
                item_role(args[0])
                eff.append({"Consume": {"item": args[0], "required": True}})
            elif name == "direction":
                if args[0] == "marker":
                    eff.append({"Show": {"marker": args[1], "required": False}})
                else:
                    flags.append(f"part {step['part']}: #direction guide {args[1]}# - StartGuide needs a path role the lists do not have; left out")
            elif name in ("standing", "regard"):
                word = ("Increase" if args[1] == "rises" else "Decrease") + ("Standing" if name == "standing" else "Regard")
                key = "faction" if name == "standing" else "npc"
                progress.append({word: {key: args[0], "by": 1, "required": True}})
                flags.append(f"part {step['part']}: #{name} {args[0]} {args[1]}# - the amount is the owner's; 1 stands in")
            elif name in ("status", "trigger"):
                continue
            else:
                flags.append(f"part {step['part']}: #{name}# has no engine word (SCRIPT-FORMAT §2 flag); kept here, not compiled")
        for r in step.get("refused", []):
            flags.append(f"part {step['part']}: S-STEP's answer was refused by the parser: {r.get('detail')} (line {r.get('line', '?')})")
        return eff, progress

    def trigger_of(step: dict):
        t = next((m for m in step["macros"] if m.get("macro") == "trigger"), None)
        if not t:
            refused.append(f"part {step['part']}: no #trigger# - the stage would never end")
            return None
        return {t["args"][0]: fact_args(t["args"][1] if len(t["args"]) > 1 else "")}

    steps = {s["part"]: s for s in data["steps"]}
    parts = [p["n"] for p in structure["steps"]]
    missing = [n for n in parts if n not in steps]
    if missing:
        return {"refused": [f"the run has no S-STEP answer for part {', '.join(map(str, missing))}"], "flags": flags}
    for n in parts:   # the step's gate (PR4): its statuses, direction, trigger and effects, approved in Prose
        g = (steps[n].get("gate") or {}).get("verdict")
        if g != "approve":
            msg = f"part {n}: the step is not approved (Prose, the step's gate{': ' + g if g else ''})"
            (flags if play_only else refused).append(msg + (" - compiled as written (play only)" if play_only else ""))

    # ---------------------------------------------------------------- the ways: where they split
    ways = structure["ways"]
    shared_way_parts = set.intersection(*(set(w["steps"]) for w in ways)) if ways else set()
    convs = {c["part"]: c for c in data["conversations"]}
    split = min((n for n in sorted(shared_way_parts) if n in convs), default=None) if ways else None
    if ways and split is None:
        refused.append("the ways split at a conversation, and no part common to every way has one")
    after_split = [n for n in parts if split is not None and n > split]
    if ways and after_split:
        flags.append(f"S-STEP wrote one step per part, not per way: parts {', '.join(map(str, after_split))} give every way the same trigger and effects")

    # ---------------------------------------------------------------- dialogue trees from the approved (or latest) takes
    trees, texts, tree_of, take_of = {}, {}, {}, {}
    for c in data["conversations"]:
        take = None
        g1 = (c.get("gate1") or {}).get("verdict")
        if g1 != "approve":   # gate 1: the scene the take was written from
            msg = f"{c['conv']} ({c['speaker']}): the described scene is not approved (gate 1{': ' + g1 if g1 else ''})"
            (flags if play_only else refused).append(msg + (" - compiled as written (play only)" if play_only else ""))
        if c.get("approved_missing"):
            msg = f"{c['conv']} ({c['speaker']}): the approved take {c['approved_missing']} no longer exists (its files are gone) - approve another take"
            if not play_only:
                refused.append(msg)
                continue
            flags.append(msg)
        if c.get("approved"):
            take = next((t for t in c["takes"] if t["take"] == c["approved"]), None)
        elif play_only:
            cands = [t for t in c["takes"] if t["parsed"] and not t["parsed"].get("refused")]
            take = cands[-1] if cands else (c["takes"][-1] if c["takes"] else None)
            if take:
                flags.append(f"{c['conv']}: no approved take - {take['take']} stands in (play only)")
        if not take:
            refused.append(f"{c['conv']} ({c['speaker']}): no approved take (gate 2 in Prose)") if not play_only else \
                flags.append(f"{c['conv']}: no take at all - no tree")
            continue
        parsed = take["parsed"] or {"nodes": []}
        if take["parsed"] and take["parsed"].get("refused"):
            flags.append(f"{c['conv']}: take {take['take']} has parser refusals - compiled from what parsed: "
                         + "; ".join(r.get("detail", "") for r in take["parsed"]["refused"]))
        tid = f"{q}-{c['conv']}"
        tree_of[c["part"]] = tid
        take_of[c["part"]] = take
        by_line = {n["line_no"]: f"{tid}-{k}" for k, n in enumerate(parsed.get("nodes", []), 1)}
        nodes = []
        for k, n in enumerate(parsed.get("nodes", []), 1):
            nid = f"{tid}-{k}"
            lines = n.get("lines", [])
            if len(lines) > 1:
                flags.append(f"{nid}: {len(lines)} spoken lines joined into the node's one line")
            node = {"id": nid, "line": " ".join(lines), "choices": []}
            for o in n.get("options", []):
                outs = []
                for t in o.get("then", []):
                    if "say" in t:
                        outs.append({"say": t["say"]})
                    elif t.get("macro") == "goto":
                        target = by_line.get(int(t["args"][0]))
                        outs.append({"goto_node": target}) if target else flags.append(f"{nid} option {o['n']}: #goto {t['args'][0]}# lands on no node")
                    elif t.get("macro") == "end":
                        outs.append({"end": True})
                    else:
                        flags.append(f"{nid} option {o['n']}: #{t.get('macro')}# inside an option is not a dialogue outcome; left out")
                if not any("goto_node" in x or "end" in x for x in outs):
                    outs.append({"end": True})
                    flags.append(f"{nid} option {o['n']}: neither goto nor end - ends")
                node["choices"].append({"text": o["text"].strip().strip('"'), "outcomes": outs})
            for cur in n.get("cursive", []):
                flags.append(f"{nid}: action *{cur}* has no place in the dialogue shape (V2C-14)")
            nodes.append(node)
            texts[f"dlg.{nid}.line"] = node["line"]
            for i, ch in enumerate(node["choices"]):
                texts[f"dlg.{nid}.c{i}.text"] = ch["text"]
        trees[tid] = {"id": tid, "nodes": nodes}

    # ---------------------------------------------------------------- stages
    stages, outcomes = [], {}

    def stage_id(n: int, way: str = "") -> str:
        return f"s{n}{way.lower()}"

    def add_stage(n: int, way: str, nxt: str, outcome: str) -> None:
        st = steps[n]
        eff, progress = effects_of(st)
        when = trigger_of(st)
        sid = stage_id(n, way)
        obj_key = f"q.{q}.{sid}.objective"
        texts[obj_key] = st["status_before"] or st["status_after"]
        if not texts[obj_key]:
            flags.append(f"{sid}: no #status# text")
        trig = {"when": when, **({"go": nxt} if nxt else {"outcome": outcome})}
        if eff:
            trig["effects"] = eff
        stages.append({"id": sid, "objective": obj_key, "on": [trig] if when else []})
        if outcome:
            # AUTH-5 (NEEDS rev 3 AD-5): the game pays only the resolving trigger's one action, never an outcome's
            # `consequences` (nothing on SS3 main reads them) - so the way's rewards ride its last trigger
            outcomes.setdefault(outcome, {"consequences": []})
            pays = pending + progress
            del pending[:]
            if pays and when:
                trig["effects"] = trig.get("effects", []) + pays
            elif pays:
                flags.append(f"{sid}: the way's standing or regard changes have no trigger to ride (no #trigger#): not paid")
        elif progress:
            flags.append(f"{sid}: a standing or regard change lands only with the way's last trigger (AUTH-5); carried there")
            pending.extend(progress)

    pending = []
    before = [n for n in parts if split is None or n < split]
    for i, n in enumerate(before):
        nxt = stage_id(before[i + 1]) if i + 1 < len(before) else (stage_id(split) if split else "")
        add_stage(n, "", nxt, "" if nxt else "Completed:Done")
    pending_before = list(pending)   # the parts before the split: their changes ride every way's end
    if split is not None:
        st = steps[split]
        eff, progress = effects_of(st)
        if eff:
            flags.append(f"s{split}: the step's effects ride every way's choice (S-STEP wrote them once): "
                         + ", ".join(next(iter(e)) for e in eff))
        sid = stage_id(split)
        texts[f"q.{q}.{sid}.objective"] = st["status_before"] or st["status_after"]
        on = []
        tree = trees.get(tree_of.get(split, ""))
        first = tree["nodes"][0] if tree and tree["nodes"] else None
        answers = convs[split].get("scene_answers", [])   # parse_scene: each answer's number and its way ('(WAY X)' or '-> way X')
        conv_id, tk = convs[split]["conv"], take_of.get(split)
        if tk and not first:
            why = "; ".join(r.get("detail", "") for r in ((tk.get("parsed") or {}).get("refused") or [])[:1]) or "an empty answer"
            refused.append(f"s{split}: the conversation {conv_id} has no node to choose a way from - its take {tk['take']} does not parse ({why})")
        for w in ways:
            rest = [n for n in w["steps"] if n > split]
            nxt = stage_id(rest[0], w["way"]) if rest else ""
            idx = next((a["n"] - 1 for a in answers if a.get("way") == w["way"]), None)
            if idx is None and first and len(first["choices"]) == len(ways):
                idx = [x["way"] for x in ways].index(w["way"])
                flags.append(f"s{split}: no scene answer names way {w['way']}; option {idx + 1} taken by order")
            if not first:
                continue   # refused above (a take that does not parse) or below (no approved take)
            if idx is None:
                refused.append(f"s{split}: no answer of the described scene names way {w['way']}, so no option of {conv_id} chooses it")
                continue
            if idx >= len(first["choices"]):
                k = len(first["choices"])
                refused.append(f"s{split}: way {w['way']} is answer {idx + 1} of the described scene, and take {tk['take']} has {k} option{'' if k == 1 else 's'}"
                               " - the take does not offer that way")
                continue
            trig = {"when": {"DialogueChoice": {"tree": tree["id"], "node": first["id"], "choice": idx}},
                    **({"go": nxt} if nxt else {"outcome": f"Completed:{w['way']}"})}
            if eff:
                trig["effects"] = eff
            if not nxt and (pending_before or progress):   # this choice ends the way: its rewards ride it (AUTH-5)
                trig["effects"] = trig.get("effects", []) + pending_before + progress
            on.append(trig)
        stages.append({"id": sid, "objective": f"q.{q}.{sid}.objective", "on": on})
        for w in ways:
            rest = [n for n in w["steps"] if n > split]
            pending = pending_before + list(progress) if rest else []
            for i, n in enumerate(rest):
                nxt = stage_id(rest[i + 1], w["way"]) if i + 1 < len(rest) else ""
                add_stage(n, w["way"], nxt, "" if nxt else f"Completed:{w['way']}")
            if pending:   # never consumed by a resolving trigger: said, never parked in `consequences` (unpaid)
                flags.append(f"way {w['way']}: standing or regard changes with no resolving trigger to ride: not paid")
    for f in structure["fails"]:
        if f:
            flags.append(f"FAIL {f}: the owner's fail is not compiled yet (no trigger for it in the script run)")
    rewards = [ln for ln in R.read_text(ROOT / "natural" / "inputs" / f"{meta['quest']}.md").splitlines() if ln.startswith("REWARD:")]
    for ln in rewards:
        flags.append(f"{ln.strip()} - not compiled: a gold or item reward has no progress word, and the slots are the owner's")
    flags.append("no offer conversation: the script round writes none, so the run starts at the first stage (offer is optional in quest_src_v0)")

    src = {"format": "quest_src_v0", "id": q, "version": "0.1.0", "owner": f"pipeline/{giver}", "kind": "issued",
           "type": "Unknown", "shareable": True, "roles": roles, "stages": stages, "outcomes": outcomes}
    flags = list(dict.fromkeys(flags))   # one line per gap, in the order found
    return {"refused": list(dict.fromkeys(refused)), "flags": flags, "src": src, "trees": trees,
            "texts": {"format": "quest_text_v0", "locale": "en", "quest": q, "texts": texts},
            "out": out_dir(d), "run": R.rel(d)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--play-only", action="store_true")
    a = ap.parse_args(argv)
    try:
        res = compile_run(a.run, a.play_only)
    except R.Refused as e:
        print(f"REFUSED: {e}")
        return 2
    for f in res["flags"]:
        print(f"FLAG  {f}")
    if res["refused"]:
        for r in res["refused"]:
            print(f"REFUSED  {r}")
        print("compile_script_quest: refused - nothing written")
        return 1
    out, q = res["out"], res["src"]["id"]
    report = {"format": "compile_report_v1", "run": res["run"], "quest": q, "play_only": a.play_only, "flags": res["flags"],
              "stages": [s["id"] for s in res["src"]["stages"]], "trees": sorted(res["trees"]), "texts": len(res["texts"]["texts"]),
              "outcomes": sorted(res["src"]["outcomes"])}
    if a.play_only:
        res["texts"]["play_only"] = True
    for old in [*out.glob("dialogue/*.json"), *out.glob("engine-verdict.json"), *out.glob("s9[0-9]-engine-*.txt"), *out.glob("s89-engine-*.txt"),
                *out.glob("trace-*.json"), *out.glob("sheet-*.json")]:
        old.unlink()   # the earlier compile's trees and the verdict of those files: never shown beside this compile
    R.atomic_write(out / f"{q}.quest.json", json.dumps(res["src"], ensure_ascii=False, indent=1) + "\n")
    (out / "dialogue").mkdir(parents=True, exist_ok=True)   # always, even empty: the adapter's build reads the folder
    for tid, tree in res["trees"].items():
        R.atomic_write(out / "dialogue" / f"{tid}.json", json.dumps(tree, ensure_ascii=False, indent=1) + "\n")
    R.atomic_write(out / f"{q}.texts.en.json", json.dumps(res["texts"], ensure_ascii=False, indent=1) + "\n")
    R.atomic_write(out / "compile-report.json", json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    print(f"compile_script_quest: wrote {R.rel(out)} - stages {', '.join(report['stages'])}; trees {len(res['trees'])}; "
          f"texts {report['texts']}; flags {len(res['flags'])}{' (play only)' if a.play_only else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
