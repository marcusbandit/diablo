package com.marcusrosado.diablo.assist

class Clips(private val most: Int = 20) {
  private val kept = object : LinkedHashMap<Pair<String?, String>, ByteArray>(16, 0.75f, true) {
    override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Pair<String?, String>, ByteArray>) = size > most
  }

  fun of(persona: String?, words: String, make: () -> ByteArray): ByteArray {
    val key = persona to words
    synchronized(kept) { kept[key] }?.let { return it }
    val made = make()
    synchronized(kept) { kept[key] = made }
    return made
  }
}
