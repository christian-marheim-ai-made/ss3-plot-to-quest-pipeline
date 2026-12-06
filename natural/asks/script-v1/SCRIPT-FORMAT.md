# Quest script format

## 1. One line per thing — the line kinds

| line | means | the game's format (`FORMATS-v0`, the poc dialogue shape) | if the game cannot carry it |
|---|---|---|---|
| `SPEAKER: <key>` | who speaks from here on (`keeper` is a speaker key. The player supplies answers) | the conversation's speaker | — |
| `*text*` | cursive: an action or an expression, not spoken | no field | V2C-14: kept in the catalogue as a flagged line |
| `"text"` | one spoken line by the current speaker | the node's `line`, or `say` after an option | a line over 640 characters is refused (Q06) |
| `#macro args#` | an executable action — the closed list in §2 | an effect, a fact, a stage field | an unknown macro is refused; `#free: text#` is allowed and flagged (V2C-14) |
| `1 text` … `4 text` | a dialogue option: the number, a space, the literal option text | `choices[].text` (1..4 per node, 48 characters each — Q06) | a fifth option is refused: split the node |
| `// text` | a comment to the end of the line; the compiler drops it, the file keeps it | — | — |
| blank | nothing | — | — |

Rules: an option's consequences are the lines after it until the next option, `#end#` or `#goto n#`; a `"line"`
inside an option is its `say`; a node is a spoken block followed by its options; a step is everything between two
`#status#` lines. Numbers never appear inside a `"line"` (the NUMBERS rule); a `#…#` carries them.

## 2. The macros — closed; each maps to a word the engine has or to a flag

| macro | means | maps to | state |
|---|---|---|---|
| `#status "text"#` | the quest-book status from here | the stage's `objective` (AMEND-1: `q.<quest>.<stage>.objective`) | engine ✓ |
| `#direction marker <place key>#` · `#direction guide <place key>#` | where to go, shown on the map or walked by a guide | `Show{marker}` · `StartGuide{path, to}` | engine ✓ |
| `#trigger <Fact{args}>#` | what ends this step, the edition's word: `Arrived{at: <key>}`, `Talked{with: <key>}`, `PickedUp{item: <key>}`, `Killed{role: <key>}`, `DialogueChoice{...}` | the stage's `on[].when` | engine ✓ (`quest-words.md`) |
| `#give <item key> x<n>#` | the hero is given an item | `Issue{item}` (+ the count where the word has one) | engine ✓ (the key must be in `catalogue-map.tsv`) |
| `#take <item key> x<n>#` | a cost at this point | `Consume{item, count}` | engine ✓ |
| `#standing <faction> rises#` / `falls` · `#regard <persona key> rises#` / `falls` | the consequence of a way | `IncreaseStanding` … `DecreaseRegard` | engine ✓ (M42: regard only for a named person) |
| `#goto <n>#` | after an option: continue at the node whose first spoken line is line n of this script | `goto_node` | engine ✓; back to the same node = the loop (V2C-13: the taken option is not consumed yet) |
| `#end#` | the conversation ends here | `{end: true}` | engine ✓ |
| `#break <n>s#` | a pause of n seconds | — | V2C-14 flag |
| `#bark <key> "text" at <n>m#` | an NPC barks a line at a distance | — | GAPS G11 flag |
| `#move <key> to <place key>#` | a non-player participant moves | — | V2 flag |
| `#free: text#` | any other action, in words | — | V2C-14 flag; the compiler keeps the text |

## 3. Checking a script

Use `natural/tools/parse_script.py` to validate the supported lines and macros.
