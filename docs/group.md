# The group room

A room where the owner writes with several assistants at once (hub/parts/group). It has a page of its own in the web app and its own
book of lines. The one main conversation stays as it is: nothing said in the room is stored there, and no session of it is used up.
Diablo and Milim can look up what was said there with the tool `group_read` when he asks.

## Who is in it

Two to six assistants. It starts with Diablo and Milim, who bring what they always have: their memory, their tools and their limits.
He adds others with a name of one word and what they are good at. Those only read the room and answer. They have no tools, no memory of
him and see nothing else of the hub. They run on the model under "Assistants you add" in the settings.

An agent that brings a body of its own, such as Hermes, is not in the room yet. That needs the seam of docs/plans/agent-body.md, of
which nothing is built.

## Who answers

- A name that opens the line, or an @ and a name anywhere in it. "Everyone" is all of them.
- With no name the best placed one does. Jev picks by what each is good at. When he is away the kind of line decides, then who
  answered last.
- An assistant may ask another one there by writing @ and the name.

It always ends. One line of his sets off eight replies at most, and two at most from any one of them (`REPLIES` and `EACH` in
hub/parts/group/turns.py). Nobody answers himself. A new line of his goes before what they still wanted from each other, and Stop ends
everything.

## Rights

- Diablo and Milim answer from a fork of their own session in the main conversation, with a guard of their own for the turn.
- A turn another assistant set off may only look things up (`lockguard.RELAYED`): the tools that are open on a locked desktop, and of
  those the ones that change nothing. It asks him nothing and takes no card away. The tools with which Diablo and Milim talk to each other are off
  there. So nobody gets something done by asking another.
- What one of them read from outside, such as a mail or a web page, counts for every turn in the room for an hour, since the others read what it
  wrote (hub/outside.py). The line of his a turn answers is what it may do then, and the rest asks.
- A card is the assistant's who asked. A yes counts for that assistant in that room alone, never for another one and never in the
  main conversation, and the other way round (`questions.counts_for`). That holds for the cards of the gate and of his connections. A card there offers no
  Always, since that is for all of them everywhere. One he gave before holds in the room as it does anywhere.
- Some yeses are kept elsewhere and do not know who asked: to a mail, an order in a shop, a merge, a delete, a command as root or a
  step on a web page. Others are given on a card that goes up in the main conversation, where it would take his next yes: to a standing
  order, a schedule, a new connection or an event with other people in it. None of these is asked for or done in the room (`doors.ELSEWHERE`), and the
  assistant sends him to the main conversation. What takes no yes is done there as anywhere, such as an event with
  nobody else in it or a scroll on a web page.
- What an assistant writes is never an answer to a card. Only his own line or tap is, and it goes to whoever asked. A line answers
  only a card the room showed when he wrote it. With cards of both open it has to name one of them. From a locked desktop it answers no
  more than a tap does.
- Clearing the room takes back its cards, and taking an assistant out takes back that one's.
- Only a device that counts as his writes there or taps a card there, not the hub's own token, which a brain can reach.
- The lines are handed to a brain with everything under their first row set in, so no text can pass for a line of somebody else.

Work that outlives a turn, such as a T3 thread, waking the desktop or a restart, reports in the main conversation when it was started
from the room (`doors.lasting`), as all such work does.

Diablo and Milim answer there on the Claude brain only, since the other ones have no session to fork. The routes are in docs/api.md.
