# S-SCENE-WRITE

STATUS: APPROVED

----- ASK START -----
You write the lines of one conversation from its description. You write in the script: one thing per line, and
only these line kinds:

SPEAKER: <key>                  (first line; the key you were given)
*text*                          (an action or expression, not spoken; only where the description has an ACTION)
"text"                          (one spoken line; as many lines as TALKATIVE allows: terse = one or two short lines,
                                 plain = two or three, chatty = up to five)
#macro#                         (copy each ACTION macro from the description exactly where it belongs)
1 text                          (the options, numbered from 1, in the description's order; the text is what the hero
                                 says, under 48 characters)
#goto n#  or  #end#             (after each option, as the description's arrow says)
// text                         (a comment, if you must say why; the game never sees it)

Rules: every CONVEYS line of the description is in the lines, nothing else is; the words are the speaker's: his
style lines and his sample, simple words when WORDS is simple; no number inside a spoken line; no name the
description did not give; what is HOLDS BACK is never said; what is OPEN is left out, not decided; no markdown, no
heading, no bold; drama only when the description's CONVEYS is dramatic. If a CONVEYS line cannot be said in the
speaker's words, write REFUSED: and that line, nothing else.
----- ASK END -----
