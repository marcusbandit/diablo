package com.marcusrosado.diablo.phone

import java.text.Normalizer

/**
 * Finds the contact a spoken name means. Names are compared word by word on letters alone, so an
 * emoji or a dash in the saved name does not matter, and then by a sound key that folds the
 * Danish and English spellings of one name together (a leading ch and a hard c sound as k, a final
 * vowel drops). Only the closest tier of matches counts: a name spelled exactly as saved wins over
 * one that only sounds the same. A name that is only near one saved is never called without asking.
 */
object ContactMatch {
  data class Entry(val contact: Long, val name: String, val number: String, val kind: String, val primary: Boolean, val mobile: Boolean)

  sealed class Result {
    data class One(val entry: Entry) : Result()
    data class Several(val options: List<Entry>) : Result()
    object None : Result()
  }

  private const val MOST = 6
  private val SPLIT = Regex("[^\\p{L}\\p{N}]+")
  private val MARKS = Regex("\\p{M}+")
  private val VOWELS = "aeiou"

  fun words(text: String): List<String> =
    Normalizer.normalize(text, Normalizer.Form.NFD)
      .replace(MARKS, "")
      .lowercase()
      .replace("ø", "o")
      .replace("æ", "ae")
      .replace("ß", "ss")
      .split(SPLIT)
      .filter { it.isNotEmpty() }

  fun key(word: String): String {
    var w = (if (word.startsWith("ch")) "k" + word.drop(2) else word)
      .replace("ph", "f")
      .replace("th", "t")
      .replace("ck", "k")
      .replace("qu", "kv")
      .replace("q", "k")
      .replace("x", "ks")
      .replace("z", "s")
      .replace("w", "v")
      .replace("y", "i")
    w = buildString {
      for ((i, c) in w.withIndex()) {
        val next = w.getOrNull(i + 1)
        append(if (c == 'c') (if (next == 'e' || next == 'i') 's' else 'k') else c)
      }
    }
    w = buildString { for (c in w) if (isEmpty() || last() != c) append(c) }
    val bare = w.trimEnd { it in VOWELS }
    return if (bare.length >= 3) bare else w
  }

  private fun distance(a: String, b: String): Int {
    var prev = IntArray(b.length + 1) { it }
    for (i in 1..a.length) {
      val row = IntArray(b.length + 1)
      row[0] = i
      for (j in 1..b.length) {
        row[j] = minOf(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + if (a[i - 1] == b[j - 1]) 0 else 1)
      }
      prev = row
    }
    return prev[b.length]
  }

  /** How close one spoken word is to one saved word: 0 the same, 1 the same sound, 2 near, null not at all. */
  private fun tier(said: String, saved: String): Int? {
    if (said == saved) return 0
    val a = key(said)
    val b = key(saved)
    if (a == b) return 1
    if (a.length >= 4 && b.length >= 4 && distance(a, b) <= 1) return 2
    if (said.length >= 3 && saved.startsWith(said)) return 2
    return null
  }

  /** How close a spoken name is to a saved one, or null when some spoken word is not in it. */
  fun closeness(said: String, saved: String): Int? {
    val asked = words(said)
    val have = words(saved)
    if (asked.isEmpty() || have.isEmpty()) return null
    var worst = 0
    for (w in asked) {
      val best = have.mapNotNull { tier(w, it) }.minOrNull() ?: return null
      worst = maxOf(worst, best)
    }
    return worst
  }

  private fun digits(number: String) = number.filter { it.isDigit() }

  private fun sameNumber(a: String, b: String): Boolean {
    val x = digits(a)
    val y = digits(b)
    if (x.isEmpty() || y.isEmpty()) return false
    val n = minOf(8, x.length, y.length)
    return x.takeLast(n) == y.takeLast(n)
  }

  /** The number to call for a spoken name, the choices when it is not clear, or none. */
  fun find(entries: List<Entry>, name: String, number: String? = null): Result {
    val scored = entries.mapNotNull { e -> closeness(name, e.name)?.let { e to it } }
    val best = scored.minOfOrNull { it.second } ?: return Result.None
    val close = scored.filter { it.second == best }.map { it.first }
    val distinct = close.distinctBy { it.contact to digits(it.number).takeLast(8) }
    if (!number.isNullOrBlank()) {
      return distinct.firstOrNull { sameNumber(it.number, number) }?.let { Result.One(it) } ?: Result.None
    }
    val people = distinct.groupBy { it.contact }
    if (people.size == 1 && best <= 1) {
      val own = people.values.first()
      if (own.size == 1) return Result.One(own[0])
      own.filter { it.primary }.takeIf { it.size == 1 }?.let { return Result.One(it[0]) }
      own.filter { it.mobile }.takeIf { it.size == 1 }?.let { return Result.One(it[0]) }
    }
    return Result.Several(distinct.take(MOST))
  }
}
