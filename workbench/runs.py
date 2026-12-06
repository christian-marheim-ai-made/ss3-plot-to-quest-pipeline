"""The workbench's run reader and writers (natural/PLAN-prose-and-runner-pages.md §2): a script run folder read as it
is, the owner's two gates on its conversations, the bank and the feedback ledger. Pure functions over files; the
server (server.py) only routes. Nothing here starts a model.

A script run folder is `natural/runs/<quest>/<round>/script-NN/` holding `run.json` (run_script.py). Its files are
never rewritten; everything this module writes goes under `<run>/prose/` or `natural/ledgers/` / `natural/bank/`.

Every answer is parsed on every read by the parser as it is NOW (`run_script.parse_step` / `parse_scene`,
`parse_script.parse`); the `*-check.txt` files a run wrote are its own record and never shown (PR4: the owner saw a
refusal the parser had stopped making). Three gates: each step (S-STEP's statuses, direction, trigger, effects), each
described scene (gate 1), each written take (gate 2) - all in `<run>/prose/verdicts.json`.
"""
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "natural" / "tools"
RUNS = ROOT / "natural" / "runs"
LEDGERS = ROOT / "natural" / "ledgers"
BANK = ROOT / "natural" / "bank"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import parse_script as PS  # noqa: E402
import run_script as RS  # noqa: E402  (the driver's parsers for a step and a described scene)

LOCK = threading.RLock()   # one read-modify-write at a time: verdicts.json, the ledger, the bank (the server is threaded)

TAGS = ["too long", "too warm", "explains why", "names a number", "wrong register", "oath or god", "mourns", "praises",
        "not his words", "fine as is"]                       # PLAN-build-dashboard §4.7, the ten
VERDICTS = ("approve", "change", "reject")
WRITER = "cydonia-24b"
FEEDBACK_HEAD = ["when", "quest", "run", "key", "speaker", "level", "kind", "tags", "words", "becomes"]
BANK_HEAD = ["key", "text", "quest", "run", "when"]


class Refused(Exception):
    """A request the owner's rules refuse; the server answers 422 with the reason."""


# ---------------------------------------------------------------- paths
def rel(p: Path) -> str:
    return p.resolve().relative_to(ROOT).as_posix()


def run_dir(run: str) -> Path:
    """A run path from the page, checked: inside natural/runs and holding run.json."""
    p = (ROOT / str(run or "")).resolve()
    try:
        p.relative_to(RUNS.resolve())
    except ValueError:
        raise Refused(f"not a run folder under natural/runs: {run!r}")
    if not (p / "run.json").is_file():
        raise Refused(f"no run.json in {run!r}: not a script run")
    return p


def is_throwaway(d: Path) -> bool:
    """A test copy: natural/runs/_<name>/... (the self-tests' pattern)."""
    return d.resolve().relative_to(RUNS.resolve()).parts[0].startswith("_")


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    for i in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.1 * (i + 1))
    os.replace(tmp, path)


def append_tsv(path: Path, head: list, row: list) -> None:
    clean = [re.sub(r"[\t\r\n]+", " ", str(v)).strip() for v in row]
    old = path.read_text(encoding="utf-8") if path.exists() else "\t".join(head) + "\n"
    atomic_write(path, old + "\t".join(clean) + "\n")


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


# ---------------------------------------------------------------- listing
def list_runs() -> list:
    out = []
    for rj in sorted(RUNS.glob("*/*/script-*/run.json")):
        d = rj.parent
        meta = read_json(rj, {})
        convs = sorted({m.group(1) for f in d.glob("s*-p*-scene-response.txt") if (m := re.search(r"-(p\d+)-scene-response", f.name))})
        out.append({"run": rel(d), "quest": meta.get("quest", ""), "round": d.parent.name, "sample": d.name,
                    "started": meta.get("started", ""), "conversations": len(convs)})
    return out


# ---------------------------------------------------------------- one run
def _step_files(d: Path) -> dict:
    """p<n> -> the step's call id prefix, e.g. 'p2' -> 's03.1-p2'."""
    out = {}
    for f in d.glob("s*-p*-step-response.txt"):
        m = re.match(r"(s\d+\.\d+-(p\d+))-step-response\.txt$", f.name)
        if m:
            out[m.group(2)] = m.group(1)
    return out


def quest_key(meta: dict) -> str:
    """'lantern/quest-1' -> 'lantern-q1'."""
    m = re.match(r"([a-z0-9_]+)/quest-(\d+)$", meta.get("quest", ""))
    return f"{m.group(1)}-q{m.group(2)}" if m else (meta.get("quest", "") or "quest").replace("/", "-")


def verdicts(d: Path) -> dict:
    v = read_json(d / "prose" / "verdicts.json", {})
    v.setdefault("steps", {})
    v.setdefault("scenes", {})
    v.setdefault("takes", {})
    v.setdefault("approved", {})
    return v


def structure_of(d: Path) -> dict:
    """The parts the run was made from: the owner's quest file as the run read it (M54), or - a run before M54 - the
    model's own plan (S-PLAN), said so in `origin`."""
    s = read_json(d / "s01.1-pall-structure-check.txt", None)
    if isinstance(s, dict):
        return {**s, "origin": "owner"}
    plan = read_json(d / "s01.1-pall-plan-check.txt", None)
    if isinstance(plan, dict):
        return {"steps": plan.get("steps", []), "ways": plan.get("ways", []), "fails": plan.get("fails", []), "refused": [], "origin": "S-PLAN"}
    return {"steps": [], "ways": [], "fails": [], "refused": [], "origin": "none"}


def scene_fields(lines: list) -> dict:
    f = {"speaker": "", "talkative": "", "words": "", "conveys": [], "actions": [], "answers": [], "holds_back": "", "open": ""}
    for ln in lines:
        k, _, v = ln.partition(":")
        v = v.strip()
        if k == "SPEAKER": f["speaker"] = v
        elif k == "TALKATIVE": f["talkative"] = v
        elif k == "WORDS": f["words"] = v
        elif k == "CONVEYS": f["conveys"].append(v)
        elif k == "ACTION": f["actions"].append(v)
        elif k.startswith("ANSWER"): f["answers"].append(v)
        elif k == "HOLDS BACK": f["holds_back"] = v
        elif k == "OPEN": f["open"] = v
    return f


def takes(d: Path, conv: str, prefix: str, keys: list) -> list:
    out = []
    own = d / f"{prefix}-write-response.txt"
    if own.exists():
        text = read_text(own)
        out.append({"take": "qwen-round", "model": "qwen3-32b", "file": rel(own), "text": text,
                    "parsed": PS.parse(text, keys) if text.strip() else None, "note": "written by the round itself (run_script.py)"})
    for f in sorted((d / "prose").glob(f"{conv}-cydonia-*-response.txt")):
        take = f.name[len(conv) + 1:-len("-response.txt")]
        text = read_text(f)
        job = read_json(f.with_name(f.name.replace("-response.txt", "-job.json")), {})
        out.append({"take": take, "model": job.get("model", WRITER), "file": rel(f), "text": text,
                    "parsed": PS.parse(text, keys) if text.strip() else None, "status": job.get("status"),
                    "seconds": job.get("seconds"), "gpu_go": job.get("gpu_go", ""), "error": job.get("error")})
    return out


def lists_keys(meta: dict) -> list:
    f = ROOT / "natural" / "inputs" / f"{meta.get('quest', '')}-lists.tsv"
    rows = [r.split("\t") for r in read_text(f).splitlines() if r.strip()]
    if not rows:
        return []
    i = rows[0].index("key") if "key" in rows[0] else 0
    k = rows[0].index("kind") if "kind" in rows[0] else None
    return [r[i] for r in rows[1:] if len(r) > i and (k is None or r[k] not in ("ways", "fails", "for"))]


def read_run(run: str) -> dict:
    d = run_dir(run)
    meta = read_json(d / "run.json", {})
    v = verdicts(d)
    keys = lists_keys(meta)
    steps, convs = [], []
    for conv, prefix in sorted(_step_files(d).items(), key=lambda kv: int(kv[0][1:])):
        response = read_text(d / f"{prefix}-step-response.txt")
        chk = RS.parse_step(response) if response.strip() else {"macros": [], "scene": None, "refused": [{"detail": "empty answer"}], "flags": []}
        statuses = [m["args"][0] for m in chk.get("macros", []) if m.get("macro") == "status"]
        steps.append({"part": int(conv[1:]), "conv": conv, "macros": chk.get("macros", []), "scene": chk.get("scene"),
                      "status_before": statuses[0] if statuses else "", "status_after": statuses[-1] if len(statuses) > 1 else "",
                      "refused": chk.get("refused", []), "flags": chk.get("flags", []), "response": response,
                      "gate": v["steps"].get(conv)})
        scene_resp = d / f"{prefix}-scene-response.txt"
        if not scene_resp.exists():
            continue
        scene_text = read_text(scene_resp)
        sc = RS.parse_scene(scene_text)
        raw_lines = [x.strip() for x in scene_text.replace("\r\n", "\n").split("\n") if x.strip()]
        fields = scene_fields(raw_lines)   # what the owner reads and approves: every line, refused ones too
        spk = fields["speaker"] or (chk.get("scene") or "")
        tk = takes(d, conv, prefix, keys + ([spk] if spk else []))
        approved = v["approved"].get(conv)
        gone = approved if approved and not any(t["take"] == approved for t in tk) else None
        convs.append({"conv": conv, "part": int(conv[1:]), "prefix": prefix, "speaker": spk,
                      "scene_text": scene_text, "scene": fields, "scene_refused": sc["refused"], "scene_answers": sc.get("answers", []),
                      "gate1": v["scenes"].get(conv), "takes": tk, "verdicts": v["takes"].get(conv, {}),
                      "approved": None if gone else approved, "approved_missing": gone})
    return {"run": rel(d), "quest": meta.get("quest", ""), "quest_key": quest_key(meta), "meta": meta,
            "structure": structure_of(d), "steps": steps, "conversations": convs, "tags": TAGS}


def conversation(d: Path, conv: str) -> dict:
    for c in read_run(rel(d))["conversations"]:
        if c["conv"] == conv:
            return c
    raise Refused(f"no conversation {conv!r} in this run")


# ---------------------------------------------------------------- the step's gate: S-STEP's statuses, direction, trigger, effects
def step_verdict(run: str, conv: str, verdict: str, words: str = "") -> dict:
    """approve / change / reject one part's step (PR4). The compiler's strict mode refuses a stage whose step is not
    approved, as it refuses an unapproved take; a step that does not parse cannot be approved (its stage would be
    compiled from part of it) - it can be changed or rejected with words."""
    d = run_dir(run)
    with LOCK:
        st = next((s for s in read_run(rel(d))["steps"] if s["conv"] == conv), None)
        if not st:
            raise Refused(f"no step {conv!r} in this run")
        if verdict not in VERDICTS:
            raise Refused(f"verdict must be one of {', '.join(VERDICTS)}")
        if verdict != "approve" and not str(words or "").strip():
            raise Refused("a change or reject of a step needs your words (what to change)")
        if verdict == "approve" and st["refused"]:
            first = st["refused"][0]
            raise Refused(f"this step does not parse ({('line ' + str(first['line']) + ': ') if first.get('line') else ''}{first.get('detail')}); "
                          "approving it would compile a stage from part of it - change or reject it, with your words")
        v = verdicts(d)
        v["steps"][conv] = {"verdict": verdict, "words": str(words or "").strip(), "when": time.strftime("%Y-%m-%d %H:%M:%S")}
        atomic_write(d / "prose" / "verdicts.json", json.dumps(v, ensure_ascii=False, indent=1))
        return v["steps"][conv]


# ---------------------------------------------------------------- gate 1: the described scene
def scene_verdict(run: str, conv: str, verdict: str, words: str = "") -> dict:
    d = run_dir(run)
    with LOCK:
        conversation(d, conv)
        if verdict not in VERDICTS:
            raise Refused(f"verdict must be one of {', '.join(VERDICTS)}")
        if verdict != "approve" and not str(words or "").strip():
            raise Refused("a change or reject of a described scene needs your words (what to change)")
        v = verdicts(d)
        v["scenes"][conv] = {"verdict": verdict, "words": str(words or "").strip(), "when": time.strftime("%Y-%m-%d %H:%M:%S")}
        atomic_write(d / "prose" / "verdicts.json", json.dumps(v, ensure_ascii=False, indent=1))
        return v["scenes"][conv]


# ---------------------------------------------------------------- the write request (S-SCENE-WRITE, as run_script.py builds it)
def write_request(d: Path, conv: str) -> dict:
    import run_script as RS  # the driver's own helpers: the same ask text and priors as the round
    c = conversation(d, conv)
    body, status = RS.read_ask("write")
    if not status.upper().startswith("APPROVED"):
        raise Refused(f"the S-SCENE-WRITE ask is {status}: the owner approves an ask before it runs (gate 1)")
    spk = c["speaker"]
    ctext = RS.card(spk)
    style = RS.owner_style(ctext)   # the owner's words only; a seed: line waits for his approval (2026-11-23)
    described = c["scene_text"].strip()   # the text the owner approved at gate 1, as he read it (refused lines too)
    prior = [{"label": "THE CONVERSATION, DESCRIBED (approved by the owner)", "text": described},
             {"label": "THE SPEAKER'S WRITING STYLE, ANCHORS AND SAMPLE", "text": style or "(none on the cards yet: plain words)"},
             {"label": "TALKATIVE", "text": c["scene"]["talkative"] or RS.talkative(spk)},
             {"label": "WORDS", "text": c["scene"]["words"] or "plain"},
             {"label": "THE SCRIPT'S LINE KINDS AND MACROS", "text": RS.line_kinds() + "\n\n" + RS.macro_list()}]
    return {"stage": RS.TITLES["write"], "ask": body, "prior": prior, "doctrine_off": True}


def next_take(d: Path, conv: str) -> str:
    k = 1
    while list((d / "prose").glob(f"{conv}-cydonia-{k:02d}-*")):
        k += 1
    return f"cydonia-{k:02d}"


def check_write(run: str, conv: str, gpu_go: str) -> tuple:
    """Gate 1 and the GPU go, before any job is posted. Returns (folder, take id, request)."""
    d = run_dir(run)
    c = conversation(d, conv)
    g = (c.get("gate1") or {}).get("verdict")
    if g != "approve":
        raise Refused("gate 1: approve the described scene before it is written")
    if not gpu_go.strip():
        raise Refused("the owner's GPU go, in his words, is required for any model call (AGENTS rule 9)")
    return d, next_take(d, conv), write_request(d, conv)


def record_write(d: Path, conv: str, take: str, got: dict, gpu_go: str, request_text: str) -> dict:
    base = d / "prose" / f"{conv}-{take}"
    atomic_write(base.with_name(base.name + "-request.txt"), got.get("prompt") or request_text)
    atomic_write(base.with_name(base.name + "-response.txt"), got.get("text") or "")
    job = {k: got.get(k) for k in ("job", "corr", "seconds", "status", "sealed", "meta", "error")}
    mock = bool((got.get("meta") or {}).get("mock"))   # a mock answer is never labelled as Cydonia's (PR4)
    job.update({"model": "mock" if mock else WRITER, "gpu_go": gpu_go, "when": time.strftime("%Y-%m-%d %H:%M:%S")})
    atomic_write(base.with_name(base.name + "-job.json"), json.dumps(job, ensure_ascii=False, indent=1, default=str))
    keys = lists_keys(read_json(d / "run.json", {}))
    spk = conversation(d, conv)["speaker"]
    parsed = PS.parse(got.get("text") or "", keys + [spk]) if (got.get("text") or "").strip() else {"refused": [{"detail": "empty answer"}]}
    atomic_write(base.with_name(base.name + "-check.txt"), json.dumps(parsed, ensure_ascii=False, indent=1, default=str))
    return job


# ---------------------------------------------------------------- gate 2: a written take
def take_lines(quest: str, conv: str, parsed: dict) -> list:
    """The bank rows of one take: every spoken line and every option text, by key."""
    rows = []
    for k, node in enumerate(parsed.get("nodes", []), 1):
        for j, line in enumerate(node.get("lines", []), 1):
            rows.append((f"dlg.{quest}.{conv}.n{k}.l{j}", line))
        for o in node.get("options", []):
            rows.append((f"dlg.{quest}.{conv}.n{k}.o{o['n']}", o["text"].strip().strip('"')))
    return rows


def bank_set(prefix: str, spk: str, rows: list, only_from: str = "") -> int:
    """The bank holds one row per key (PLAN-build-dashboard §4.8): every row of the conversation (`dlg.<quest>.<conv>.`)
    is taken out of every speaker's file - or, with `only_from` (`<run>#<take>`), only that take's rows - then the new
    rows go to the speaker's. Returns the rows taken out."""
    def goes(ln: str) -> bool:
        cols = ln.split("	")
        return ln.startswith(prefix) and (not only_from or (len(cols) > 3 and cols[3] == only_from))
    removed = 0
    for f in (sorted(BANK.glob("*.tsv")) if BANK.exists() else []):
        lines = f.read_text(encoding="utf-8").splitlines()
        keep = lines[:1] + [ln for ln in lines[1:] if not goes(ln)]
        if len(keep) != len(lines):
            removed += len(lines) - len(keep)
            atomic_write(f, "\n".join(keep) + "\n")
    for r in rows:
        append_tsv(BANK / f"{spk}.tsv", BANK_HEAD, r)
    return removed


def take_verdict(run: str, conv: str, take: str, verdict: str, tags: list, words: str = "") -> dict:
    d = run_dir(run)
    with LOCK:
        c = conversation(d, conv)
        t = next((x for x in c["takes"] if x["take"] == take), None)
        if not t:
            raise Refused(f"no take {take!r} of {conv}")
        if verdict not in VERDICTS:
            raise Refused(f"verdict must be one of {', '.join(VERDICTS)}")
        if not isinstance(tags, list) or not all(isinstance(x, str) for x in tags):
            raise Refused("tags must be a list of the ten tags")
        if not (t.get("text") or "").strip():
            raise Refused(f"nothing to judge: take {take} has no text" + (f" - the job failed: {t['error']}" if t.get("error") else " (an empty answer)"))
        bad = [x for x in tags if x not in TAGS]
        if bad:
            raise Refused(f"not one of the ten tags: {', '.join(bad)}")
        if verdict != "approve" and not tags:
            raise Refused("a change or reject needs at least one tag (PLAN-build-dashboard §4.7)")
        if verdict == "approve" and (c.get("gate1") or {}).get("verdict") != "approve":
            raise Refused("gate 1 first: the described scene this take was written from is not approved")
        if verdict == "approve" and (not t["parsed"] or t["parsed"].get("refused")):
            raise Refused("this take does not parse; approving it would put lines in the bank the compiler cannot read")
        meta = read_json(d / "run.json", {})
        q, now, spk = quest_key(meta), time.strftime("%Y-%m-%d %H:%M:%S"), c["speaker"]
        run_id, words = rel(d), str(words or "")
        append_tsv(LEDGERS / "feedback.tsv", FEEDBACK_HEAD,
                   [now, q, run_id, f"dlg.{q}.{conv}#{take}", spk, "persona", "verdict", ";".join(tags), f"{verdict}: {words}".strip(), "open"])
        v = verdicts(d)
        v["takes"].setdefault(conv, {})[take] = {"verdict": verdict, "tags": tags, "words": words.strip(), "when": now}
        prefix = f"dlg.{q}.{conv}."
        if verdict == "approve":
            v["approved"][conv] = take
            bank_set(prefix, spk, [[key, text, q, f"{run_id}#{take}", now] for key, text in take_lines(q, conv, t["parsed"])])
        elif v["approved"].get(conv) == take:   # the approved take judged again: it leaves the bank
            del v["approved"][conv]
            bank_set(prefix, spk, [], only_from=f"{run_id}#{take}")   # another run's approval of this key stays
        atomic_write(d / "prose" / "verdicts.json", json.dumps(v, ensure_ascii=False, indent=1))
        return v["takes"][conv][take]
