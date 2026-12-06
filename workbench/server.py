"""The workbench server: the Prose page (Cydonia writes, the owner's two gates) and the Runner page (compile, the
engine's verdict). natural/PLAN-prose-and-runner-pages.md. Stdlib only, local only.

    python -X utf8 -I workbench/server.py [--port 8772] [--loom http://127.0.0.1:8888] [--project quest-demo]
                                          [--mock-writer <file.txt> [--mock-seconds N] [--state <dir>]]

Everything shown is read from disk on each request. A model runs only through Story Loom's queue, only when the owner
typed his GPU go on the page, one Prose job at a time (M50). --mock-writer answers every write with that file's text
and posts nothing (the tests' mode): it then writes only throwaway runs (natural/runs/_<name>/), keeps the ledger and
the bank in --state (default: a fresh temp folder) and labels its takes "mock"; --mock-seconds holds each mock job in
flight that long (a reload during a job, a second write).
"""
import argparse
import tempfile
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runs as R  # noqa: E402

ARGS = None
JOB = {"lock": threading.Lock(), "current": None, "last": None}   # the one Prose job in flight (M50)


def loom_health() -> dict:
    try:
        with urllib.request.urlopen(ARGS.loom.rstrip("/") + "/loom/health", timeout=4) as r:
            h = json.loads(r.read() or b"{}")
        g = h.get("generation") or {}
        return {"loom": "up", "queued": g.get("queued"), "running": g.get("running"), "last": g.get("last")}
    except Exception as e:  # noqa: BLE001
        return {"loom": "down", "why": str(e)[:200]}


def writer_gen() -> dict:
    return {"model": R.WRITER, "max_tokens": 1500, "prompt_suffix": "", "retries": 0, "n": 1}


def run_write(d: Path, conv: str, take: str, request: dict, gpu_go: str) -> None:
    from compile_ask import compile_ask
    text = compile_ask(request, writer_gen())
    try:
        if ARGS.mock_writer:
            time.sleep(max(0.0, ARGS.mock_seconds))
            got = {"text": Path(ARGS.mock_writer).read_text(encoding="utf-8"), "prompt": text, "status": "done",
                   "seconds": ARGS.mock_seconds, "meta": {"mock": ARGS.mock_writer}}
        else:
            from raw_backend import RawQueueBackend
            backend = RawQueueBackend(ARGS.loom, ARGS.project, writer_gen(), gpu_go, 40 * 60, 5)
            got = backend.call(f"prose-{conv}-{take}", request)
        R.record_write(d, conv, take, got, gpu_go, text)
        JOB["last"] = {"run": R.rel(d), "conv": conv, "take": take, "status": got.get("status"), "when": time.strftime("%H:%M:%S")}
    except Exception as e:  # noqa: BLE001
        JOB["last"] = {"run": R.rel(d), "conv": conv, "take": take, "status": "failed", "error": f"{type(e).__name__}: {e}"[:300]}
        try:
            meta = {"mock": ARGS.mock_writer} if ARGS.mock_writer else None
            R.record_write(d, conv, take, {"text": "", "status": "failed", "error": f"{type(e).__name__}: {e}", "meta": meta}, gpu_go, text)
        except Exception:  # noqa: BLE001
            traceback.print_exc()   # the take's files could not be written: JOB["last"] still says why
    finally:
        JOB["current"] = None


def writable(run) -> Path:
    """The run folder for a route that writes; with --mock-writer only a throwaway copy (natural/runs/_<name>/)."""
    d = R.run_dir(run)
    if ARGS.mock_writer and not R.is_throwaway(d):
        raise R.Refused(f"the mock writer writes only throwaway runs (natural/runs/_<name>/), not {R.rel(d)}: "
                        "a mock verdict or take must never land in a real run")
    return d


def start_write(body: dict) -> dict:
    writable(body.get("run"))
    d, take, request = R.check_write(body.get("run"), body.get("conv"), str(body.get("gpu_go") or ""))
    with JOB["lock"]:
        if JOB["current"]:
            raise R.Refused(f"a Prose job is already on the queue ({JOB['current']['conv']} {JOB['current']['take']}): "
                            "one request at a time (M50)")
        h = {} if ARGS.mock_writer else loom_health()
        if h.get("loom") == "down":
            raise R.Refused(f"Story Loom is not answering on {ARGS.loom}: start it with ./start.sh")
        if h.get("queued") or h.get("running"):
            raise R.Refused("Story Loom's queue is busy with another job: one request at a time (M50)")
        JOB["current"] = {"run": R.rel(d), "conv": body["conv"], "take": take, "since": time.strftime("%H:%M:%S")}
    threading.Thread(target=run_write, args=(d, body["conv"], take, request, str(body["gpu_go"])), daemon=True).start()
    return {"started": JOB["current"]}


def run_tool(args: list) -> dict:
    p = subprocess.run([sys.executable, "-X", "utf8", "-I"] + args, cwd=str(R.ROOT), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    return {"exit": p.returncode, "stdout": p.stdout[-20000:], "stderr": p.stderr[-8000:], "command": " ".join(args)}


# The optional quest editor uses the compiled output path as its player preview identifier.
QUEST_EDITOR = Path(os.environ.get("QUEST_EDITOR", str(R.ROOT.parent / "quest-editor")))
QUEST_EDITOR_URL = os.environ.get("QUEST_EDITOR_URL", "http://127.0.0.1:8767/quest-flow.html")


def player_id(out: Path) -> str:
    return "-".join(out.resolve().relative_to((R.ROOT / "natural" / "out").resolve()).parts).lower()


def bake_player_view() -> dict:
    if not (QUEST_EDITOR / "bake.py").exists():
        return {"exit": 2, "stdout": "", "stderr": f"no quest editor at {QUEST_EDITOR} (QUEST_EDITOR)", "command": "bake.py"}
    p = subprocess.run([sys.executable, "-I", "bake.py"], cwd=str(QUEST_EDITOR), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    return {"exit": p.returncode, "stdout": p.stdout[-6000:], "stderr": p.stderr[-4000:], "command": f"{QUEST_EDITOR}/bake.py"}


def evidence(run: str) -> dict:
    d = R.run_dir(run)
    out = R.ROOT / "natural" / "out" / d.resolve().relative_to(R.RUNS.resolve())
    pid = player_id(out) if out.exists() else None
    baked = bool(pid) and (QUEST_EDITOR / "src" / "models" / f"{pid}.model.json").exists()
    return {"out": R.rel(out) if out.exists() else None,
            "report": R.read_json(out / "compile-report.json", None),
            "verdict": R.read_json(out / "engine-verdict.json", None),
            "player": {"url": f"{QUEST_EDITOR_URL}#q={pid}", "id": pid} if baked else None,
            "files": sorted(p.name for p in out.glob("**/*") if p.is_file()) if out.exists() else []}


class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        pass

    def send(self, code: int, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("application/json", "text/")) else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def handle_api(self, method: str, path: str, q: dict, body: dict):
        if method == "GET" and path == "/api/status":
            return {"loom": {"loom": "mock"} if ARGS.mock_writer else loom_health(), "job": JOB["current"], "last": JOB["last"], "writer": R.WRITER,
                    "mock_writer": bool(ARGS.mock_writer), "tags": R.TAGS}
        if method == "GET" and path == "/api/runs":
            return {"runs": R.list_runs()}
        if method == "GET" and path == "/api/run":
            return R.read_run(q.get("run", [""])[0])
        if method == "POST" and path == "/api/step-verdict":
            writable(body.get("run"))
            return R.step_verdict(body.get("run"), body.get("conv"), body.get("verdict"), str(body.get("words") or ""))
        if method == "POST" and path == "/api/scene-verdict":
            writable(body.get("run"))
            return R.scene_verdict(body.get("run"), body.get("conv"), body.get("verdict"), str(body.get("words") or ""))
        if method == "POST" and path == "/api/write":
            return start_write(body)
        if method == "POST" and path == "/api/take-verdict":
            writable(body.get("run"))
            tags = body.get("tags") if body.get("tags") is not None else []   # passed as sent: a string is refused by its shape
            return R.take_verdict(body.get("run"), body.get("conv"), body.get("take"), body.get("verdict"), tags, str(body.get("words") or ""))
        if method == "GET" and path == "/api/evidence":
            return evidence(q.get("run", [""])[0])
        if method == "POST" and path == "/api/compile":
            d = writable(body.get("run"))
            args = ["natural/tools/compile_script_quest.py", R.rel(d)] + (["--play-only"] if body.get("play_only") else [])
            tool = run_tool(args)
            return {"tool": tool, "player_bake": bake_player_view() if tool["exit"] == 0 else None, **evidence(R.rel(d))}
        if method == "POST" and path == "/api/engine":
            writable(body.get("run"))
            ev = evidence(body.get("run"))
            if not ev["out"]:
                raise R.Refused("compile first: there is no compiled quest for this run")
            return {"tool": run_tool(["natural/tools/engine_evidence.py", ev["out"]]), **evidence(body.get("run"))}
        return None

    def route(self, method: str):
        u = urlparse(self.path)
        try:
            body = {}
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    raise R.Refused("the request body is not JSON")
                if not isinstance(body, dict):
                    raise R.Refused("the request body must be a JSON object")
            if u.path.startswith("/api/"):
                res = self.handle_api(method, u.path, parse_qs(u.query), body)
                return self.send(404, {"error": "no such route"}) if res is None else self.send(200, res)
            if method != "GET":
                return self.send(405, {"error": "GET only"})
            name = "index.html" if u.path in ("", "/") else u.path.lstrip("/")
            f = (HERE / name).resolve()
            if HERE.resolve() not in f.parents or not f.is_file() or f.suffix not in (".html", ".css", ".mjs", ".js", ".svg"):
                return self.send(404, {"error": "not found"})
            ctype = "text/javascript" if f.suffix in (".mjs", ".js") else (mimetypes.guess_type(f.name)[0] or "text/plain")
            return self.send(200, f.read_bytes(), ctype)
        except R.Refused as e:
            return self.send(422, {"refused": str(e)})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self.send(500, {"error": f"{type(e).__name__}: {e}"})

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")


def configure(argv=None) -> argparse.Namespace:
    """The arguments, and in mock mode the ledger and the bank moved out of natural/ (never the owner's files)."""
    global ARGS
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8772)
    ap.add_argument("--loom", default="http://127.0.0.1:8888")
    ap.add_argument("--project", default="quest-demo")
    ap.add_argument("--mock-writer", default="")
    ap.add_argument("--mock-seconds", type=float, default=0.0)
    ap.add_argument("--state", default="")
    ARGS = ap.parse_args(argv)
    if ARGS.mock_writer:
        state = Path(ARGS.state).resolve() if ARGS.state else Path(tempfile.mkdtemp(prefix="wb-mock-state-"))
        if state == R.ROOT / "natural" or R.ROOT / "natural" in state.parents:
            raise SystemExit(f"REFUSED: --state {state} is inside natural/: the mock writer never writes the real ledger or bank")
        R.LEDGERS, R.BANK = state / "ledgers", state / "bank"
    return ARGS


def main(argv=None) -> int:
    configure(argv)
    # Windows: SO_REUSEADDR lets a second server bind a port another one holds, and requests then reach either one -
    # 8770 was already a review page when this server first started there (2026-11-21). Refuse a taken port.
    ThreadingHTTPServer.allow_reuse_address = False
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), H)
    except OSError as e:
        print(f"REFUSED: port {ARGS.port} is taken ({e}); pass --port <a free port>", flush=True)
        return 2
    mock = f", MOCK writer {ARGS.mock_writer}: throwaway runs only, ledger and bank in {R.LEDGERS.parent}" if ARGS.mock_writer else ""
    print(f"workbench on http://127.0.0.1:{ARGS.port}/ (loom {ARGS.loom}, writer {R.WRITER}{mock})", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
