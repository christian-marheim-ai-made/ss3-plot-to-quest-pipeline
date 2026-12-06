"""The five thinking steps' block shapes, written once (bootstrap sections 4 and 5a).

The parser (`parse_blocks.py`), the ask check (`check_asks.py`) and the scorer (`score_run.py`) all read the labels
from here, so an ask can never name a label the parser does not expect. Plain data, no logic.
"""

STEPS = ("B1", "B2", "B3", "B4", "B5")

# The header line of each block, exactly as an ask shows it (two spaces after the step name).
HEADERS = {
    "B1": "B1  WHAT HAPPENS",
    "B2": "B2  MECHANICS",
    "B3": "B3  WHERE",
    "B4": "B4  STRUCTURE",
    "B5": "B5  PLOT TEXTS",
}

# What each step is called in a Story Loom stage name (shown to the model as "stage: ...").
TITLES = {
    "B1": "B1 what happens",
    "B2": "B2 mechanics",
    "B3": "B3 where",
    "B4": "B4 structure",
    "B5": "B5 plot texts",
}

# Labels inside each block, exactly as an ask must show them and the parser reads them.
LABELS = {
    "B1": ("BEATS:", "FAILS:", "OUTCOMES:"),
    "B2": ("STEP 1", "ENDS WHEN:", "WHO OR WHAT:", "HOW MANY:", "ALSO HAPPENS:"),
    "B3": ("PLACES:",),
    "B4": ("OFFER:", "ORDER:", "BRANCH:", "FAIL:", "RETRY:", "DONE:"),
    "B5": ("PART 1",),
}

# The fixed words inside a field that the parser splits on; an ask must show them as written here.
CONNECTIVES = {
    "B1": (" | ", "beats:"),
    "B2": (" | ",),
    "B3": (" | ", "steps:"),
    "B4": (" | ", "during step", "because", "returns to step", "after step", " > "),
    "B5": (),
}

B2_FIELDS = ("ENDS WHEN", "WHO OR WHAT", "HOW MANY", "ALSO HAPPENS")
B4_ONCE = ("OFFER", "ORDER", "RETRY")              # exactly once each
B4_MANY = ("FAIL", "DONE")                         # one or more (DONE: one per way to finish)
B4_OPTIONAL = ("BRANCH",)                          # none, or one per way to finish (two or more)

# Branching outcomes (owner 2026-11-18: "yes, add branching outcomes to the MVP"). A quest with a choice between
# ways to finish lists them under OUTCOMES in B1 and as BRANCH lines in B4, lettered A, B, C .. in order.
OUTCOME_LETTERS = "ABCDEFGH"

NOTHING = "nothing"     # the ALSO HAPPENS value when nothing happens
ONE = "one"             # the HOW MANY word allowed besides digits

# Every upper-case word a block's labels use: allowed as capitals anywhere (criterion 3), forbidden as a label
# inside a plot text (criterion 5).
LABEL_WORDS = sorted({w for h in HEADERS.values() for w in h.split()}
                     | {w.rstrip(":") for ls in LABELS.values() for l in ls for w in l.split() if not w.isdigit()})

# Criterion 5: no word of the machinery list in a plot text (bootstrap 5a).
MACHINERY = ("quest", "objective", "step", "stage", "spawn", "trigger", "reward", "level", "counter",
             "respawn", "xp")

WHO_OR_WHAT_MAX_WORDS = 8
