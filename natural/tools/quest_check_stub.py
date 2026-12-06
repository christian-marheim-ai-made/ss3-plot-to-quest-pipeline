"""Validate quest files against the demo vocabulary and simulate simple trigger transitions."""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORDS_FILE = ROOT / "docs" / "quest-words.md"
TOP = {"format", "id", "version", "owner", "kind", "type", "area", "source", "subject", "shareable", "roles", "offer", "stages", "outcomes"}
KINDS = {"main", "grand_arc", "issued", "poster", "knowledge"}
TYPES = {"Courier", "Fighting", "Exploration", "Shady", "Unknown"}
ROLE_KINDS = {"location", "region", "npc", "item", "path", "set_piece"}
BINDS = {"anchor", "pool", "spawned", "issued", "port", "provided"}
OPTION_CHARS, LINE_CHARS, OPTIONS = 48, 640, 4
STAMP = {"engine": "stub"}
# the parts a resolving trigger's ONE action carries (SS3 quest_pkg::ACTION_EFFECTS, AUTH-5): what the game pays
ACTION_EFFECTS = ("Issue", "Consume", "IncreaseExperience", "IncreaseStanding", "DecreaseStanding", "IncreaseRegard", "DecreaseRegard")


def words() -> dict:
    """{'facts': {word: {arg: type}}, 'effects': {...}} from the copied table."""
    out, section = {"facts": {}, "effects": {}}, None
    for ln in WORDS_FILE.read_text(encoding="utf-8").splitlines():
        if ln.startswith("## Facts"):
            section = "facts"
        elif ln.startswith("## Effects"):
            section = "effects"
        elif ln.startswith("## "):
            section = None
        m = re.match(r"^\| `(\w+)` \| (.+) \|$", ln)
        if section and m:
            args = {a: t for a, t in re.findall(r"`(\w+)`: (\w+)", m.group(2))}
            out[section][m.group(1)] = args
    return out


def diag(sev, stage, rule, field, msg):
    return {"diag": {"sev": sev, "stage": stage, "rule": rule, "field": field, "msg": msg}, **STAMP}


def check_args(word: str, args: dict, schema: dict, roles: dict, field: str, out: list, effect: bool) -> None:
    for a, v in args.items():
        if effect and a == "required":
            continue
        if a not in schema:
            out.append(diag("error", "Q03", "unknown-arg", f"{field}.{word}.{a}", f"{word} has no argument {a} (it takes {', '.join(schema) or 'none'})"))
        elif schema[a] == "role" and v not in roles:
            out.append(diag("error", "Q01", "role-named", f"{field}.{word}.{a}", f"{a}: {v!r} names no role"))
        elif schema[a] == "int" and not isinstance(v, int):
            out.append(diag("error", "Q03", "int", f"{field}.{word}.{a}", f"{a} must be a whole number"))
        elif schema[a] == "bool" and not isinstance(v, bool):
            out.append(diag("error", "Q03", "bool", f"{field}.{word}.{a}", f"{a} must be true or false"))
    if effect and "required" not in args:
        out.append(diag("error", "Q03", "required-declared", field + "." + word, "an effect declares required: true or false"))


def build(src: dict, trees: dict, texts: dict | None = None) -> list:
    out, W = [], words()
    for k in src:
        if k not in TOP:
            out.append(diag("error", "Q00", "unknown-field", k, f"{k} is not a field of quest_src_v0"))
    for k in ("format", "id", "version", "owner", "kind", "roles", "stages", "outcomes"):
        if k not in src:
            out.append(diag("error", "Q00", "required", k, f"{k} is required"))
    if src.get("format") != "quest_src_v0":
        out.append(diag("error", "Q00", "format", "format", "format must be quest_src_v0"))
    if not re.fullmatch(r"[a-z0-9-]+", str(src.get("id", ""))):
        out.append(diag("error", "Q00", "id", "id", "lower-case letters, digits and dashes"))
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(src.get("version", ""))):
        out.append(diag("error", "Q00", "version", "version", "MAJOR.MINOR.PATCH"))
    if src.get("kind") not in KINDS:
        out.append(diag("error", "Q00", "kind", "kind", f"kind must be one of {', '.join(sorted(KINDS))}"))
    if src.get("type", "Unknown") not in TYPES:
        out.append(diag("error", "Q00", "type", "type", f"type must be one of {', '.join(sorted(TYPES))}"))
    roles = src.get("roles") or {}
    for name, r in roles.items():
        f = f"roles.{name}"
        if r.get("kind") not in ROLE_KINDS:
            out.append(diag("error", "Q00", "role-kind", f + ".kind", f"role kind must be one of {', '.join(sorted(ROLE_KINDS))}"))
        modes = [m for m in (r.get("bind") or {}) if m in BINDS]
        if len(modes) != 1 or len(r.get("bind") or {}) != 1:
            out.append(diag("error", "Q01", "one-binding", f + ".bind", "exactly one binding mode"))
        if r.get("kind") in ("npc", "item", "set_piece") and "on_lost" not in r:
            out.append(diag("error", "Q04", "loss-answered", f + ".on_lost", "an npc, item or set_piece role declares on_lost"))
    stages = src.get("stages") or []
    ids = [s.get("id") for s in stages]
    if not stages:
        out.append(diag("error", "Q00", "required", "stages", "at least one stage"))
    if len(set(ids)) != len(ids):
        out.append(diag("error", "Q00", "unique", "stages", "stage ids are unique"))
    outcomes = src.get("outcomes") or {}
    for o in outcomes:
        if not re.fullmatch(r"(Completed|Failed|Abandoned|Withdrawn):\w+", o):
            out.append(diag("error", "Q00", "outcome-name", f"outcomes.{o}", "Completed|Failed|Abandoned|Withdrawn:Name"))
    text_map = (texts or {}).get("texts", {})
    for si, s in enumerate(stages):
        f = f"stages[{si}]"
        if not s.get("on"):
            out.append(diag("error", "Q04", "stage-ends", f + ".on", f"stage {s.get('id')} has no trigger: it never ends"))
        obj = s.get("objective", "")
        if texts is not None and obj.startswith("q.") and not text_map.get(obj):
            out.append(diag("error", "Q06", "text-present", f + ".objective", f"no text for {obj}"))
        for ti, t in enumerate(s.get("on") or []):
            tf = f"{f}.on[{ti}]"
            if ("go" in t) == ("outcome" in t):
                out.append(diag("error", "Q00", "go-or-outcome", tf, "exactly one of go / outcome"))
            if "go" in t and t["go"] not in ids:
                out.append(diag("error", "Q04", "go-lands", tf + ".go", f"go names no stage: {t['go']}"))
            if "outcome" in t and t["outcome"] not in outcomes:
                out.append(diag("error", "Q04", "outcome-declared", tf + ".outcome", f"outcome not declared: {t['outcome']}"))
            for word, args in (t.get("when") or {}).items():
                if word not in W["facts"]:
                    out.append(diag("error", "Q03", "fact-word", tf + ".when", f"{word} is not a fact word of the edition"))
                else:
                    check_args(word, args or {}, W["facts"][word], roles, tf + ".when", out, False)
                if word == "DialogueChoice":
                    tree = trees.get(str(args.get("tree")))
                    node = next((n for n in (tree or {}).get("nodes", []) if n.get("id") == args.get("node")), None)
                    if not tree:
                        out.append(diag("error", "Q03", "tree-exists", tf + ".when.DialogueChoice.tree", f"no dialogue tree {args.get('tree')}"))
                    elif not node:
                        out.append(diag("error", "Q03", "node-exists", tf + ".when.DialogueChoice.node", f"no node {args.get('node')} in {args.get('tree')}"))
                    elif not 0 <= int(args.get("choice", -1)) < len(node.get("choices", [])):
                        out.append(diag("error", "Q03", "choice-exists", tf + ".when.DialogueChoice.choice", f"node {node['id']} has {len(node.get('choices', []))} choices"))
            for ei, e in enumerate(t.get("effects") or []):
                for word, args in e.items():
                    if word not in W["effects"]:
                        out.append(diag("error", "Q03", "effect-word", f"{tf}.effects[{ei}]", f"{word} is not an effect word of the edition"))
                    else:
                        check_args(word, args or {}, W["effects"][word], roles, f"{tf}.effects[{ei}]", out, True)
    for o, body in outcomes.items():
        for ci, c in enumerate(body.get("consequences") or []):
            for word, args in c.items():
                if word not in W["effects"]:
                    out.append(diag("error", "Q03", "effect-word", f"outcomes.{o}.consequences[{ci}]", f"{word} is not an effect word"))
                else:
                    check_args(word, args or {}, W["effects"][word], roles, f"outcomes.{o}.consequences[{ci}]", out, True)
    for tid, tree in trees.items():
        nodes = {n.get("id") for n in tree.get("nodes", [])}
        for n in tree.get("nodes", []):
            f = f"dialogue.{tid}.{n.get('id')}"
            line = str(n.get("line", ""))
            if not line.strip():
                out.append(diag("error", "Q06", "empty-text", f + ".line", "a node's line is empty"))
            if len(line) > LINE_CHARS:
                out.append(diag("error", "Q06", "budget", f + ".line", f"{len(line)} characters, over {LINE_CHARS}"))
            if re.search(r"[\[\]]", line):
                out.append(diag("error", "Q06", "marker", f + ".line", "a bracketed note in a spoken line"))
            ch = n.get("choices", [])
            if not 1 <= len(ch) <= OPTIONS:
                out.append(diag("warn", "Q06", "choices", f + ".choices", f"{len(ch)} choices (1..{OPTIONS})"))
            for ci, c in enumerate(ch):
                t = str(c.get("text", ""))
                if not t.strip() or len(t) > OPTION_CHARS:
                    out.append(diag("error", "Q06", "budget", f"{f}.c{ci}.text", f"option of {len(t)} characters (1..{OPTION_CHARS})"))
                for oc in c.get("outcomes", []):
                    if "goto_node" in oc and oc["goto_node"] not in nodes:
                        out.append(diag("error", "Q03", "goto-lands", f"{f}.c{ci}", f"goto_node {oc['goto_node']} is not in {tid}"))
    errors = sum(1 for d in out if d["diag"]["sev"] == "error")
    seal = hashlib.sha256(json.dumps(src, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    out.append({"errors": errors, **STAMP} if errors else {"seal": seal, **STAMP})
    return out


def fold(src: dict, ledger: list) -> list:
    stages = {s["id"]: s for s in src.get("stages", [])}
    cur = (src.get("stages") or [{}])[0].get("id")
    outcome, outbox, published, out, seen, pays, unpaid = None, [], [], [], set(), [], []
    for f in sorted(ledger, key=lambda x: x.get("tick", 0)):
        kind, args = f.get("kind"), f.get("args", {})
        res = "ig"
        if f.get("id") in seen:
            res = "dup"
        elif outcome is None and cur in stages:
            for t in stages[cur].get("on", []):
                (word, want), = t["when"].items()
                if word == kind and all(args.get(k) == v for k, v in (want or {}).items()):
                    res = "ok"
                    asked = [{"stage": cur, "name": next(iter(e)), "args": next(iter(e.values()))} for e in t.get("effects", [])]
                    outbox += asked
                    if "go" in t:
                        cur = t["go"]
                    else:
                        outcome, cur = t["outcome"], None
                        # AUTH-5, as the game does it: the resolving trigger's action parts are paid; an outcome's
                        # `consequences` are published and paid by nothing (NEEDS rev 3 AD-5)
                        pays += [{"name": e["name"], "args": e["args"]} for e in asked if e["name"] in ACTION_EFFECTS]
                        unpaid += list(src.get("outcomes", {}).get(outcome, {}).get("consequences", []))
                        published.append({"quest": src.get("id"), "outcome": outcome, "attempt": 1})
                    break
        seen.add(f.get("id"))
        out.append({"step": {"id": f.get("id"), "tick": f.get("tick"), "kind": kind, "res": res, "stage": cur, "outcome": outcome, "attempt": 1}, **STAMP})
    out.append({"final": {"stage": cur, "outcome": outcome, "attempt": 1, "outbox": outbox, "pays": pays,
                          "published": published, "recorded_unpaid": unpaid}, **STAMP})
    return out


def main(argv) -> int:
    if len(argv) < 3 or argv[0] not in ("build", "fold"):
        print(__doc__)
        return 2
    try:
        src = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        if argv[0] == "build":
            trees = {json.loads(p.read_text(encoding="utf-8"))["id"]: json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(argv[2]).glob("*.json"))}
            texts = json.loads(Path(argv[argv.index("--texts") + 1]).read_text(encoding="utf-8")) if "--texts" in argv else None
            lines = build(src, trees, texts)
        else:
            lines = fold(src, json.loads(Path(argv[2]).read_text(encoding="utf-8")).get("ledger", []))
    except (OSError, ValueError, KeyError) as e:
        print(json.dumps({"bad_input": str(e), **STAMP}))
        return 2
    for ln in lines:
        print(json.dumps(ln, ensure_ascii=True))
    return 1 if any("errors" in ln for ln in lines) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
