"""R1 (natural/PLAN-prose-and-runner-pages.md §4): a compiled quest -> the engine's evidence, `engine-verdict.json`.

    python -X utf8 -I natural/tools/engine_evidence.py <out folder> [--adapter <exe>]
        the out folder is compile_script_quest.py's (natural/out/<quest>/<round>/<sample>/)
        exit 0 accepted · 1 refused · 2 bad input

With SS3's adapter (--adapter, or the QUEST_ADAPTER environment variable; docs/NEEDS-quest-engine-adapter.md) the
build and the folds are the game's. Without it they are quest_check_stub.py's, and the verdict says
"engine": "stub" - the pipeline's check, never passed off as the game's. One file per call (M38):
s90-engine-build.txt, s91-engine-fold-<path>.txt, each the tool's JSON lines verbatim.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import quest_check_stub as STUB  # noqa: E402

AD_ALL = [f"AD-{i}" for i in range(1, 18)]   # NEEDS rev 3: AD-1..AD-17
# AD-11: the pipeline's stand-in heroes (hero_sheet_v0, SS3 crates/quest_headless/src/start.rs). With none written, one
# fresh hero (no standing, no regard, no NPC known) - enough for a quest with no start gate, and a gated quest says
# `unknown_npc`, never a pass
SHEETS = HERE.parent / "inputs" / "hero-sheets"
FRESH_HERO = {"format": "hero_sheet_v0", "allegiance": {"helps": [], "stances": {}, "standing": {}}, "regard": {}, "npcs": {}}
# what the pipeline does not ask the adapter yet, and why (each a ruling, never a gap in the game)
NOT_ASKED = [
    {"ad": "AD-6, AD-17", "what": "chains (story build, story walk)",
     "why": "deferred by the owner (backlog B7, M56); the game side is ready, the chain rules are the owner's to write"},
    {"ad": "AD-4 rev 3", "what": "a world that says no (--refuse: bags full, the item gone)",
     "why": "lost items are deferred by the owner (backlog B19, KICKOFF Q8)"},
]


def fixtures_of(adapter: str, given: str):
    """SS3's golden traces (docs/handoff/quest-engine/poc/fixtures) in the checkout the adapter was built in."""
    if given:
        return Path(given)
    for up in Path(adapter).resolve().parents:
        c = up / "docs" / "handoff" / "quest-engine" / "poc" / "fixtures"
        if c.is_dir():
            return c
    return None


def live_check(fold_final: dict, plines: list, pcode: int, expect: str) -> dict:
    """`play` (the live door, quest_manager::QuestService) beside `fold`: the same end, the same pay, and each effect
    whose world answer differs with the engine's own note for it (a best-effort effect the server has no verb for is
    refused and the quest goes on, QE-R51)."""
    final = next((x["final"] for x in plines if "final" in x), {})
    notes = {}
    for x in plines:
        d = x.get("door") or {}
        fact = ((d.get("door") or {}).get("observe") or {}).get("fact") or {}
        if fact.get("kind") == "Refused":
            notes[(fact.get("args") or {}).get("key")] = "; ".join(e.get("note", "") for e in d.get("engine", []))
    differs = []
    for a, b in zip(fold_final.get("outbox", []), final.get("outbox", [])):
        if str(a.get("status", "")).lower() != str(b.get("status", "")).lower():
            differs.append({"name": b.get("name"), "args": b.get("args", {}), "fold": a.get("status"), "live": b.get("status"),
                            "note": notes.get(b.get("key"))})
    pay = lambda f: sorted(json.dumps(p, sort_keys=True) for p in f.get("pays", []))   # noqa: E731
    same = (final.get("outcome") == fold_final.get("outcome") and final.get("stage") == fold_final.get("stage")
            and pay(final) == pay(fold_final))
    return {"exit": pcode, "outcome": final.get("outcome"), "stage": final.get("stage"), "pays": final.get("pays", []),
            "reached": final.get("outcome") == expect, "agrees": same, "differs": differs}


def paths(src: dict) -> list:
    """Every route from the first stage to an outcome, one trigger per stage, with the facts that walk it."""
    stages = {s["id"]: s for s in src.get("stages", [])}
    first = (src.get("stages") or [{}])[0].get("id")
    found = []

    def walk(sid, facts, seen):
        if sid in seen or len(found) > 32:
            return
        for t in stages.get(sid, {}).get("on", []):
            (word, args), = t["when"].items()
            fact = {"kind": word, "args": args}
            if "outcome" in t:
                found.append({"outcome": t["outcome"], "facts": facts + [fact]})
            else:
                walk(t["go"], facts + [fact], seen | {sid})

    if first:
        walk(first, [], set())
    out = []
    for p in found:
        name = p["outcome"].split(":", 1)[-1].lower()
        name = f"way-{name}" if len(name) == 1 else name
        while any(x["path"] == name for x in out):
            name += "+"
        ledger = [{"id": f"f{i + 1}", "tick": i + 1, **f} for i, f in enumerate(p["facts"])]
        out.append({"path": name, "outcome": p["outcome"], "trace": {"format": "quest_trace_v0", "quest": src.get("id"), "ledger": ledger}})
    return out


def run_adapter(exe: str, args: list) -> tuple:
    p = subprocess.run([exe] + args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    lines = [json.loads(x) for x in p.stdout.splitlines() if x.strip().startswith("{")]
    return p.returncode, lines, p.stdout + (("\n# stderr\n" + p.stderr) if p.stderr.strip() else "")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--adapter", default=os.environ.get("QUEST_ADAPTER", ""))
    ap.add_argument("--ss3-sha", default=os.environ.get("QUEST_ADAPTER_SHA", ""),
                    help="the SS3 commit the adapter was built from (the binary never shells out to git; PLAN-quest-headless-adapter §3)")
    ap.add_argument("--fixtures", default=os.environ.get("QUEST_FIXTURES", ""),
                    help="SS3's golden traces for `replay` (AD-7); default: docs/handoff/quest-engine/poc/fixtures above the adapter")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    srcs = sorted(out.glob("*.quest.json"))
    if len(srcs) != 1:
        print(f"REFUSED: {out} holds {len(srcs)} *.quest.json files (one expected - run compile_script_quest.py first)")
        return 2
    src_file = srcs[0]
    src = json.loads(src_file.read_text(encoding="utf-8"))
    texts_file = next(iter(out.glob("*.texts.en.json")), None)
    dlg = out / "dialogue"
    adapter = a.adapter if a.adapter and Path(a.adapter).exists() else ""
    engine, head, replay = "stub", {}, None
    if adapter:
        # AD-7: the adapter's own proof before any verdict on our quest - every golden trace folds as the PoC said
        fx = fixtures_of(adapter, a.fixtures)
        if fx is None:
            replay = {"exit": None, "traces": 0, "agree": 0, "why": "no golden fixtures found above the adapter (--fixtures)"}
        else:
            rcode, rlines, rraw = run_adapter(adapter, ["replay", str(fx)])
            (out / "s89-engine-replay.txt").write_text(rraw, encoding="utf-8")
            tot = next((x["replay"] for x in rlines if "replay" in x), {})
            replay = {"exit": rcode, "fixtures": str(fx), "traces": tot.get("traces", 0), "agree": tot.get("agree", 0),
                      "disagree": [{k: x.get(k) for k in ("quest", "file", "trace", "first_diff")} for x in rlines
                                   if "trace" in x and x.get("agree") is False][:5]}
        # SS3 docs/handoff/quest-engine/PLAN-quest-headless-adapter.md §3/§7: --stand-in (anchors from the source, no
        # map yet), the approved texts as an overlay, the sealed package written beside the source for the folds
        code, lines, raw = run_adapter(adapter, ["build", str(src_file), str(dlg), "--stand-in", "--out", str(out)]
                                       + (["--texts", str(texts_file)] if texts_file else []))
        head = next((x["adapter"] for x in lines if "adapter" in x), {})
        engine = f"ss3@{a.ss3_sha.strip() or 'unknown-sha'}"
    else:
        trees = {json.loads(p.read_text(encoding="utf-8"))["id"]: json.loads(p.read_text(encoding="utf-8")) for p in sorted(dlg.glob("*.json"))} if dlg.exists() else {}
        texts = json.loads(texts_file.read_text(encoding="utf-8")) if texts_file else None
        lines = STUB.build(src, trees, texts)
        code = 1 if any("errors" in x for x in lines) else 0
        raw = "\n".join(json.dumps(x, ensure_ascii=True) for x in lines) + "\n"
    (out / "s90-engine-build.txt").write_text(raw, encoding="utf-8")
    sealed = next((x for x in lines if "seal" in x), {})
    build = {"exit": code, "seal": sealed.get("seal"), "contract": sealed.get("contract"), "catalogues": sealed.get("catalogues"),
             "diags": [x["diag"] for x in lines if "diag" in x]}
    folds, start = [], []
    not_in_game = [x["not_in_game"] for x in lines if "not_in_game" in x]   # AD-16: what the game cannot say yet
    if code == 0 and adapter:
        # AD-11: may this hero start it - the offer's gates asked through the reputation authority's own rule
        sheets = sorted(SHEETS.glob("*.json")) if SHEETS.is_dir() else []
        if not sheets:
            fresh = out / "sheet-fresh-hero.json"
            fresh.write_text(json.dumps(FRESH_HERO, indent=1) + "\n", encoding="utf-8")
            sheets = [fresh]
        for sh in sheets:
            name = sh.stem.removeprefix("sheet-")
            scode, slines, sraw = run_adapter(adapter, ["start", str(out / "package.json"), str(sh)])
            (out / f"s93-engine-start-{name}.txt").write_text(sraw, encoding="utf-8")
            s = next((x["start"] for x in slines if "start" in x), {})
            start.append({"sheet": name, "exit": scode, "may": s.get("may"), "gates": s.get("gates"), "because": s.get("because", [])})
            not_in_game += [dict(x["not_in_game"], sheet=name) for x in slines if "not_in_game" in x]
    if code == 0:
        for p in paths(src):
            tf = out / f"trace-{p['path']}.json"
            tf.write_text(json.dumps(p["trace"], indent=1) + "\n", encoding="utf-8")
            live = None
            if adapter:
                # --auto-ack: the world answers every effect, so a resolving trigger can land its outcome (AUTH-5)
                fcode, flines, fraw = run_adapter(adapter, ["fold", str(out / "package.json"), str(tf), "--auto-ack", "--explain", "--view"])
                # the same trace through the live door the server runs (QHA-R1), its world simulated
                pcode, plines, praw = run_adapter(adapter, ["play", str(out / "package.json"), str(tf)])
                (out / f"s92-engine-play-{p['path']}.txt").write_text(praw, encoding="utf-8")
                live = live_check(next((x["final"] for x in flines if "final" in x), {}), plines, pcode, p["outcome"])
            else:
                flines = STUB.fold(src, p["trace"]["ledger"])
                fcode, fraw = 0, "\n".join(json.dumps(x, ensure_ascii=True) for x in flines) + "\n"
            (out / f"s91-engine-fold-{p['path']}.txt").write_text(fraw, encoding="utf-8")
            final = next((x["final"] for x in flines if "final" in x), {})
            door = next((x["refused"] for x in flines if "refused" in x), None)   # fold_run's own refusal (exit 4)
            not_in_game += [dict(x["not_in_game"], path=p["path"]) for x in flines if "not_in_game" in x]
            # PLAN-quest-headless-adapter §3 AD-5: `pays` is what the game pays (the resolving action's parts);
            # `recorded_unpaid` is published and paid by nothing today, so it is never shown as a reward
            folds.append({"path": p["path"], "expect": p["outcome"], "exit": fcode, "door_refused": door,
                          "steps": [x["step"] for x in flines if "step" in x], "final": final,
                          "pays": final.get("pays", []), "recorded_unpaid": final.get("recorded_unpaid", []),
                          "reached": final.get("outcome") == p["outcome"], "live": live})
    missing = [] if adapter else AD_ALL
    verdict = "refused" if code else "accepted"
    # a way must end where it should in the engine's fold AND through the live door
    if folds and not all(f["reached"] and (f["live"] is None or f["live"]["reached"]) for f in folds):
        verdict = "refused"
    if replay is not None and (replay["exit"] != 0 or replay["agree"] != replay["traces"] or not replay["traces"]):
        verdict = "not-checked"   # the adapter failed its own proof: no verdict on our quest from it
    v = {"format": "engine_verdict_v1", "quest": src.get("id"), "out": str(out), "engine": engine,
         "adapter": ({"exe": adapter, "header": head, "ss3": a.ss3_sha.strip() or None, "replay": replay,
                      "anchors": ("not checked against a map (no map yet, GAPS G7)" if build.get("contract") == "stand-in-from-source" else build.get("contract"))}
                     if adapter else None), "when": time.strftime("%Y-%m-%d %H:%M:%S"),
         "build": build, "package": next((x["package"] for x in lines if "package" in x), None),
         "start": start, "folds": folds, "story": None, "not_in_game": not_in_game, "missing": missing,
         "not_asked": NOT_ASKED if adapter else [], "verdict": verdict,
         "note": (None if verdict != "not-checked" else
                  f"the adapter failed its own proof: {replay['agree']}/{replay['traces']} golden traces agree - no verdict from it")
         if adapter else "the pipeline's stub, not the game: SS3's adapter (docs/NEEDS-quest-engine-adapter.md) is not built yet"}
    (out / "engine-verdict.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lives = [f["live"] for f in folds if f["live"]]
    print(f"engine_evidence: {verdict} by {engine} - build exit {code}, {len(build['diags'])} diagnostic(s); "
          f"folds {sum(f['reached'] for f in folds)}/{len(folds)} reach their outcome"
          + (f"; live door {sum(x['reached'] for x in lives)}/{len(lives)}" if lives else "")
          + (f"; replay {replay['agree']}/{replay['traces']}" if replay else "")
          + (f"; start: {', '.join(s['sheet'] + (' may' if s['may'] else ' may not') for s in start)}" if start else ""))
    return 0 if verdict == "accepted" else 1


if __name__ == "__main__":
    sys.exit(main())
