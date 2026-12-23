package com.marcusrosado.diablo.assist

/**
 * What an answer has said so far. The hub writes it sentence by sentence, and one that breaks off is asked for again
 * under the same id: then the hub sends the stored reply whole, or writes it anew, and nothing that was said comes twice.
 */
class Told {
  /** The words so far, as the card shows them. */
  var text = ""
    private set
  /** A sentence of the answer itself came, not only the opening one that buys time. */
  var real = false
    private set
  private val said = ArrayList<String>()
  private var before: List<String> = emptyList()

  /** The answer is asked for again: what comes from now on may hold what was said already. */
  fun again() {
    before = said.toList()
  }

  /** Takes a line as it came and returns what of it is to be said, empty when it says nothing new. */
  fun take(line: String, opening: Boolean = false): String {
    if (Thought.key(line).isEmpty() || opening && before.isNotEmpty()) return ""
    val fresh = if (before.isEmpty()) line else Spoken.unsaid(line, before)
    if (fresh.isEmpty()) return ""
    said += Spoken.keys(fresh)
    text = if (opening) text.ifEmpty { fresh } else if (real) "$text $fresh" else fresh
    if (!opening) real = true
    return fresh
  }

  /** What is left to say now that the reply is whole, and the same with its cues when they fit it. */
  fun rest(reply: HubLink.Reply, whole: String): Pair<String, String> = when {
    whole.isEmpty() -> "" to ""
    !real -> whole to reply.expressive
    reply.rest == null -> Spoken.unsaid(whole, said) to ""
    before.isEmpty() -> reply.rest to reply.restExpressive
    else -> Spoken.unsaid(reply.rest, said).let { it to if (it == reply.rest) reply.restExpressive else "" }
  }
}
