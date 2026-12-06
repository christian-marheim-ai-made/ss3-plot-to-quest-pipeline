"""Our own prompt frame (slice Q0, KICKOFF M52/M53): the priors as labelled blocks, then the ask, nothing else - no
"STAGED STORY BUILD" preamble, no "a prose writer will follow it line by line". The text is what the model reads;
the sealed request folder and the flat trace keep it verbatim.

    from compile_ask import compile_ask;  compile_ask(request, gen) -> str
    request = {"stage": <title, for the log only>, "ask": <the ask body>, "prior": [{"label", "text"}, ...]}
"""

RULE = "----------------------------------------------------------------"


def compile_ask(request: dict, gen: dict | None = None) -> str:
    blocks = []
    for p in request.get("prior") or []:
        label = str(p.get("label") or "").strip()
        text = str(p.get("text") or "").strip()
        if not text:
            continue
        blocks.append(f"{label}\n{RULE}\n{text}" if label else text)
    ask = str(request.get("ask") or "").strip()
    out = "\n\n".join(blocks + [f"THE TASK\n{RULE}\n{ask}"])
    sfx = str((gen or {}).get("prompt_suffix") or "").strip()
    return out + ("\n\n" + sfx if sfx else "")
