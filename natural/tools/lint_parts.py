"""Flag quest parts with missing actions, unanswered questions, combined routes, or unspecified handovers."""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_script as RS  # noqa: E402

ACTS = (r"\b(goes|go|travels|returns|walks|rides|leads|follows|finds|comes|arrives|talks|asks|tells|says|shows|answers|agrees|"
        r"refuses|initiates|convinces|offers|gives|hands|takes|pays|gets|brings|kills|clears|defeats|fights|picks)\b")
ASKS = r"\basks?\b"
ANSWERS = r"\b(answers?|agrees?|refuses?|says|takes (?:them|him|you|the player)|gives|tells)\b|\[OWNER"
GIVES = r"\bgives (?:the player|him|you) (?!the quest\b)"


def lint(quest: str) -> list:
    """[{where, flag, why}] for one quest file (read through run_script, so --inputs applies)."""
    plan = RS.read_structure(quest)
    out = []
    for st in plan["steps"]:
        text, where = st["text"], f"PART {st['n']}"
        if "[OWNER" in text:
            out.append({"where": where, "flag": "slot", "why": "an [OWNER] slot: the run is refused until he fills it (gate 1)"})
        if re.search(r"\bWay [A-Z]:", text) and len(set(re.findall(r"\bWay ([A-Z]):", text))) > 1:
            out.append({"where": where, "flag": "F3 two ways in one", "why": "the part holds more than one way: each way needs its own words, or one step is written for both"})
            continue
        if not re.search(ACTS, text):
            out.append({"where": where, "flag": "F1 nothing happens", "why": "no action in the part: the step has nothing to end on"})
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        for i, s in enumerate(sentences):
            if re.search(ASKS, s) and not any(re.search(ANSWERS, later) for later in sentences[i + 1:]):
                out.append({"where": where, "flag": "F2 an open answer", "why": "the player asks, and the part does not say what he is answered: a model will decide it"})
                break
    if re.search(GIVES, plan.get("offer", "")) and not plan.get("offer_gives"):
        out.append({"where": "OFFER", "flag": "F4 a silent hand-over", "why": "the offer gives the player a thing and no OFFER GIVES: line names it"})
    return out


def main(argv) -> int:
    if not argv or argv[0].startswith("-"):
        print(__doc__); return 2
    if "--inputs" in argv:
        RS.INPUTS = (RS.ROOT / argv[argv.index("--inputs") + 1]).resolve()
    flags = lint(argv[0])
    for f in flags:
        print(f"{f['where']:8} {f['flag']:22} {f['why']}")
    print(f"{argv[0]}: {len(flags)} flagged" if flags else f"{argv[0]}: nothing flagged")
    return 1 if flags else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
