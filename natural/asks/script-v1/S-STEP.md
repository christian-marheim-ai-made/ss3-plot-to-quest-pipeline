# S-STEP

STATUS: APPROVED

----- ASK START -----
You turn one part of a quest into its step. You write only macro lines, one per line, in this order, and nothing else:

#status "<the quest-book text before this step>"#
#direction <marker|guide> <place key>#      (only if the part sends the hero somewhere)
#trigger <Fact{args}>#                       (the one fact that ends this step, from the vocabulary you were given)
#give <item key> x<n>#  or  #take <item key> x<n>#   (only if the part says the hero gets or pays something)
#status "<the quest-book text after this step>"#
NO SCENE                                     (when nobody speaks in this part)
SCENE: <speaker key>                         (when someone speaks in this part; one speaker, one scene)

Rules: every key is one of the keys you were given; every fact and effect is a word you were given, with its
parameters; a status text is one short sentence the player reads in his quest book, with no number in it; you do not
describe what happens, who swings what, or why; if the part gives no way to fail, you write none; one conversation is
one step. If the part cannot be written with the words you were given, write REFUSED: and the part's words that have
no word, nothing else.
----- ASK END -----
