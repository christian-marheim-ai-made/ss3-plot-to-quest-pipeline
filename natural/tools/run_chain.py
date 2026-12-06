"""Run the five structure steps of arm B, and keep everything each call was shown and returned (bootstrap S6).

Modes
    --mock             canned outputs (the answer key by default), no server; runs the chain. For T0.
    --teacher-forced   T1: step Bk is handed the ANSWER KEY's B1..B(k-1), so a bad B4 cannot be blamed on B1.
    --chain            T2: step Bk is handed the run's OWN B1..B(k-1).
--mock may be combined with --teacher-forced or --chain; without --mock the backend is Story Loom's queue over HTTP.

Backends (one interface: call(step, request) -> text + what the call left behind)
    mock        returns <canned>/<step>.txt; compiles the prompt locally with loom_engine.compile_stage_plan so
                the run folder shows what WOULD be sent (the server may add its always-on pools).
    loom-queue  POST /loom/jobs a `stage_plan` job with the step's ask as a custom `ask`, polls
                /loom/jobs/<id>/result, fetches the sealed prompt from /loom/jobs/<id>/prompt. Never starts, stops
                or restarts a server, never cancels a job. Refuses to run unless: the server answers, --owner-go
                carries the owner's words, and every ask it sends has a STATUS line that is not DRAFT.

Each run gets natural/runs/lantern-demo/<round>-<nn>/ with: run.json (mode, backend, owner's go, items to make vs made,
seconds per call, job ids, sealed folders), inputs/ (the plot and each ask exactly as sent), B<k>.txt (raw output),
B<k>.request.json, B<k>.prompt.txt, B<k>.parsed.json, score.json/score.md, and for --teacher-forced score-steps.md
(each step scored beside the answer key's other steps).

    python -I natural/tools/run_chain.py --mock --round T0
    python -I natural/tools/run_chain.py --teacher-forced --server http://127.0.0.1:8888 --project <id> \
        --owner-go "<his words, verbatim>" --round T1 [--steps B3]
    python -I natural/tools/run_chain.py --chain --server ... --project <id> --owner-go "..." --round T2 --runs 3

Exit 0 when every run's items made match its items to make; 1 otherwise. Scores are reported, never a pass.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import block_shapes as S  # noqa: E402
import parse_blocks as P  # noqa: E402
import score_run as R  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ASKS = ROOT / "natural" / "asks" / "quest-structure"
QUEST_DIR = ROOT / "natural" / "runs" / "lantern-demo"
KEY = QUEST_DIR / "answer-key"
START, END = "----- ASK START -----", "----- ASK END -----"
PLOT_LABEL = "THE AUTHOR'S CHAPTER PLOT"
MODEL = "qwen3-32b"
GEN_DEFAULTS = {"model": MODEL, "max_tokens": 8000, "prompt_suffix": "/think", "retries": 0, "n": 1}
TERMINAL = ("done", "consumed", "failed", "cancelled")


# ---------------------------------------------------------------- inputs
def read_ask(step: str):
    raw = (ASKS / f"{step}.md").read_text(encoding="utf-8")
    body = raw.split(START, 1)[1].split(END, 1)[0].strip("\n")
    m = re.search(r"^STATUS: (\S+)", raw, re.M)
    return body, (m.group(1) if m else "?")


def prior_label(step: str) -> str:
    return f"THE BLOCK OF STEP {step}"


def build_request(step: str, plot: str, earlier: dict) -> dict:
    """The structured `stage_plan` inputs for one step: the plot, the earlier steps' blocks, the ask."""
    ask, _ = read_ask(step)
    prior = [{"label": PLOT_LABEL, "text": plot}]
    for s in S.STEPS[: S.STEPS.index(step)]:
        if s in earlier:
            prior.append({"label": prior_label(s), "text": earlier[s].strip()})
    return {"stage": S.TITLES[step], "ask": ask, "prior": prior, "doctrine_off": True}


def rel(p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(p)


def compile_locally(request: dict, gen: dict) -> str:
    sys.path.insert(0, str(ROOT))
    import loom_engine as E  # noqa: E402
    p = E.compile_stage_plan(request)
    sfx = str(gen.get("prompt_suffix") or "").strip()
    return p + ("\n\n" + sfx if sfx else "")


# ---------------------------------------------------------------- backends
class MockBackend:
    name = "mock"

    def __init__(self, canned: Path, gen: dict):
        self.canned, self.gen = Path(canned), gen

    def preflight(self, steps) -> list:
        return [f"mock: {self.canned / (s + '.txt')} is missing" for s in steps
                if not (self.canned / f"{s}.txt").exists()]

    def call(self, step: str, request: dict) -> dict:
        t0 = time.time()
        text = (self.canned / f"{step}.txt").read_text(encoding="utf-8")
        return {"text": text, "seconds": round(time.time() - t0, 3), "status": "done",
                "prompt": compile_locally(request, self.gen),
                "prompt_source": "compiled locally by loom_engine.compile_stage_plan (no server)",
                "job": None, "corr": None, "sealed": None,
                "note": f"mock: canned output {rel(self.canned / (step + '.txt'))}"}


class LoomQueueBackend:
    name = "loom-queue"

    def __init__(self, server: str, project: str, gen: dict, owner_go: str, max_wait_s: float, poll_s: float):
        self.server, self.project, self.gen = server.rstrip("/"), project, gen
        self.owner_go, self.max_wait_s, self.poll_s = owner_go, max_wait_s, poll_s
        self.projects_root = None

    def _get(self, path: str, timeout: float = 30):
        with urllib.request.urlopen(self.server + path, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")

    def _post(self, path: str, body: dict):
        req = urllib.request.Request(self.server + path, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")

    def preflight(self, steps) -> list:
        out = []
        if not self.owner_go.strip():
            out.append("no --owner-go: the owner's go for the GPU, in his words, is required for any model call")
        if not self.project.strip():
            out.append("no --project: the Story Loom project the jobs (and their sealed folders) belong to")
        for s in steps:
            _, status = read_ask(s)
            if status.upper().startswith("DRAFT") or status == "?":
                out.append(f"the {s} ask is {status}: the owner approves the asks before any run (gate 1)")
        try:
            self._get("/loom/health", timeout=5)
        except Exception as e:  # noqa: BLE001
            out.append(f"Story Loom does not answer at {self.server} ({e}); the owner starts it, never this tool")
        else:
            try:
                self.projects_root = self._get("/loom/workspace").get("projects")
            except Exception:  # noqa: BLE001
                self.projects_root = None
        return out

    def call(self, step: str, request: dict) -> dict:
        body = {"project": self.project, "kind": "stage_plan", "target": {},
                "inputs": {"structured": request, "pools": []}, "gen": self.gen, "priority": "batch",
                "origin": {"tool": "natural/tools/run_chain.py", "step": step}}
        t0 = time.time()
        sub = self._post("/loom/jobs", body)
        job, corr = sub.get("job_id"), sub.get("corr")
        if not job:
            raise RuntimeError(f"Story Loom refused the job: {sub}")
        res, status = {}, "queued"
        while True:
            res = self._get(f"/loom/jobs/{job}/result")
            status = str((res.get("job") or {}).get("status") or "")
            if status in TERMINAL:
                break
            if time.time() - t0 > self.max_wait_s:
                status = f"still {status or 'queued'} after {int(self.max_wait_s)}s - left running, not cancelled"
                break
            time.sleep(self.poll_s)
        seconds = round(time.time() - t0, 1)
        cands = res.get("candidates") or []
        text = str((cands[0] if cands else {}).get("text") or "")
        prompt, src = None, "the server's sealed prompt"
        try:
            prompt = self._get(f"/loom/jobs/{job}/prompt").get("text")
        except Exception as e:  # noqa: BLE001
            src = f"not fetched: {e}"
        month = f"{corr[2:6]}-{corr[6:8]}" if corr and len(corr) > 8 else "?"
        where = f"{self.project}/requests/{month}/{corr}"
        sealed = str(Path(self.projects_root) / where) if self.projects_root else f"<projects root>/{where}"
        meta = {k: (cands[0] if cands else {}).get(k)
                for k in ("finish_reason", "token_count", "tokens_per_second", "model_key", "seed", "temperature")}
        return {"text": text, "seconds": seconds, "status": status, "prompt": prompt, "prompt_source": src,
                "job": job, "corr": corr, "sealed": sealed, "meta": meta,
                "error": (res.get("job") or {}).get("error")}


# ---------------------------------------------------------------- one run
def next_folder(round_name: str, nn, folder=None) -> Path:
    if folder:
        d = Path(folder)
        if d.exists():
            raise SystemExit(f"REFUSED: {d} exists; a run folder is never overwritten")
        return d
    if nn:
        d = QUEST_DIR / f"{round_name}-{int(nn):02d}"
        if d.exists():
            raise SystemExit(f"REFUSED: {d} exists; a run folder is never overwritten")
        return d
    for i in range(1, 100):
        d = QUEST_DIR / f"{round_name}-{i:02d}"
        if not d.exists():
            return d
    raise SystemExit("REFUSED: 99 runs of this round already")


def write(p: Path, payload) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        p.write_text(payload, encoding="utf-8")
    else:
        p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def parsed_or_refusal(step: str, text: str) -> dict:
    try:
        return P.parse(step, text)
    except P.Refused as e:
        return {"step": step, "refused": e.refusals}


def score_steps_alone(folder: Path, steps, ctx) -> str:
    """For teacher-forced runs: each model step scored beside the answer key's other four blocks."""
    key = R.read_blocks(KEY)
    rows = ["# Each step alone, beside the answer key's other blocks", "",
            "T1's go/stop per step reads the first three columns (bootstrap 6, PLAN 6).", "",
            "| step | 1 format | 2 allowed actions | 3 nothing invented | 6 alignment | 4 plot kept | 5 separation | "
            "8 closeness |", "|---|---|---|---|---|---|---|---|"]
    detail = []
    for s in steps:
        texts = dict(key)
        texts[s] = (folder / f"{s}.txt").read_text(encoding="utf-8")
        sc = R.score_texts(texts, ctx)
        by = {r["id"]: r for r in sc["criteria"]}
        rows.append(f"| {s} | " + " | ".join(f"{R.show(by[c])} ({by[c]['value']})" for c in
                                              ("1", "2", "3", "6", "4", "5", "8")) + " |")
        detail.append(R.sheet(f"{s} beside the answer key", sc))
    return "\n".join(rows) + "\n\n" + "\n".join(detail)


def run_once(args, backend, mode: str, steps, plot: str, ctx) -> dict:
    folder = next_folder(args.round, args.nn, args.folder)
    folder.mkdir(parents=True)
    key_texts = R.read_blocks(KEY) if mode == "teacher-forced" else {}
    write(folder / "inputs" / "plot.md", plot)
    for s in steps:
        write(folder / "inputs" / "asks" / f"{s}.md", read_ask(s)[0] + "\n")
    run = {"round": args.round, "folder": rel(folder), "mode": mode,
           "backend": backend.name, "gen": backend.gen, "owner_go": getattr(backend, "owner_go", None),
           "project": getattr(backend, "project", None), "started": time.strftime("%Y-%m-%d %H:%M:%S"),
           "items_to_make": list(steps), "calls": {}}
    write(folder / "run.json", run)
    own = {}
    for s in steps:
        earlier = key_texts if mode == "teacher-forced" else own
        req = build_request(s, plot, earlier)
        write(folder / f"{s}.request.json", {"kind": "stage_plan", "structured": req, "gen": backend.gen,
                                             "priors_from": "answer key" if mode == "teacher-forced" else
                                             "this run's own earlier outputs"})
        print(f"[{folder.name}] {s} ... ", end="", flush=True)
        try:
            got = backend.call(s, req)
        except (urllib.error.URLError, RuntimeError, OSError) as e:
            got = {"text": "", "seconds": None, "status": f"error: {e}", "prompt": None, "job": None,
                   "corr": None, "sealed": None}
        text = got.get("text") or ""
        if text.strip():
            write(folder / f"{s}.txt", text if text.endswith("\n") else text + "\n")
            own[s] = text
        if got.get("prompt"):
            write(folder / f"{s}.prompt.txt", got["prompt"])
        parsed = parsed_or_refusal(s, text) if text.strip() else {"step": s, "refused": [
            {"code": "no-output", "detail": got.get("status"), "line": 0}]}
        write(folder / f"{s}.parsed.json", parsed)
        run["calls"][s] = {k: got.get(k) for k in ("seconds", "status", "job", "corr", "sealed", "prompt_source",
                                                   "meta", "error", "note") if got.get(k) is not None}
        run["calls"][s]["parsed"] = "refused" not in parsed
        print(f"{got.get('status')} in {got.get('seconds')}s; "
              f"{'parsed' if 'refused' not in parsed else 'REFUSED by the parser'}")
        write(folder / "run.json", run)
    made = [s for s in S.STEPS if (folder / f"{s}.txt").exists()]
    run["items_made"] = made
    run["items_missing"] = [s for s in steps if s not in made]
    run["items_extra"] = [s for s in made if s not in steps]
    run["items_match"] = not run["items_missing"] and not run["items_extra"]
    run["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    sc = R.score_dir(folder, ctx)
    write(folder / "score.json", R.public(sc))
    write(folder / "score.md", R.sheet(run["folder"], sc))
    run["score"] = f"{sc['full']}/{sc['of']}; hard refusals: {', '.join(sc['hard_refused']) or 'none'}"
    if mode == "teacher-forced":
        write(folder / "score-steps.md", score_steps_alone(folder, [s for s in steps if s in made], ctx))
    write(folder / "run.json", run)
    print(f"[{folder.name}] items to make {steps} / made {made}: "
          f"{'MATCH' if run['items_match'] else 'MISMATCH - refused'}; score {run['score']}")
    return run


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mock", action="store_true")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--teacher-forced", action="store_true")
    g.add_argument("--chain", action="store_true")
    ap.add_argument("--round", required=True, help="T0, T1, T2 ... (the run folder is <round>-<nn>)")
    ap.add_argument("--nn", help="the run number; default: the next free one")
    ap.add_argument("--folder", type=Path, help="an explicit run folder (must not exist); one run only")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--steps", default=",".join(S.STEPS), help="teacher-forced only: e.g. B3 or B2,B4")
    ap.add_argument("--canned", type=Path, default=KEY, help="mock: the folder of canned outputs")
    ap.add_argument("--server", default="http://127.0.0.1:8888")
    ap.add_argument("--project", default="")
    ap.add_argument("--owner-go", default="", help="the owner's go for the GPU, verbatim")
    ap.add_argument("--max-tokens", type=int, default=GEN_DEFAULTS["max_tokens"])
    ap.add_argument("--temperature", type=float)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--max-wait-min", type=float, default=90)
    ap.add_argument("--poll-s", type=float, default=5)
    ap.add_argument("--plot", type=Path, help="the owner's plot file (default: the Lantern Keeper demo)")
    ap.add_argument("--quest-dir", type=Path, help="where the run folders go (default: natural/runs/lantern-demo)")
    ap.add_argument("--no-key", action="store_true", help="a quest with no answer key: closeness n/a")
    ap.add_argument("--facts", type=Path, help="with --no-key: this quest's plot-facts.tsv (else criterion 4 is n/a)")
    ap.add_argument("--thinking", choices=("on", "off"), default="on",
                    help="off sends /no_think (a variant knob, AGENTS rule 11); on is the default /think")
    a = ap.parse_args(argv)
    global QUEST_DIR
    if a.quest_dir:
        QUEST_DIR = a.quest_dir if a.quest_dir.is_absolute() else ROOT / a.quest_dir
    if a.no_key and (a.teacher_forced or a.mock):
        ap.error("--no-key runs a chain on the model: teacher-forced and mock need an answer key")
    mode = "teacher-forced" if a.teacher_forced else "chain"
    if not a.mock and not (a.teacher_forced or a.chain):
        ap.error("say --mock, --teacher-forced or --chain")
    steps = [s.strip() for s in a.steps.split(",") if s.strip()]
    bad = [s for s in steps if s not in S.STEPS]
    if bad:
        ap.error(f"unknown step(s) {bad}")
    if a.folder and a.runs != 1:
        ap.error("--folder names one run folder; use it with --runs 1")
    if mode == "chain" and steps != list(S.STEPS):
        ap.error("--steps is for --teacher-forced only; a chain runs B1..B5")
    gen = dict(GEN_DEFAULTS, max_tokens=a.max_tokens)
    if a.thinking == "off":
        gen["prompt_suffix"] = "/no_think"
    if a.temperature is not None:
        gen["temperature"] = a.temperature
    if a.seed is not None:
        gen["seed"] = a.seed
    a.owner_go = a.owner_go.strip()
    backend = (MockBackend(a.canned, gen) if a.mock else
               LoomQueueBackend(a.server, a.project, gen, a.owner_go, a.max_wait_min * 60, a.poll_s))
    problems = backend.preflight(steps)
    if problems:
        for p in problems:
            print("REFUSED:", p)
        print("RUN REFUSED: nothing was sent")
        return 1
    print(f"item list to make, per run: {steps} ({mode}, backend {backend.name}, {a.runs} run(s))")
    plot_path = (a.plot if a.plot.is_absolute() else ROOT / a.plot) if a.plot else R.PLOT
    plot = R.owner_plot(plot_path).strip() + "\n"
    facts = (a.facts if a.facts.is_absolute() else ROOT / a.facts) if a.facts else None
    ctx = (R.context(key_dir=None, plot_path=plot_path, facts_path=facts) if a.no_key
           else R.context(plot_path=plot_path))
    runs = [run_once(a, backend, mode, steps, plot, ctx) for _ in range(a.runs)]
    if a.runs > 1:
        folders = [ROOT / r["folder"] for r in runs]
        parsed = [R.parse_texts(R.read_blocks(f)) for f in folders]
        st = R.c7(parsed, ctx)
        print(f"round stability over {len(runs)} runs: {st['value']}")
    ok = all(r["items_match"] for r in runs)
    print(("RUN DONE" if ok else "RUN REFUSED") + f": {len(runs)} run(s): " +
          ", ".join(f"{r['folder']} ({r['score']})" for r in runs))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
