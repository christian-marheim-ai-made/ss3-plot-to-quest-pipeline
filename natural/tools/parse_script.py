"""The script parser (natural/asks/script-v1/SCRIPT-FORMAT.md): a normaliser that fixes the SHAPE of a macro line
(spacing, a missing closing '#', several macros on one line, a bare number before its unit, the macro NAME's case)
and never its meaning, then a strict line-by-line parser that refuses the first line that is none of the kinds and
names it. M43: a flag, never a repair; M49 section 5.

    python -X utf8 -I natural/tools/parse_script.py <file.txt> [--keys k1,k2,...]   -> JSON on stdout, exit 1 on a refusal
    from parse_script import normalise, parse
"""
import json
import re
import sys

MACROS = {
    # name: (argument regex, maps to, state)
    "status":    (r'"([^"]+)"$', "stage.objective", "engine"),
    "direction": (r"(marker|guide)\s+([a-z0-9_]+)$", "Show{marker} | StartGuide{path,to}", "engine"),
    "trigger":   (r"([A-Z][A-Za-z]+)\{(.*)\}$", "stage.on[].when", "engine"),
    "give":      (r"([a-z0-9_]+)\s+x(\d+)$", "Issue{item}", "engine"),
    "take":      (r"([a-z0-9_]+)\s+x(\d+)$", "Consume{item,count}", "engine"),
    "standing":  (r"([a-z0-9_]+)\s+(rises|falls)$", "IncreaseStanding|DecreaseStanding", "engine"),
    "regard":    (r"([a-z0-9_]+)\s+(rises|falls)$", "IncreaseRegard|DecreaseRegard", "engine"),
    "goto":      (r"(\d+)$", "goto_node", "engine"),
    "end":       (r"$", "{end: true}", "engine"),
    "break":     (r"(\d+(?:\.\d+)?)s$", "-", "flag:V2C-14"),   # 'a pause of n seconds' - a decimal too (S1-02 '#break 0.5s#')
    "bark":      (r'([a-z0-9_]+)\s+"([^"]+)"\s+at\s+(\d+)m$', "-", "flag:G11"),
    "move":      (r"([a-z0-9_]+)\s+to\s+([a-z0-9_]+)$", "-", "flag:V2"),
    "free":      (r"\s*(.+)$", "-", "flag:V2C-14"),
}
OPTION_MAX, OPTION_CHARS, LINE_CHARS = 4, 48, 640


def normalise(text: str) -> list:
    """Lines after the shape fixes; each item (line_no, original, normalised). Only '#...#' lines change."""
    out = []
    for n, raw in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        line = raw.rstrip()
        if not line.lstrip().startswith("#"):
            out.append((n, raw, line))
            continue
        body = line.strip()
        comment = ""
        if "//" in body:
            body, comment = body.split("//", 1)
            body = body.rstrip()
            comment = " // " + comment.strip()
        if not body.endswith("#"):
            body += "#"
        parts = [p for p in re.split(r"#\s*", body) if p.strip()]
        for i, p in enumerate(parts):
            p = re.sub(r"\s+", " ", p.strip())
            p = re.sub(r"^(\w+)\s+(\d+(?:\.\d+)?)\s+([a-z])$", r"\1 \2\3", p)    # break 3 s -> break 3s (0.5 s too)
            p = re.sub(r"^(\w+?)(\d+(?:\.\d+)?[a-z])$", r"\1 \2", p)           # break3s -> break 3s (break0.5s too)
            p = re.sub(r"^(give|take)\s+([a-z0-9_]+)\s+(\d+)$", r"\1 \2 x\3", p)  # give key 1 -> give key x1 (S1-01)
            m_st = re.match(r"^status\s+([^\"].*)$", p)
            if m_st:
                p = f'status "{m_st.group(1).strip()}"'                        # an unquoted status is quoted (S1-01)
            name, _, rest = p.partition(" ")
            if name.lower() == "free:" or p.lower().startswith("free:"):
                p = "free:" + p[5:]
            else:
                p = name.lower() + (" " + rest if rest else "")
            out.append((n, raw if i == 0 else f"(from line {n})", f"#{p}#" + (comment if i == len(parts) - 1 else "")))
    return out


def parse(text: str, keys=None) -> dict:
    """{speaker, nodes:[{line_no, lines:[], cursive:[], macros:[], options:[{n, text, then:[...]}]}], macros_before,
    refused:[{line, detail}], flags:[...]}. The first refusal stops the parse (the agent fixes the ask or the owner the text)."""
    known = set(keys or [])
    res = {"speaker": None, "nodes": [], "pre": [], "refused": [], "flags": []}
    node, opt = None, None
    closed = {"opt": False}  # the current option ended with #goto#/#end#
    first_line = {}  # line_no -> node index, for #goto n#

    def refuse(n, detail):
        res["refused"].append({"line": n, "detail": detail})

    def macro(n, body, into):
        m = re.match(r"^#([a-z]+:?)(?:\s(.*))?#(?:\s*//.*)?$", body)
        if not m:
            mk = re.match(r"^#([a-z0-9_]+)#", body)
            if mk and (not known or mk.group(1) in known):
                return refuse(n, f"#{mk.group(1)}#: a key is not a macro - a speaker change is SPEAKER: {mk.group(1)}; moving someone is #move {mk.group(1)} to <place>#")
            if mk:   # a name the list does not have and no key either (S1-02: #grom_hands_over_reward#, #bark_5m#)
                return refuse(n, f"unknown macro #{mk.group(1)}# - the list is " + ", ".join(sorted(MACROS)))
            return refuse(n, "a macro is #name args#")
        name, args = m.group(1), (m.group(2) or "")
        if name == "free:":
            into.append({"macro": "free", "args": args.strip(), "line": n}); res["flags"].append((n, "free action (V2C-14)")); return True
        spec = MACROS.get(name)
        if not spec:
            if name in known:
                return refuse(n, f"#{name}#: a key is not a macro - a speaker change is SPEAKER: {name}; moving someone is #move {name} to <place>#")
            return refuse(n, f"unknown macro #{name}# - the list is " + ", ".join(sorted(MACROS)))
        am = re.match(spec[0], args)
        if not am:
            return refuse(n, f"#{name}# takes: {spec[0]}")
        if known and name in ("direction", "give", "take", "regard", "bark", "move"):
            key = am.group(2) if name == "direction" else am.group(1)
            if key not in known:
                return refuse(n, f"#{name}#: {key} is not a key you were given")
        into.append({"macro": name, "args": list(am.groups()), "line": n})
        if spec[2].startswith("flag"):
            res["flags"].append((n, spec[2]))
        if name in ("goto", "end"):
            closed["opt"] = True
        return True

    for n, raw, line in normalise(text):
        s = line.strip()
        if not s or s.startswith("//"):
            continue
        if s.startswith("SPEAKER:"):
            key = s[len("SPEAKER:"):].strip()
            if known and key not in known:
                refuse(n, f"SPEAKER: {key} is not a key you were given"); break
            if res["speaker"] != key or node is None or node["options"] or node["lines"][:1] != node["lines"] or not any(m.get("macro") == "bark" for m in node["macros"]):
                node, opt = None, None  # a new speaker starts a new node; a bark of the same key keeps its node
            res["speaker"] = key
            continue
        if s.startswith("#"):
            if re.match(r"^#bark\s", s):
                # a bark is the speaker's words at a distance: it opens a node with those words as its line (flagged G11)
                bm = re.match(r'^#bark\s+([a-z0-9_]+)\s+"([^"]+)"\s+at\s+(\d+)m#', s)
                if not bm:
                    refuse(n, '#bark# takes: <key> "text" at <n>m'); break
                if res["speaker"] is None:
                    res["speaker"] = bm.group(1)
                node = {"line_no": n, "lines": [bm.group(2)], "cursive": [], "macros": [{"macro": "bark", "args": list(bm.groups()), "line": n}], "options": []}
                res["nodes"].append(node); opt = None; closed["opt"] = False
                first_line[n] = len(res["nodes"]) - 1
                res["flags"].append((n, "flag:G11"))
                continue
            target = opt["then"] if (opt and not closed["opt"]) else (node["macros"] if node else res["pre"])
            if not macro(n, s, target):
                break
            continue
        if s.startswith("**") or s.startswith("# "):
            refuse(n, "markdown (bold or heading) is not a line kind"); break
        if s.startswith("*") and s.endswith("*") and len(s) > 2:
            if res["speaker"] is None:
                refuse(n, "a cursive line before any SPEAKER:"); break
            if node is None or opt is not None:
                node = {"line_no": n, "lines": [], "cursive": [], "macros": [], "options": []}; res["nodes"].append(node); opt = None; closed["opt"] = False
                first_line[n] = len(res["nodes"]) - 1
            node["cursive"].append(s[1:-1].strip())
            continue
        if s.startswith('"'):
            m = re.match(r'^"(.*)"(?:\s*//.*)?$', s)
            if not m:
                refuse(n, 'a spoken line is "text" on one line'); break
            txt = m.group(1)
            if res["speaker"] is None:
                refuse(n, "a spoken line before any SPEAKER:"); break
            if re.search(r"\d", txt):
                refuse(n, "a number inside a spoken line (the NUMBERS rule)"); break
            if len(txt) > LINE_CHARS:
                refuse(n, f"a spoken line over {LINE_CHARS} characters"); break
            if opt is not None and not closed["opt"]:
                opt["then"].append({"say": txt, "line": n})
                continue
            if opt is not None and closed["opt"]:
                node = None  # the options are done: this line starts the next node
            if node is None:
                node = {"line_no": n, "lines": [], "cursive": [], "macros": [], "options": []}; res["nodes"].append(node)
                first_line[n] = len(res["nodes"]) - 1
                opt = None; closed["opt"] = False
            node["lines"].append(txt)
            continue
        m = re.match(r"^(\d+)\s+(.+?)(?:\s*//.*)?$", s)
        if m:
            if node is None:
                refuse(n, "an option before any spoken line"); break
            k, txt = int(m.group(1)), m.group(2).strip()
            if k != len(node["options"]) + 1:
                refuse(n, f"options are numbered from 1 in order; expected {len(node['options']) + 1}"); break
            if k > OPTION_MAX:
                refuse(n, f"a fifth option: the catalogue allows {OPTION_MAX} per node (Q06) - split the node"); break
            if len(txt) > OPTION_CHARS:
                refuse(n, f"an option over {OPTION_CHARS} characters"); break
            if re.search(r"[^\x00-\x7f]", txt):
                res["flags"].append((n, "non-ASCII in an option (for the owner)"))
            opt = {"n": k, "text": txt, "then": [], "line": n}
            node["options"].append(opt); closed["opt"] = False
            continue
        if re.search(r"[^\x00-\x7f]", s) and not s.startswith('"'):
            refuse(n, "non-ASCII outside a spoken line or an option"); break
        refuse(n, "not a line kind: SPEAKER:, *cursive*, \"line\", #macro#, '1 text', // comment")
        break
    # #goto n# targets must start a node
    for nd in res["nodes"]:
        for o in nd["options"]:
            for t in o["then"]:
                if t.get("macro") == "goto" and int(t["args"][0]) not in first_line:
                    refuse(t["line"], f"#goto {t['args'][0]}#: line {t['args'][0]} does not start a node")
    return res


def main(argv) -> int:
    if not argv:
        print(__doc__); return 2
    keys = []
    if "--keys" in argv:
        keys = argv[argv.index("--keys") + 1].split(",")
    text = open(argv[0], encoding="utf-8").read()
    res = parse(text, keys)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if res["refused"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
