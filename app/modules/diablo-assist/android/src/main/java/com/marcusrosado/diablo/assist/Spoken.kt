package com.marcusrosado.diablo.assist

/** A reply's words as they are said. */
object Spoken {
  /** Past LONG + MARGIN characters the hub sums a reply up, as for the desk; one it cannot sum up stops at LONG. */
  const val LONG = 1200
  const val MARGIN = 500

  fun readWhole(words: String) = words.length <= LONG + MARGIN

  /** Markdown, pictures and links read badly aloud. */
  fun plain(text: String) = text
    .replace(Regex("[ \\t]*!\\[[^\\]\\n]*]\\((?:[^()\\n]|\\([^()\\n]*\\))*\\)"), "")
    .replace(Regex("\\[([^\\]]+)]\\([^)]+\\)"), "$1")
    .replace(Regex("https?://\\S+"), "the link")
    .replace(Regex("[*_`#>]+"), "")
    .trim()

  /** A reply to a typed line may still hold what only the eye can read: code and table lines go too. */
  fun words(text: String): String = plain(
    text
      .replace(Regex("```.*?(```|$)", RegexOption.DOT_MATCHES_ALL), " ")
      .replace(Regex("(?m)^[\\s|:-]+$"), "")
      .replace("|", " "),
  )

  /** The words up to the last full sentence that fits in `most` characters. */
  fun upTo(words: String, most: Int): String {
    if (words.length <= most) return words
    val cut = words.substring(0, most)
    val end = maxOf(cut.lastIndexOf(". "), cut.lastIndexOf("? "), cut.lastIndexOf("! "), cut.lastIndexOf('\n'))
    return if (end > most / 2) cut.substring(0, end + 1).trim() else cut.substringBeforeLast(' ').trim()
  }

  /** The words in pieces the voice can take one after another, each ending with a sentence where it can. */
  fun pieces(words: String, most: Int = PIECE): List<String> {
    val out = ArrayList<String>()
    var left = words.trim()
    while (left.isNotEmpty()) {
      val next = upTo(left, most).ifEmpty { left.take(most) }
      out.add(next)
      left = left.substring(next.length).trim()
    }
    return out
  }

  /** The sentences of a reply that were not said yet, by their words alone (Thought.key). */
  fun unsaid(text: String, said: Set<String>): String =
    text.split(SENTENCE).filter { Thought.key(it).isNotEmpty() && Thought.key(it) !in said }.joinToString(" ") { it.trim() }

  private const val PIECE = 500
  private val SENTENCE = Regex("(?<=[.!?])\\s+|(?<=[.!?][\"')\\]])\\s+|\\n+")

  /** The words said by the time `share` of the clip had played, rounded down. */
  fun heard(words: String, share: Float): String {
    val all = words.split(Regex("\\s+")).filter { it.isNotEmpty() }
    return all.take((all.size * share.coerceIn(0f, 1f)).toInt()).joinToString(" ")
  }
}
