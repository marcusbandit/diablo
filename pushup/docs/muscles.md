# Where the muscle numbers come from

Every move in `catalog.py` has a number from 0 to 1 per muscle, 1 for full work. A move that spreads
its load, such as burpees, stays under 1 everywhere.
**All of them are estimates.** Muscle activity (EMG) has been measured for some of these moves, in other
people, with other set-ups, against each muscle's own maximum. That settles an order, not a number.
The card titles the chart "Estimated muscle work" for that reason.

Upper and lower abs are one muscle, the rectus abdominis, and how far it can be worked in halves is
disputed. Willett and Escamilla measured differences between the two, Clark found none in a small pilot.
The two numbers are kept because the hip curl moves and the crunch moves do differ in those studies,
and kept fairly close for moves where nothing says otherwise.

## What has been measured

| Finding | Used for | Source |
| --- | --- | --- |
| Hip flexors work hard only in moves that bend the hips. Lifting both legs needs the abs too, and works the iliacus more than a sit-up does | Lying leg raises, flutter kicks: hip flexors first, abs behind | Andersson 1997, PMID 9118976 |
| Every sit-up loads the psoas at 15 to 35% of its maximum, a curl-up under 10% | Sit-ups: hip flexors close behind the abs. Crunches: none | Juker 1998, PMID 9502361 |
| The reverse curl works the lower rectus most. The V-sit and reverse curl work the obliques most. Upper rectus is about the same in a crunch, reverse curl and V-sit | Reverse crunches, V-ups | Willett 2001, PMID 11726260 |
| The hanging knee raise and the inclined reverse crunch are among the highest for upper and lower rectus | Dip bar knee raises, hanging knee raises, with the hip curl at the top | Escamilla 2006, PMID 16649890 |
| Roll-outs: upper rectus 63%, lower 53%, obliques 46% of maximum | Ab wheel rollouts | Escamilla 2010, PMID 20436242 |
| No clear difference between upper and lower rectus in any of six moves, eight people | Why the split stays an estimate | Clark 2003, PMID 12930172 |

## What has not

No study was found for dip bar knee raises themselves, L-sit, compression hold, seated pike-ups, hollow
hold, flutter kicks or pogo hops. Those follow from what the joints do: straight legs held up against
gravity load the hip flexors first, and the abs hold the pelvis still against them. A curl of the pelvis
is the abs' own work. The same goes for every move not in the table.

## Names

`upper abs` and `lower abs` took the place of `abs`. Old log lines, sore spots and custom moves that say
`abs` still count, for both halves (`SPLIT` and `spread()`). A move whose name says nothing about what it
works gets no muscles instead of a guess.
