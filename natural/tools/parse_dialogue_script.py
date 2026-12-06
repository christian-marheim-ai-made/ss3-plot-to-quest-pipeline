"""The owner's dialogue script (natural/inputs/dialogues/*.dialogue.md) -> dialogue_script_v1: an opening, the player's
options, one path per option, each path a list of beats and an ending (owner 2026-11-22: "add a layer of vertical
branches"; his example rok-farewell.owner.txt). Pure; every line is read or refused, never skipped.

    python -X utf8 -I natural/tools/parse_dialogue_script.py <file.dialogue.md>   -> the parse as JSON (exit 1 on a refusal)
    python -X utf8 -I natural/tools/parse_dialogue_script.py --selftest

The format (the owner's, with the speaker named on every quoted line of a path, as his first two lines already do):
    1 <Speaker> - "<line>"                         the opening
    2 Player - Has N options:                      then  2a "<text>"[.] [(lose N <item>)]
    Path A                                         the path of option a
    <Speaker> - "<text>" [#<direction>#] ["<text>"] a spoken line; Player is the hero, any other speaker the NPC
    * <action> *                                   something seen
    #<direction>#                                  a stage direction: "wait N sec", "do <x>", or plain words
    -N <item> | +N <item> [(<note>)]               items leave or come into the hero's bags
    END: continue | quest ends - <name> | talk ends
"""
import json
import re
import sys
from pathlib import Path

HEAD = re.compile(r"^([A-Z]+):\s*(.*)$")
OPENING = re.compile(r'^(\d+)\s+(.+?)\s*-\s*(".*)$')
CHOICES = re.compile(r"^(\d+)\s+Player\s*-\s*Has\s+(\d+)\s+options:\s*$", re.I)
OPTION = re.compile(r'^(\d+)([a-z])\s+"(.*?)"\.?\s*(?:\((lose|give|get|gain)\s+(\d+)\s+(.+?)\))?\s*$', re.I)
PATH = re.compile(r"^Path\s+([A-Z])\s*$")
END = re.compile(r"^END:\s*(continue|quest ends\s*-\s*(.+)|talk ends)\s*$", re.I)
ACTION = re.compile(r"^\*\s*(.+?)\s*\*$")
DIRECTION = re.compile(r"^#\s*(.+?)\s*#$")
ITEM = re.compile(r"^([+-])(\d+)\s+(.+?)(?:\s*\((.*)\))?\s*$")
SPOKEN = re.compile(r"^([A-Za-z][\w ']*?)\s*-\s*(.+)$")
SEGMENT = re.compile(r'"([^"]*)"|#([^#]*)#')


def direction_beats(text: str) -> list:
    """'wait 3 sec do ... 3 sec wait' -> pause 3, action '...', pause 3; any other direction is one action beat."""
    parts = re.split(r"(\d+\s*sec(?:\s*wait)?|wait\s+\d+\s*sec|\bdo\b)", text)
    beats, doing = [], False
    for p in (x.strip() for x in parts if x and x.strip()):
        secs = re.search(r"(\d+)\s*sec", p)
        if secs:
            beats.append({"who": "pause", "secs": int(secs.group(1))})
            doing = False
        elif p.lower() == "do":
            doing = True
        elif p.lower() != "wait":
            beats.append({"who": "action", "text": p})
            doing = False
    return beats or [{"who": "action", "text": text}]


def spoken(speaker: str, rest: str) -> list:
    who = "hero" if speaker.strip().lower() == "player" else "npc"
    out = []
    for q, d in SEGMENT.findall(rest):
        out += direction_beats(d) if d else [{"who": who, "text": q}]
    return out


def parse(text: str) -> dict:
    head, body, refused = {}, [], []
    lines = text.splitlines()
    sep = next((i for i, ln in enumerate(lines) if ln.strip() == "---"), None)
    for ln in lines[:sep] if sep is not None else []:
        m = HEAD.match(ln)
        if m:
            head[m.group(1).lower()] = m.group(2).strip()
    body = lines[sep + 1:] if sep is not None else lines
    out = {"format": "dialogue_script_v1", "title": head.get("title", ""), "npc": head.get("npc", "the NPC"),
           "plot": head.get("plot", ""), "role": (head.get("role", "step").split() or ["step"])[0].lower(),
           "opening": [], "options": [], "paths": {}, "then": [], "then_end": None, "refused": refused}
    path, then_mode = None, False
    for n, raw in enumerate(body, (sep or -1) + 2):
        ln = raw.strip()
        if not ln:
            continue
        # THEN: the steps that follow a path's "continue" (owner 2026-11-22: "suggest the steps after i say 'I can help
        # you'") - his quest-file PART lines, each with its mechanics in the pipeline's script form
        if re.match(r"^THEN\b", ln):
            then_mode = True
            continue
        if then_mode:
            m = re.match(r"^PART\s+(\d+):\s*(.+)$", ln)
            if m:
                out["then"].append({"part": int(m.group(1)), "plot": m.group(2).strip(), "status": None, "trigger": None, "scene": None})
                continue
            m = re.match(r'^#status\s+"(.+)"#$', ln)
            if m and out["then"]:
                out["then"][-1]["status"] = m.group(1)
                continue
            m = re.match(r"^#trigger\s+(\w+)\{([^}]*)\}\s*(?:x(\d+))?\s*#$", ln)
            if m and out["then"]:
                args = dict(kv.split(":", 1) for kv in (x.strip() for x in m.group(2).split(",")) if ":" in kv)
                out["then"][-1]["trigger"] = {"kind": m.group(1), "args": {k.strip(): v.strip() for k, v in args.items()},
                                              "count": int(m.group(3) or 1)}
                continue
            # a shout during the step, on a condition the step does not end on (owner 2026-11-22: "when his units
            # start going under half health he should tell them to pull back and take defensive formation")
            m = re.match(r'^#shout\s+(.+?)\s+when\s+(.+?):\s*"(.+)"\s*#$', ln)
            if m and out["then"]:
                out["then"][-1].setdefault("shouts", []).append({"who": m.group(1), "when": m.group(2), "line": m.group(3)})
                continue
            m = re.match(r"^SCENE:\s*([\w-]+)\s*$", ln)
            if m and out["then"]:
                out["then"][-1]["scene"] = m.group(1)
                continue
            m = END.match(ln)
            if m:
                kind = m.group(1).lower()
                out["then_end"] = {"kind": "quest ends", "name": m.group(2).strip()} if kind.startswith("quest ends") else {"kind": kind}
                continue
            refused.append({"line": n, "text": ln, "detail": "in THEN: not PART n:, #status \"…\"#, #trigger Kind{k: v} [xN]#, SCENE: <name> or END:"})
            continue
        if path is None:
            m = CHOICES.match(ln)
            if m:
                out["choices_said"] = int(m.group(2))
                continue
            m = OPTION.match(ln)
            if m:
                eff = {"verb": m.group(4).lower(), "count": int(m.group(5)), "item": m.group(6)} if m.group(4) else None
                out["options"].append({"letter": m.group(2).upper(), "text": m.group(3), "note": ln.split('"')[-1].strip(" .").strip("()") or None,
                                       "effect": eff})
                continue
            m = OPENING.match(ln)
            if m:
                out["opening"] += spoken(m.group(2), m.group(3))
                continue
        m = PATH.match(ln)
        if m:
            path = m.group(1)
            out["paths"][path] = {"beats": [], "end": None}
            continue
        if path is None:
            refused.append({"line": n, "text": ln, "detail": "outside a path, and not the opening or an option"})
            continue
        p = out["paths"][path]
        m = END.match(ln)
        if m:
            kind = m.group(1).lower()
            p["end"] = ({"kind": "continue"} if kind == "continue" else {"kind": "talk ends"} if kind == "talk ends"
                        else {"kind": "quest ends", "name": m.group(2).strip()})
            continue
        m = ACTION.match(ln)
        if m:
            p["beats"].append({"who": "action", "text": m.group(1)})
            continue
        m = DIRECTION.match(ln)
        if m:
            p["beats"] += direction_beats(m.group(1))
            continue
        # reputation: "+1 regard with the knight", "+1 standing with the humans" (owner 2026-11-22: "you get reputation
        # reward with him, his subfaction and his faction")
        m = re.match(r"^([+-])(\d+)\s+(regard|standing)\s+with\s+(.+?)\s*$", ln, re.I)
        if m:
            p["beats"].append({"who": "rep", "sign": m.group(1), "count": int(m.group(2)), "kind": m.group(3).lower(),
                               "with": m.group(4)})
            continue
        m = ITEM.match(ln)
        if m:
            p["beats"].append({"who": "item", "sign": m.group(1), "count": int(m.group(2)), "item": m.group(3).strip(),
                               "note": m.group(4)})
            continue
        m = SPOKEN.match(ln)
        if m and '"' in m.group(2):
            p["beats"] += spoken(m.group(1), m.group(2))
            continue
        refused.append({"line": n, "text": ln, "detail": "no shape of the format matches (a quoted line needs its speaker: 'Player - \"...\"')"})
    for st in out["then"]:
        if not st["status"] or not st["trigger"]:
            refused.append({"line": None, "text": f"PART {st['part']}", "detail": "a THEN step needs its #status# and its #trigger#"})
    if out["then"] and not out["then"][-1]["scene"] and not out["then_end"]:
        refused.append({"line": None, "text": "THEN", "detail": "the last step has no SCENE to end in and no END: line"})
    for letter, p in out["paths"].items():
        if not p["end"]:
            refused.append({"line": None, "text": f"Path {letter}", "detail": "no END: line (continue | quest ends - <name> | talk ends)"})
    letters = {o["letter"] for o in out["options"]}
    for letter in sorted(letters ^ set(out["paths"])):
        refused.append({"line": None, "text": letter, "detail": "an option without a path, or a path without an option"})
    if out.get("choices_said") and out["choices_said"] != len(out["options"]):
        refused.append({"line": None, "text": "options", "detail": f"says {out['choices_said']} options, has {len(out['options'])}"})
    if not out["opening"]:
        refused.append({"line": None, "text": "opening", "detail": "no opening line"})
    return out


SELFTEST = '''TITLE: t
NPC: Rok
---
1 Ogre - "Hello"
2 Player - Has 2 options:
2a "Help me".
2b "Take this" (lose 5 cooked meat)

Path A
Player - "I need you."
Ogre - "Big wizards?" #wait 3 sec do ... 3 sec wait# "Big loot?"
END: continue

Path B
-5 cooked meat
#ogre starts eating immediately#
* Rok nods *
+1 portal scroll (leads to Rok)
END: quest ends - the farewell
'''


def selftest() -> int:
    d = parse(SELFTEST)
    a, b = d["paths"]["A"], d["paths"]["B"]
    rows = [("no refusals", d["refused"] == []),
            ("the opening is the NPC's line", d["opening"] == [{"who": "npc", "text": "Hello"}]),
            ("an option's loss is read", d["options"][1]["effect"] == {"verb": "lose", "count": 5, "item": "cooked meat"}),
            ("a direction inside a line becomes pause, action, pause",
             [x["who"] for x in a["beats"]] == ["hero", "npc", "pause", "action", "pause", "npc"] and a["beats"][2]["secs"] == 3),
            ("items, actions and the ending of path B", [x["who"] for x in b["beats"]] == ["item", "action", "action", "item"]
             and b["end"] == {"kind": "quest ends", "name": "the farewell"}),
            ("sabotage: a quoted line without its speaker is refused",
             any("needs its speaker" in r["detail"] for r in parse(SELFTEST.replace('Player - "I need you."', '"I need you."'))["refused"])),
            ("sabotage: a path without END is refused", any("no END" in r["detail"] for r in parse(SELFTEST.replace("END: continue\n", ""))["refused"]))]
    then = parse(SELFTEST + 'THEN\nPART 1: The player leads them to the camp.\n#status "Lead them to the camp."#\n'
                 '#trigger Arrived{at: orc_camp}#\nPART 2: They kill the chiefs.\n#status "Kill the chiefs."#\n'
                 '#trigger Killed{role: orc_chief} x2#\nSCENE: after\n')
    rows += [("THEN: two steps, the count and the scene read", then["refused"] == [] and len(then["then"]) == 2
              and then["then"][1]["trigger"] == {"kind": "Killed", "args": {"role": "orc_chief"}, "count": 2}
              and then["then"][1]["scene"] == "after"),
             ("sabotage: a THEN step without its trigger is refused",
              any("needs its #status# and its #trigger#" in r["detail"] for r in
                  parse(SELFTEST + 'THEN\nPART 1: x.\n#status "Go."#\nEND: quest ends - done\n')["refused"]))]
    for name, ok in rows:
        print(("ok   " if ok else "FAIL ") + name)
    return 0 if all(ok for _, ok in rows) else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--selftest"]:
        sys.exit(selftest())
    res = parse(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(1 if res["refused"] else 0)
