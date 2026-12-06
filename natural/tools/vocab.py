"""Read the quest vocabulary used by the local checker and generation tools."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACTIONS_TSV = ROOT / "natural" / "asks" / "quest-structure" / "actions.tsv"
QUEST_WORDS = ROOT / "docs" / "quest-words.md"
NOT_OFFERED = "not offered"
COLUMNS = ("word", "kind", "phrase", "note")

LIST_HEAD = {
    "fact": "ACTION LIST (what a step can end on; copy one phrase exactly, as it stands):",
    "effect": "EFFECT LIST (what can happen in the world the moment a step ends; copy one phrase exactly, "
              "or write nothing):",
}


def norm(text: str) -> str:
    """Compare phrases case-blind and space-blind; nothing else is forgiven."""
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def load_actions(path: Path = ACTIONS_TSV) -> list:
    rows = []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if not lines or tuple(lines[0].split("\t")) != COLUMNS:
        raise ValueError(f"{path}: the first line must be the header {chr(9).join(COLUMNS)!r}")
    for n, ln in enumerate(lines[1:], start=2):
        if not ln.strip():
            continue
        cells = ln.split("\t")
        if len(cells) == 3:
            cells.append("")
        if len(cells) != 4:
            raise ValueError(f"{path}:{n}: expected 4 tab-separated cells, got {len(cells)}")
        rows.append(dict(zip(COLUMNS, (c.strip() for c in cells)), line=n))
    return rows


def offered(rows: list, kind: str) -> list:
    return [r["phrase"] for r in rows if r["kind"] == kind and r["phrase"] != NOT_OFFERED]


def quest_words(path: Path = QUEST_WORDS) -> dict:
    """The facts and effects of the generated word list, by section."""
    out, section = {"fact": [], "effect": []}, None
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if ln.startswith("## "):
            section = ("fact" if ln.startswith("## Facts") else
                       "effect" if ln.startswith("## Effects") else None)
            continue
        m = re.match(r"^\|\s*`([A-Za-z]+)`\s*\|", ln)
        if m and section:
            out[section].append(m.group(1))
    return out


def coverage_refusals(rows: list, words: dict) -> list:
    """Every fact and effect has a row: a phrase, or `not offered` with a reason. Nothing else."""
    refusals = []
    seen = {}
    for r in rows:
        if r["word"] in seen:
            refusals.append(f"actions.tsv:{r['line']}: {r['word']} has a second row")
        seen[r["word"]] = r
        if r["kind"] not in ("fact", "effect"):
            refusals.append(f"actions.tsv:{r['line']}: kind must be fact or effect, not {r['kind']!r}")
        if not r["phrase"]:
            refusals.append(f"actions.tsv:{r['line']}: {r['word']} has no phrase")
        if r["phrase"] == NOT_OFFERED and not r["note"]:
            refusals.append(f"actions.tsv:{r['line']}: {r['word']} is not offered but gives no reason")
    for kind, names in words.items():
        for w in names:
            r = seen.get(w)
            if r is None:
                refusals.append(f"actions.tsv: the {kind} {w} has neither a phrase nor a 'not offered' row")
            elif r["kind"] != kind:
                refusals.append(f"actions.tsv:{r['line']}: {w} is a {kind} in quest-words.md, not a {r['kind']}")
    known = {w for names in words.values() for w in names}
    for r in rows:
        if r["word"] not in known:
            refusals.append(f"actions.tsv:{r['line']}: {r['word']} is not a word of quest-words.md")
    phrases = [norm(r["phrase"]) for r in rows if r["phrase"] != NOT_OFFERED]
    for p in sorted({p for p in phrases if phrases.count(p) > 1}):
        refusals.append(f"actions.tsv: the phrase {p!r} is used twice")
    if norm("nothing") in phrases:
        refusals.append("actions.tsv: 'nothing' is reserved for ALSO HAPPENS and cannot be a phrase")
    return refusals


def render_list(rows: list, kind: str) -> str:
    """The exact list block an ask must contain, so the ask and the TSV can never drift apart."""
    return "\n".join([LIST_HEAD[kind]] + ["  " + p for p in offered(rows, kind)])


def split_action(text: str, phrases: list):
    """'arrives at the human city' -> ('arrives at', 'the human city'). The longest phrase that starts the text
    wins. (None, text) when no phrase starts it."""
    t = norm(text)
    for p in sorted((norm(p) for p in phrases), key=len, reverse=True):
        if t == p:
            return p, ""
        if t.startswith(p + " "):
            return p, t[len(p) + 1:].strip()
    return None, t
