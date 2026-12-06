"""The raw door (slice Q0, KICKOFF M53): a job whose prompt is ours, verbatim - Story Loom's job layer already uses
`inputs.prompt` as given (loom-server `_prompts_for`: "if inp.get('prompts') or inp.get('prompt')"), so the queue, the
corr, the sealed request folder and the result are the lab's and the frame is ours (compile_ask.py). No change to
loom-server.py was needed; `kind` stays "stage_plan" only for routing and the job's display name.

    from raw_backend import RawQueueBackend   # the same call(step, request) as run_chain.LoomQueueBackend
"""
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_chain as RC  # noqa: E402
from compile_ask import compile_ask  # noqa: E402


class RawQueueBackend(RC.LoomQueueBackend):
    name = "loom-queue-raw"

    def call(self, step: str, request: dict) -> dict:
        prompt = compile_ask(request, self.gen)
        body = {"project": self.project, "kind": "stage_plan", "target": {},
                "inputs": {"prompt": prompt,
                           "structured": {"stage": request.get("stage"), "frame": "raw (compile_ask.py)",
                                          "sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]}},
                "gen": self.gen, "priority": "batch",
                "origin": {"tool": "natural/tools/raw_backend.py", "step": step}}
        t0 = time.time()
        sub = self._post("/loom/jobs", body)
        job, corr = sub.get("job_id"), sub.get("corr")
        if not job:
            raise RuntimeError(f"Story Loom refused the job: {sub}")
        res, status = {}, "queued"
        while True:
            res = self._get(f"/loom/jobs/{job}/result")
            status = str((res.get("job") or {}).get("status") or "")
            if status in RC.TERMINAL:
                break
            if time.time() - t0 > self.max_wait_s:
                status = f"still {status or 'queued'} after {int(self.max_wait_s)}s - left running, not cancelled"
                break
            time.sleep(self.poll_s)
        seconds = round(time.time() - t0, 1)
        cands = res.get("candidates") or []
        text = str((cands[0] if cands else {}).get("text") or "")
        sent, src = None, "the server's sealed prompt"
        try:
            sent = self._get(f"/loom/jobs/{job}/prompt").get("text")
        except Exception as e:  # noqa: BLE001
            src = f"not fetched: {e}"
        if sent is not None and sent.strip() != prompt.strip():
            src = "DISAGREE: the server's sealed prompt differs from ours (kept both: *-request.txt is ours)"
        month = f"{corr[2:6]}-{corr[6:8]}" if corr and len(corr) > 8 else "?"
        where = f"{self.project}/requests/{month}/{corr}"
        sealed = str(Path(self.projects_root) / where) if self.projects_root else f"<projects root>/{where}"
        meta = {k: (cands[0] if cands else {}).get(k)
                for k in ("finish_reason", "token_count", "tokens_per_second", "model_key", "seed", "temperature")}
        return {"text": text, "seconds": seconds, "status": status, "prompt": prompt, "prompt_source": src,
                "job": job, "corr": corr, "sealed": sealed, "meta": meta, "error": (res.get("job") or {}).get("error"),
                "frame": "raw"}
