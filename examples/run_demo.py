"""Generate and compile the Lantern Keeper demo using scripted responses."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUEST = "lantern/quest-1"
RESPONSES = {
    "s02.1-p1-step": """#status "Follow the path to the lamp."#
#trigger Arrived{at: lantern_post}#
#status "Find the keeper."#
NO SCENE
""",
    "s03.1-p2-step": """#status "Tell the keeper the fog is rolling in."#
#trigger Talked{with: keeper}#
#status "The keeper will light the lamp."#
SCENE: keeper
""",
    "s03.1-p2-scene": """SPEAKER: keeper
TALKATIVE: plain
WORDS: plain
CONVEYS: the keeper will light the lamp to guide the boats
ANSWER 1: the player thanks the keeper -> end
""",
    "s03.1-p2-write": """SPEAKER: keeper
"I'll light the lamp. The boats will see it through the fog."
1 Thank you. They will be glad of it.
#end#
""",
}


def main():
    tools = ROOT / "natural" / "tools"
    demo_runs = ROOT / "natural" / "runs" / "lantern-demo"
    demo_runs.mkdir(parents=True, exist_ok=True)
    round_dir = Path(tempfile.mkdtemp(prefix="demo-", dir=demo_runs))
    with tempfile.TemporaryDirectory(prefix="lantern-responses-") as directory:
        replay = Path(directory)
        (replay / "run.json").write_text(json.dumps({"quest": QUEST, "shape": 1}), encoding="utf-8")
        for name, response in RESPONSES.items():
            (replay / f"{name}-response.txt").write_text(response, encoding="utf-8")
        subprocess.run(
            [sys.executable, "-B", str(tools / "run_script.py"), "--replay", str(replay), "--out", str(round_dir)],
            cwd=ROOT, check=True,
        )
    sample = round_dir / "script-01"
    replay_output, = round_dir.glob("replay-*")
    replay_output.rename(sample)
    report = json.loads((sample / "run.json").read_text(encoding="utf-8"))
    if any(call["refused"] for call in report["calls"].values()):
        raise SystemExit("A demo response failed to parse. See " + str(sample / "SUMMARY.md"))
    # The workbench reads response files by their standard names. The run metadata records replay mode.
    for name in RESPONSES:
        (sample / f"{name}-response.replayed.txt").rename(sample / f"{name}-response.txt")
    subprocess.run(
        [sys.executable, "-B", str(tools / "compile_script_quest.py"), str(sample.relative_to(ROOT)), "--play-only"],
        cwd=ROOT, check=True,
    )


if __name__ == "__main__":
    main()
