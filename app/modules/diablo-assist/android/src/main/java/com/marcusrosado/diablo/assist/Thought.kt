package com.marcusrosado.diablo.assist

/**
 * Whether his words leave something open, read the way the desk's ears read them (voice/endturn.py, whose cases both
 * sides are tested on: test/resources/endturn.json).
 */
object Thought {
  private const val W = "[\\p{L}\\p{N}_']"
  private const val N = "[^\\p{L}\\p{N}_]"
  private const val COMMAND_WORDS = 4
  /** A command takes this long to say at most. */
  const val COMMAND_MS = 1_800

  private fun set(words: String) = words.trim().split(Regex("\\s+")).toSet()

  private val OPEN = set("and but because or nor if unless though although whether than the a an of to with without uh um uhh umm er erm ah hm hmm og eller fordi øh øhh øhm")
  private val HANGING = set("for from about into at by my your our their every very if")
  private val BARE = set("i we he she they i'm we're is are was were will would could should can want need think when while like maybe")
  private val ASKING = set("what where who whose why how which yes yeah no")
  private val TRAILING = listOf(",", ";", ":", "-", "...", "\u2026", "\u2014", "\u2013")
  private val ENDING = listOf(".", "?", "!")

  private fun rule(text: String) = Regex(text.replace("\\W", N).replace("[\\w']", W).replace("\\w", W), RegexOption.IGNORE_CASE)

  private const val LEAD = "(?:(?:so|and|but|okay|ok|well|right|now|yeah|yes|no|um|uh|also|then|diablo|milim)\\W+)*"
  private const val THINGS = "(?:things?|questions?|points?|problems?|issues?|reasons?|ideas?|tasks?|requests?|steps?|options?|" +
    "changes?|parts?|items?|examples?)"
  private val NUMBERS = mapOf("two" to 2, "three" to 3, "four" to 4, "five" to 5, "six" to 6, "seven" to 7, "eight" to 8, "nine" to 9, "ten" to 10)
  private val COUNT = "(?:" + NUMBERS.keys.joinToString("|") + "|[2-9]|10|an?other|one more|one last|a couple(?: of)?|a few|several|some|multiple)"
  private const val PAUSE = "(?:second|sec|moment|minute)"

  private val ANNOUNCES = rule(
    "(?:" +
      "\\b(?:here(?:'s| is| are)|this is) (?:the|my|an?|what|how)\\b(?:\\W+[\\w']+){0,3}?\\W+" +
      "(?:thing|deal|idea|plan|problem|situation|issue|question|version|story|list|thought|gist|background|context)s?" +
      "|\\bthe (?:\\w+ )?(?:thing|problem|point|idea|question|issue) is" +
      "|\\blet me (?:think|see|explain|start|start over|rephrase|finish)" +
      "(?: (?:about )?(?:that|this|it|again)| for an? $PAUSE)*" +
      "|\\bthe following|\\bas follows|\\b(?:tell|ask) you something|\\b(?:one more|another) thing" +
      "|\\bi(?:'ve| have|'ve got| got| have got| had) an? (?:\\w+ )?(?:idea|question|request|task|problem|thought)" +
      "|\\bi(?:'m| am| was| were|'ve been) (?:just )?(?:thinking|wondering|going to say)" +
      "|\\bwhat i (?:mean|want|need) is|(?:^|\\W )(?:you know|guess) what|(?:^|, )you know|(?:^|, )i mean|\\b(?:sort|kind) of" +
      ")$",
  )
  private val HOLDS = rule(
    "^$LEAD(?:(?:just|wait|give me)\\W+)*(?:(?:hold on|hang on|bear with me)(?:\\W+(?:for )?(?:just )?(?:one|an?) $PAUSE)?" +
      "|(?:just )?(?:one|an?) $PAUSE)(?: please)?$",
  )
  private val COUNTED_TEXT = "\\b($COUNT)\\W+(?:[\\w']+\\W+){0,2}?$THINGS\\b"
  private val COUNTED = rule(COUNTED_TEXT)
  private val COUNTS = rule("^$LEAD(?:(?:i|i've|we|we've|there|there's|here|here's|it's|you)\\b.*)?$COUNTED_TEXT(?:\\W+[\\w']+){0,5}$")
  private val STEMS = rule(
    "^$LEAD(?:" +
      "(?:i|we)(?:'d| would)?(?: really| just| also)? (?:want|need|like|think|guess|mean|feel like|wonder)(?: you| that)?" +
      "|(?:can|could|would|will) you(?: please| maybe| just| also)*" +
      "|so|well|also|basically|actually|anyway|like" +
      ")$",
  )
  private val CLAUSE = rule(
    "^$LEAD(?:if|when|while|unless|whenever|as soon as|although|even though|since|(?:every|the next|next) time)" +
      "\\s+(?:i|we|you|he|she|it|they|the|my|there|that|this|someone|somebody|anyone)\\b[^,]*$",
  )
  private val MAIN_CLAUSE = rule(
    "(?:\\W+[\\w']+){2,}?\\W+(?:remind|turn|tell|open|close|play|pause|start|stop|set|send|let|do|make|show|call|wake|give|" +
      "add|put|get|ask|check|dim|cancel|lock|unlock|switch|mute|unmute|skip|move|boot|shut|launch|restart|raise|lower|increase|" +
      "decrease|change|save|delete|remove|hide|book|order|buy|write|read|find|look|search|run|note|schedule|snooze|text|email|" +
      "message|notify|bring|resume|then|can|could|please|you should|i want|i'd|i'll|i will|it will|it'll)\\W+\\w",
  )
  private const val CLAUSE_WORDS = 12
  private val FIRST_ITEM = rule(
    "(?:^|[.!?;:,]\\s*|\\b(?:so|and|okay|well|um|uh)\\s+)" +
      "(?:(?:firstly|first of all|first off|for starters|to begin with|number one|step one|for one thing|on (?:the )?one hand)\\b" +
      "|first(?=\\s*[,:]|\\s+(?:i|we|you|the|there|it|let's|my|please)\\b))",
  )
  private const val LAST = "\\blastly\\b|\\blast(?= (?:one|thing|of all|point|question)\\b)|(?:^|[.!?;:,]\\s*|\\band (?:the )?)last(?=\\s*[,:]| is\\b)"
  private val NEXT_ITEM = rule(
    LAST + "|\\b(?:second(?:ly)?(?=\\W)(?<!\\ba second)(?<!\\bone second)|third(?:ly)?|then|next(?! (?:week|month|year|time|door)\\b)|after that|number two|step two|finally|" +
      "on the other hand)\\b",
  )
  private val LAST_ITEM = rule("$LAST|\\b(?:finally|that's (?:it|all)|that is (?:it|all))\\b")
  private val ORDINALS = listOf("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")
    .map { rule("\\b$it(?:ly)?\\b") }
  private val WORD = Regex("$W+")
  private val STOP = Regex("[.?!\\u2026]+(?:\\s+|$)")
  private val LEFT_OF_COUNT = Regex("^\\s*[.:?!,]")

  private fun words(text: String) = WORD.findAll(text.lowercase()).map { it.value }.toList()

  private fun bare(text: String) = text.trim().replace('\u2019', '\'').trimEnd('"', '\'', ')', ']', '}', ' ')

  private fun sentences(text: String) = bare(text).split(STOP).filter { words(it).isNotEmpty() }.map { it.trim() }

  private fun listOpen(whole: String): Boolean {
    val text = bare(whole)
    if (LAST_ITEM.containsMatchIn(text)) return false
    COUNTED.find(text)?.let { counted ->
      val said = counted.groupValues[1].lowercase()
      val wanted = NUMBERS[said] ?: said.toIntOrNull() ?: 0
      if (wanted > 0) {
        val after = text.substring(counted.range.last + 1)
        val named = ORDINALS.indexOfLast { it.containsMatchIn(after) } + 1
        val told = if (LEFT_OF_COUNT.containsMatchIn(after)) sentences(after.trimStart(' ', '.', ':', '?', '!', ',')).size else maxOf(0, sentences(after).size - 1)
        if (COUNTS.containsMatchIn(sentences(text.substring(0, counted.range.last + 1)).last())) return maxOf(named, told) < wanted
      }
    }
    val first = FIRST_ITEM.find(text) ?: return false
    return NEXT_ITEM.find(text, first.range.last + 1) == null
  }

  /** True when the words leave something open, whatever mark they end on. */
  fun open(line: String): Boolean {
    val text = bare(line)
    val words = words(text)
    if (words.isEmpty()) return false
    if (TRAILING.any { text.endsWith(it) } || words.last() in OPEN) return true
    val last = sentences(text).last().trimEnd(' ', ',', ';', ':')
    if (HOLDS.containsMatchIn(last) || ANNOUNCES.containsMatchIn(last) || COUNTS.containsMatchIn(last) || listOpen(text)) return true
    if (text.endsWith("?")) return false
    val lastWords = words(last)
    val unmarked = ENDING.none { text.endsWith(it) } && lastWords.none { it in ASKING }
    if (words.last() in HANGING || unmarked && words.last() in BARE) return true
    if (STEMS.containsMatchIn(last)) return true
    return CLAUSE.containsMatchIn(last) && lastWords.size <= CLAUSE_WORDS && !MAIN_CLAUSE.containsMatchIn(last)
  }

  /** A few words that leave nothing open: "next song". */
  fun command(line: String): Boolean = words(line).let { it.isNotEmpty() && it.size <= COMMAND_WORDS } && !open(line)

  private val MARKS = Regex("[^\\p{L}\\p{M}\\p{N}_\\s]")

  /** A line as its words alone, so the same words with other marks are the same line, as on the hub (sentences.key). */
  fun key(line: String) = line.lowercase().replace(MARKS, " ").trim().replace(Regex("\\s+"), " ")
}
