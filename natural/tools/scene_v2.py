"""Shape 2 of the script asks (natural/review-fable-2026-11-23/asks, DRAFT, the Fable review 2026-11-23): what a model
writes is words and closed words only; everything the harness already knows it keeps (the speaker, how much he talks,
what changes hands, where an answer leads in the game). Pure functions, no model, no file.

- a STEP has one `#status#` (the objective), one `#trigger#` from four forms, keys of the right kind  -> check_step
- a DESCRIBED conversation is OPENING lines, then per option  OPTION x / REPLY x / END x               -> parse_described
- the WRITER fills the same labels with words (the item list to make = the item list to check)         -> writer_view, parse_written
- the harness lays those words into the script of SCRIPT-FORMAT.md (the parser and compiler as before) -> lay_script
- from_v1 turns a recorded shape-1 description into shape 2 so a replay can assemble the write request

    python -X utf8 -I natural/tools/test_scene_v2.py
"""
import re

ENDS = ("continue", "talk ends", "again")
WAITS = "he turns to the player and waits"   # the fixed opening when the player speaks first (S-SCENE-PLOT, shape 2)
LETTERS = "abcd"
KINDS = {"at": "places", "marker": "places", "with": "people", "role": "people", "item": "items"}
TRIGGERS = {"Arrived": ("at",), "Talked": ("with",), "PickedUp": ("item",), "Killed": ("role",)}
_LINE = re.compile(r"^(OPENING|OPTION ([a-d])|REPLY ([a-d])|END ([a-d])):\s*(.*)$")


def keys_by_kind(lists: list) -> dict:
    """{'people': {...}, 'places': {...}, 'items': {...}} from the quest's lists (the giver is a person)."""
    out = {"people": set(), "places": set(), "items": set()}
    for r in lists:
        kind = "people" if r["kind"] in ("giver", "people", "bosses", "enemies") else r["kind"]
        if kind in out:
            out[kind].add(r["key"])
    return out


def check_step(parsed: dict, lists: list) -> list:
    """Refusals for a shape-2 step (parsed by run_script.parse_step): one status, a trigger of the four forms, every
    key of the right kind. The closed world, typed."""
    refused, kinds = [], keys_by_kind(lists)
    macros = parsed.get("macros", [])
    names = [m["macro"] for m in macros]
    if names.count("status") != 1:
        refused.append({"detail": f"one #status# line expected (the objective), {names.count('status')} found"})

    def want(key: str, kind: str, where: str) -> None:
        if key not in kinds[kind]:
            other = next((k for k, v in kinds.items() if key in v), None)
            refused.append({"detail": f"{where}: {key} is " + (f"one of the {other}, not one of the {kind}" if other else "not a key you were given")})

    for m in macros:
        name, args = m["macro"], m.get("args", [])
        if name == "trigger":
            word, body = args[0], (args[1] if len(args) > 1 else "")
            if word not in TRIGGERS:
                refused.append({"detail": f"#trigger {word}...#: a step ends on one of " + ", ".join(TRIGGERS)}); continue
            got = dict(p.split(":", 1) for p in (x.strip() for x in body.split(",")) if ":" in p)
            got = {k.strip(): v.strip() for k, v in got.items()}
            for arg in TRIGGERS[word]:
                if arg not in got:
                    refused.append({"detail": f"#trigger {word}#: no {arg}:"})
                else:
                    want(got[arg], KINDS[arg], f"#trigger {word}# {arg}:")
            extra = sorted(set(got) - set(TRIGGERS[word]))
            if extra:
                refused.append({"detail": f"#trigger {word}#: {', '.join(extra)} is not part of the form"})
        elif name == "direction":
            want(args[1], "places", "#direction#")
        elif name in ("give", "take"):
            want(args[0], "items", f"#{name}#")
    scene = parsed.get("scene")
    if scene:
        want(scene, "people", "SCENE:")
    return refused


def parse_described(text: str, ends=ENDS, ways=()) -> dict:
    """{opening: [str], options: [{id, says, reply, end}], refused: [{detail, lines?}]} - `ends` is the closed list
    the request gave for this talk; `ways` the owner's way letters when the ways split here (each must be named)."""
    lines = [x.strip() for x in text.replace("\r\n", "\n").split("\n") if x.strip()]
    res = {"opening": [], "options": [], "refused": []}
    if lines and lines[0].startswith("REFUSED:"):
        res["refused"].append({"detail": lines[0]})
        return res
    allowed = list(ends) + [f"way {w}" for w in ways]
    bad, opts = [], {}
    for ln in lines:
        m = _LINE.match(ln)
        if not m or not m.group(5).strip():
            bad.append(ln); continue
        label, value = m.group(1), m.group(5).strip()
        if '"' in value or "“" in value or "”" in value:
            res["refused"].append({"detail": f"{label}: a quote mark - the description has no line of dialogue"}); continue
        if label == "OPENING":
            if opts:
                res["refused"].append({"detail": "an OPENING line after the options: one round per conversation"}); continue
            res["opening"].append(value); continue
        letter = m.group(2) or m.group(3) or m.group(4)
        if label.startswith("OPTION"):
            if letter in opts:
                res["refused"].append({"detail": f"OPTION {letter} twice"}); continue
            if letter != LETTERS[len(opts)]:
                res["refused"].append({"detail": f"options are lettered a, b, c, d in order; expected {LETTERS[len(opts)]}, got {letter}"}); continue
            opts[letter] = {"id": letter, "says": value, "reply": "", "end": ""}
        elif letter not in opts:
            res["refused"].append({"detail": f"{label} before OPTION {letter}"})
        elif label.startswith("REPLY"):
            opts[letter]["reply"] = value
        else:
            if value not in allowed:
                res["refused"].append({"detail": f"END {letter}: {value} - the endings you were given are: " + ", ".join(allowed)})
            opts[letter]["end"] = value
    if bad:
        res["refused"].append({"detail": "lines outside the shape (OPENING, OPTION x, REPLY x, END x)", "lines": bad[:5]})
    if not res["opening"]:
        res["refused"].append({"detail": "no OPENING line"})
    res["options"] = list(opts.values())
    for o in res["options"]:
        if not o["end"]:
            res["refused"].append({"detail": f"OPTION {o['id']} has no END line"})
    if sum(1 for o in res["options"] if o["end"] == "again") > 1:
        res["refused"].append({"detail": "more than one option ends with again"})
    for w in ways:
        if not any(o["end"] == f"way {w}" for o in res["options"]):
            res["refused"].append({"detail": f"no option ends with way {w}: the owner's ways start in this talk"})
    return res


def from_v1(text: str) -> str:
    """A recorded shape-1 description (CONVEYS / ANSWER n: ... -> target) as shape-2 lines, for a replay only: CONVEYS
    becomes OPENING; an answer becomes an option whose ending is its way, `again` for a loop, else `continue`."""
    out, k = [], 0
    for ln in (x.strip() for x in text.replace("\r\n", "\n").split("\n")):
        m = re.match(r"^CONVEYS:\s*(.+)$", ln)
        if m:
            out.append("OPENING: " + m.group(1).replace('"', "")); continue
        m = re.match(r"^ANSWER \d+:\s*(.+?)\s*->\s*(.+)$", ln)
        if m and k < len(LETTERS):
            way = re.search(r"\bway ([A-Z])\b", m.group(2), re.I)
            end = f"way {way.group(1).upper()}" if way else "again" if "loop" in m.group(2) else "continue"
            out += [f"OPTION {LETTERS[k]}: " + m.group(1).replace('"', ""), f"END {LETTERS[k]}: {end}"]
            k += 1
    return "\n".join(out)


def slots(scene: dict) -> list:
    """The labels the writer must fill, in order: the item list to make (AGENTS rule 0)."""
    out = ["OPENING"]
    for o in scene["options"]:
        out.append(f"OPTION {o['id']}")
        if o["reply"]:
            out.append(f"REPLY {o['id']}")
    return out


def writer_view(scene: dict, name: str) -> str:
    """THE CONVERSATION block of the write request: each line to write, with what it must say. No ending, no key."""
    things = "; ".join(scene["opening"])
    out = [f"OPENING ({name} gets across, in this order): {things}"]
    for o in scene["options"]:
        out.append(f"OPTION {o['id']} (the player says): {o['says']}")
        if o["reply"]:
            out.append(f"REPLY {o['id']} ({name} answers): {o['reply']}")
    return "\n".join(out)


def parse_written(text: str, scene: dict) -> dict:
    """{opening: str, options: {letter: {text, reply}}, refused: [...]} - the labels must be the description's, each
    once, in its order: missing, extra or out of order is a refusal that names the label."""
    want = slots(scene)
    res = {"opening": "", "options": {o["id"]: {"text": "", "reply": ""} for o in scene["options"]}, "refused": []}
    lines = [x.strip() for x in text.replace("\r\n", "\n").split("\n") if x.strip()]
    if lines and lines[0].startswith("REFUSED:"):
        res["refused"].append({"detail": lines[0]})
        return res
    got, bad = [], []
    for ln in lines:
        m = re.match(r"^(OPENING|OPTION [a-d]|REPLY [a-d]):\s*(.*)$", ln)
        if not m or not m.group(2).strip():
            bad.append(ln); continue
        label, value = m.group(1), m.group(2).strip()
        if value.startswith("REFUSED"):
            res["refused"].append({"detail": f"{label}: the writer refused this line"}); got.append(label); continue
        value = re.sub(r'^["“](.*)["”]$', r"\1", value).strip()
        if '"' in value:
            res["refused"].append({"detail": f"{label}: a quote mark inside the words"})
        got.append(label)
        if label == "OPENING":
            res["opening"] = value
        elif label in want:
            res["options"][label[-1]]["text" if label.startswith("OPTION") else "reply"] = value
    if bad:
        res["refused"].append({"detail": "lines that are not OPENING, OPTION x or REPLY x", "lines": bad[:5]})
    for label in want:
        if label not in got:
            res["refused"].append({"detail": f"{label} is missing: the description has it"})
    for label in dict.fromkeys(got):
        if label not in want:
            res["refused"].append({"detail": f"{label} is extra: the description has no such line"})
        elif got.count(label) > 1:
            res["refused"].append({"detail": f"{label} is written {got.count(label)} times"})
    if not res["refused"] and got != want:
        res["refused"].append({"detail": "the lines are out of order: " + ", ".join(got) + " - expected " + ", ".join(want)})
    return res


def lay_script(scene: dict, written: dict, speaker: str) -> str:
    """The conversation in the script of SCRIPT-FORMAT.md, laid by the harness: the opening is line 2, so `again` is
    `#goto 2#`; every other ending closes the talk (`#end#`) - which answer moves the quest on is the step's trigger
    and, at a split, the compiler's reading of the description's ways."""
    out = [f"SPEAKER: {speaker}", f'"{written["opening"]}"']
    for n, o in enumerate(scene["options"], 1):
        w = written["options"][o["id"]]
        out.append(f"{n} {w['text']}")
        if w["reply"]:
            out.append(f'"{w["reply"]}"')
        out.append("#goto 2#" if o["end"] == "again" else "#end#")
    return "\n".join(out) + "\n"
