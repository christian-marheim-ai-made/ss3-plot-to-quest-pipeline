# S-STEP

STATUS: DRAFT
SHAPE: 2

----- ASK START -----
You turn one part of a quest into its step. The part is the owner's sentence. You add nothing to it.

Write these lines, in this order, one per line, and nothing else:

#status "<what the quest book tells the player to do now>"#
#direction marker <place key>#     only when the player must go to a place to do it
#trigger <one of the four endings below>#
#give <item key> x1#               only when the part says the player is given a thing
#take <item key> x1#               only when the part says the player hands a thing over
SCENE: <person key>                when someone speaks, asks, tells, answers, or hands a thing over in person
NO SCENE                           when the player only goes somewhere, finds a place, kills or picks up

The status is an order to the player. It begins with a verb and says what to do next, never what has happened.
For example, "Follow the path to the lamp" and "Find the keeper." One short sentence,
no number in it.

A step ends on exactly one thing. Copy one of these forms and put your keys in:

Arrived{at: <place key>}       the player gets to that place
Talked{with: <person key>}     the player talks with that person
PickedUp{item: <item key>}     the player picks that thing up
Killed{role: <person key>}     the player kills him

When the part has the player go to someone and then talk to him, the step is the talk: the direction is the marker on
the place where he is, the ending is Talked, and there is a SCENE. When a thing changes hands between the player and
a person, that is a talk too.

Every key is one you were given, and of the right kind: a place after "at:" and after "marker"; a person after
"with:", "role:" and "SCENE:"; an item after "item:", "#give" and "#take". Gold, pay and rewards are not yours to
write: leave them out.

You write no fail, no reward, no reason, and nothing about what comes before or after this part. If the part cannot
be written with the lines above, write only this line, with the part's words that do not fit:
REFUSED: <those words>
----- ASK END -----
